#!/usr/bin/env python3
"""
convert_zcode_skills.py — convierte el catalogo de skills de ECC al formato de
skill de ZCode.

Entrada:  <ECC>/skills/<nombre>/SKILL.md  (+ recursos: references/, scripts/, ...)
Salida:   <out>/skills/<nombre>/SKILL.md  (+ recursos convertidos)

Formato de skill en ZCode (verificado contra el plugin oficial `skill-creator`
y el binario de la app):

  - Frontmatter YAML plano. Las claves que el runtime lee son `name` y
    `description`; `license` y `metadata` tambien se reconocen.
    `allowed-tools` y `model` NO se reconocen en una skill -> se eliminan.
  - Si falta `name`, se usa el nombre del directorio. Si falta `description`,
    la skill se descubre pero no se activa nunca -> es obligatorio.
  - `description` de mas de 1024 caracteres -> la skill se descarta.
  - Al presentar la skill al modelo, la `description` se trunca a ~250
    caracteres: el disparador ("cuando usarla") tiene que caber ahi dentro.
  - El cuerpo se carga solo al activar la skill: objetivo, menos de 500 lineas.
    El excedente va a `references/<skill>-details.md`.
  - Los nombres de herramienta de ZCode son los de Claude Code (`Bash`,
    `Read`, `Write`, `Edit`, `Agent`), asi que NO hace falta renombrarlos.

Uso:
  python3 tools/convert_zcode_skills.py --ecc <ruta ECC> --out dist/zcode \
      --report dist/report-zcode-skills.json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yamlout import parse_frontmatter, scalar  # noqa: E402

# --- Reglas del runtime de skills de ZCode ---------------------------------------

# Claves de frontmatter que una skill de ZCode no reconoce.
UNRECOGNIZED_FM_KEYS = {"allowed-tools", "model"}

MAX_BODY_LINES = 500
MAX_DESC_CHARS = 1024

# ZCode presenta la descripcion truncada a ~250 caracteres: el disparador debe
# empezar antes de este limite para que la skill se active.
TRIGGER_WINDOW = 200

# Archivos que se movien a references/ para no ensuciar la raiz de la skill.
FORBIDDEN_ROOT_FILES = {
    "README.md",
    "CHANGELOG.md",
    "INSTALLATION.md",
    "INSTALLATION_GUIDE.md",
    "QUICK_REFERENCE.md",
}

# --- Tablas de traduccion -------------------------------------------------------

# Rutas y variables de entorno de Claude Code -> equivalente en ZCode.
# El orden importa: se aplican de mas largo a mas corto.
PATH_REWRITES = [
    (r"\$\{?CLAUDE_PLUGIN_ROOT\}?", "{ECC_ROOT}"),
    (r"\$\{?CLAUDE_SKILL_DIR\}?", "{SKILL_DIR}"),
    (r"\$\{?CLAUDE_CONFIG_DIR\}?", "__ZCODE_DATA_DIR__"),
    (r"\$\{?CLAUDE_PROJECT_DIR\}?", "${ZCODE_PROJECT_DIR}"),
    (r"~/\.claude/projects/", "__ZCODE_DATA_DIR__/sessions/"),
    (r"~/\.claude/settings\.local\.json", "__ZCODE_DATA_DIR__/cli/config.json"),
    (r"~/\.claude/settings\.json", "__ZCODE_DATA_DIR__/cli/config.json"),
    (r"~/\.claude/skills/", "__ZCODE_SKILLS_ROOT__/"),
    (r"~/\.claude\.json", "__ZCODE_DATA_DIR__/sessions/"),
    (r"~/\.claude", "__ZCODE_DATA_DIR__"),
]

TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_-][A-Za-z0-9_-]*)\s*:\s*(.*)$")

# Candidatos a frase de disparo.
BROAD_TRIGGER = re.compile(
    r"\b(use (?:when|for|to|this|after|before|during|if|on|proactively|this skill when)|"
    r"when (?:you|the user|a |an |the )|trigger|activate|invoke|apply|must be used|"
    r"read this|load this)\b",
    re.IGNORECASE,
)

# Descripciones con ideogramas: el disparador va en chino y no lo detectan
# las expresiones regulares en ingles de este modulo.
# Palabras que delatan el disparador de una skill.
TRIGGER_WINDOW_RE = re.compile(
    r"\b(use|when|trigger|invoke|activate|load|apply|read|must be used|whenever)\b",
    re.IGNORECASE,
)

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")

DANGLING = re.compile(
    r"\b(?:and|or|but|with|for|to|of|in|on|by|as|at|from|that|which|the|a|an|is|are|"
    r"was|were|plus|including|via|using|when|while|if|than|then|so|into|over|under|per|"
    r"such|its|their|your|our|this|these|those|it|they)\s*$",
    re.IGNORECASE,
)


# --- Utilidades de frontmatter ---------------------------------------------------


def split_frontmatter(text: str):
    """Devuelve (lineas_frontmatter, lineas_cuerpo)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return [], lines
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], lines[i + 1:]
    return [], lines


def key_of(line: str):
    m = TOP_LEVEL_KEY.match(line)
    return m.group(1) if m else None


def value_of(line: str) -> str:
    m = TOP_LEVEL_KEY.match(line)
    return m.group(2).strip() if m else ""


def is_block_scalar(value: str) -> bool:
    return value in {"|", ">", "|-", ">-", "|+", ">+"}


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[\.\!\?])\s+(?![^`]*`)", text)
    return [p.strip() for p in parts if p.strip()]


def trim_dangling(text: str) -> str:
    prev = None
    while prev != text:
        prev = text
        text = DANGLING.sub("", text).rstrip()
    return text


def truncate(text: str, limit: int) -> str:
    """Recorta por palabra y limpia conectores colgantes."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    cut = trim_dangling(cut).rstrip(" ,;:.-")
    return cut + "." if cut else ""


def build_description(text: str, name: str) -> str:
    """Construye una descripcion de skill para ZCode.

    Reglas: mantener "que es" y "cuando se activa", con el disparador dentro
    de la ventana de 250 caracteres que ZCode presenta al modelo, y el total
    por debajo de 1024 (por encima, la skill se descarta).
    """
    text = " ".join(text.split()).strip()
    if not text:
        return f"Skill de ECC: {name.replace('-', ' ')}. Use when working on it."

    # Las descripciones en CJK llevan el disparador en chino ("当用户...时使用",
    # "触发词：..."), que los detectores de este conversor no reconocen. Recortar
    # el texto podria perderlo, asi que se conservan intactas mientras quepan.
    if CJK_RE.search(text) and len(text) <= MAX_DESC_CHARS:
        return text

    sentences = split_sentences(text)
    first = sentences[0] if sentences else text

    trigger = next((s for s in sentences[1:] if BROAD_TRIGGER.search(s)), None)
    if trigger is None:
        if BROAD_TRIGGER.search(first):
            trigger, first = first, ""
        else:
            trigger = f"Use when working on {name.replace('-', ' ')}."

    trigger = trigger.strip()

    # La parte "que es" se recorta para que el disparador entre en la ventana.
    if first:
        room = TRIGGER_WINDOW - len(trigger) - 1
        if room < 40:
            # El disparador es largo: se queda solo.
            first = ""
            room = 0
        else:
            first = truncate(first, room)

    desc = f"{first} {trigger}".strip() if first else trigger
    if len(desc) > MAX_DESC_CHARS:
        desc = truncate(desc, MAX_DESC_CHARS)
    return desc


# ---------------------------------------------------------------------------
# conversion
# ---------------------------------------------------------------------------


def meta_value(value) -> str:
    """Emite un valor de metadata como escalar o lista inline."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return scalar(str(value))


def convert_frontmatter(fm_lines, skill_name, stats):
    """Normaliza el frontmatter al formato que ZCode reconoce.

    ZCode lee de una skill `name` y `description` (y reconoce `license` y
    `metadata`). El resto de claves de ECC se conservan bajo `metadata` para no
    perder informacion, ya que en una skill ZCode no tienen efecto.
    """
    data = parse_frontmatter(fm_lines)

    raw_desc = data.get("description")
    description = build_description(
        raw_desc if isinstance(raw_desc, str) else "", skill_name
    )
    stats["description_rewritten"] += 1

    head = [f"name: {skill_name}", f"description: {scalar(description)}"]

    license_value = data.get("license")
    if isinstance(license_value, str) and license_value.strip():
        head.append(f"license: {scalar(license_value.strip())}")
        stats["license_kept"] += 1

    meta = data.get("metadata")
    meta = dict(meta) if isinstance(meta, dict) else {}
    for key in (
        "tools",
        "allowed-tools",
        "argument-hint",
        "homepage",
        "origin",
        "author",
        "version",
        "repo",
        "tags",
        "category",
    ):
        if key in data and key not in meta:
            meta[key] = data[key]
    meta.setdefault("origin", "ECC")
    meta.setdefault("kind", "skill")

    head.append("metadata:")
    for key, value in meta.items():
        head.append(f"  {key}: {meta_value(value)}")

    return head


# Token de la raiz de ECC. Se resuelve al instalar, en la copia temporal, de
# modo que el catalogo publicado no lleva ninguna ruta de la maquina que lo
# genero. Apunta al runtime de hooks, que va vendorizado en el port.
ECC_ROOT_TOKEN = "__ECC_ROOT__"


def rewrite_paths(text: str, ecc_root: str, skill_dir: str, stats) -> str:
    for pattern, replacement in PATH_REWRITES:
        new = re.sub(pattern, replacement, text)
        if new != text:
            stats["paths_rewritten"] += 1
            text = new
    return text.replace("{ECC_ROOT}", ECC_ROOT_TOKEN).replace("{SKILL_DIR}", skill_dir)


def split_long_body(body: str, skill_name: str, stats):
    """Mueve el excedente del cuerpo a references/<skill>-details.md."""
    lines = body.split("\n")
    if len(lines) <= MAX_BODY_LINES:
        return body, None

    ref_name = f"{skill_name}-details.md"
    pointer = (
        "\n## Detalle adicional\n\n"
        f"La continuacion de esta skill esta en `references/{ref_name}`.\n"
    )

    candidates = [i for i, l in enumerate(lines) if l.startswith("## ") and i >= 120]
    candidates.append(min(len(lines), MAX_BODY_LINES))

    ASSEMBLY_OVERHEAD = 2
    best = None
    for c in sorted(set(candidates), reverse=True):
        main = "\n".join(lines[:c]).rstrip()
        total = len((main + pointer).strip().split("\n")) + ASSEMBLY_OVERHEAD
        if total <= MAX_BODY_LINES:
            best = c
            break
    if best is None:
        best = max(0, len(lines) - MAX_BODY_LINES)

    main = "\n".join(lines[:best]).rstrip()
    rest = "\n".join(lines[best:]).strip()
    ref_body = f"# {skill_name} — detalle adicional\n\n" + rest

    stats["body_split"] += 1
    return main + pointer, (ref_name, ref_body)


def convert_skill(src_dir: Path, out_dir: Path, ecc_root: str, skill_dir_hint: str, stats):
    name = src_dir.name
    text = (src_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace")

    fm_lines, body_lines = split_frontmatter(text)
    body = "\n".join(body_lines)

    new_fm = convert_frontmatter(fm_lines, name, stats)
    body, ref = split_long_body(body, name, stats)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir, ignore=shutil.ignore_patterns(".DS_Store", "SKILL.md"))

    refs_dir = out_dir / "references"
    for filename in list(FORBIDDEN_ROOT_FILES):
        p = out_dir / filename
        if p.exists():
            refs_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(refs_dir / filename))
            stats["forbidden_moved"] += 1

    if ref:
        refs_dir.mkdir(parents=True, exist_ok=True)
        (refs_dir / ref[0]).write_text(ref[1], encoding="utf-8")

    new_text = "---\n" + "\n".join(new_fm) + "\n---\n\n" + body.strip() + "\n"
    new_text = rewrite_paths(new_text, ecc_root, skill_dir_hint, stats)
    (out_dir / "SKILL.md").write_text(new_text, encoding="utf-8")

    desc = next((l for l in new_fm if l.startswith("description:")), "")
    # El disparador tiene que caber en los ~250 caracteres que ZCode presenta
    # al modelo. Se busca con la misma lista de palabras que el validador.
    trigger_at = -1
    m = TRIGGER_WINDOW_RE.search(desc[:TRIGGER_WINDOW])
    if m:
        trigger_at = m.start()
    return {
        "name": name,
        "body_lines": len(body.split("\n")),
        "has_reference": ref is not None,
        "description_chars": len(desc) - len('description: ""'),
        "trigger_offset": trigger_at,
    }


def main():
    ap = argparse.ArgumentParser(description="Convierte skills de ECC al formato ZCode.")
    ap.add_argument("--ecc", required=True, help="Ruta del checkout de ECC")
    ap.add_argument("--out", required=True, help="Directorio de salida para skills/")
    ap.add_argument("--install-dir", default="", help="Ruta donde quedaran instaladas")
    ap.add_argument("--report", default="", help="Archivo JSON con el reporte")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src_root = ecc / "skills"
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    if not src_root.is_dir():
        print(f"ERROR: no existe {src_root}", file=sys.stderr)
        return 2

    stats = {
        "fm_dropped": 0,
        "description_rewritten": 0,
        "license_kept": 0,
        "body_split": 0,
        "forbidden_moved": 0,
        "paths_rewritten": 0,
    }
    results = []
    for src in sorted(p for p in src_root.iterdir() if p.is_dir()):
        name = src.name
        out_dir = out_root / name
        install_hint = (
            f"{args.install_dir.rstrip('/')}/{name}"
            if args.install_dir
            else f"__ZCODE_SKILLS_ROOT__/{name}"
        )
        try:
            results.append(convert_skill(src, out_dir, str(ecc), install_hint, stats))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR en {name}: {exc}", file=sys.stderr)
            stats.setdefault("errors", []).append({"name": name, "error": str(exc)})

    print(f"Skills convertidas: {len(results)}")
    for k, v in stats.items():
        if k != "errors":
            print(f"  {k}: {v}")
    if "errors" in stats:
        print(f"  errors: {len(stats['errors'])}")

    over = [r for r in results if r["trigger_offset"] > TRIGGER_WINDOW]
    if over:
        print(f"  aviso: {len(over)} skills con el disparador fuera de la ventana")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps({"stats": stats, "skills": results}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
