#!/usr/bin/env python3
"""
convert_skills.py — convierte el catalogo de skills de ECC al formato de skill de MiniMax Code.

Entrada:  <ECC>/skills/<nombre>/SKILL.md  (+ recursos: references/, scripts/, templates/, ...)
Salida:   <out>/skills/<nombre>/SKILL.md  (+ recursos convertidos)

Reglas aplicadas (ver ../README.md para el detalle y el razonamiento):

  1. frontmatter: se eliminan las claves prohibidas por lint-skill.js
     (license, allowed-tools, model). La licencia se conserva en metadata.license.
  2. description: se garantiza una frase de disparo ("Use when ...") para que el
     modelo sepa cuando activar la skill. Si no hay description, se sintetiza.
  3. body: maximo 500 lineas. El excedente se mueve a references/<skill>-details.md
     y se deja un puntero en el cuerpo principal.
  4. nombres de herramienta de Claude Code -> nombres nativos de MCode, solo fuera
     de bloques de codigo, para no corromper prosa ni codigo fuente.
  5. rutas y variables de entorno de Claude -> rutas y variables de MCode.
  6. archivos prohibidos en la raiz de la skill -> references/

Uso:
  python3 tools/convert_skills.py --ecc <ruta ECC> --out dist/mcode [--report report.json]

Las rutas de MiniMax Code se emiten como tokens (__MCODE_DATA_DIR__,
__MCODE_SKILLS_ROOT__) y se resuelven en la fase de instalacion (tools/install.sh),
de modo que este script nunca escribe dentro del directorio de datos de la app.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

# --- Reglas de lint-skill.js (MiniMax Code) -------------------------------------

FORBIDDEN_FM_KEYS = {"license", "allowed-tools", "model"}
FORBIDDEN_ROOT_FILES = {
    "README.md",
    "CHANGELOG.md",
    "INSTALLATION.md",
    "INSTALLATION_GUIDE.md",
    "QUICK_REFERENCE.md",
}
MAX_BODY_LINES = 500

# --- Tablas de traduccion -------------------------------------------------------

# Herramientas de Claude Code -> nombres nativos de MCode.
# Los nombres nativos son los que el modelo ve en su propia lista de herramientas
# (bash, read, write, edit, grep, glob, task, todowrite, web_fetch, web_search).
TOOL_MAP = {
    "Bash": "bash",
    "Read": "read",
    "Write": "write",
    "Edit": "edit",
    "Grep": "grep",
    "Glob": "glob",
    "Task": "task",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "TodoWrite": "todowrite",
    "WebFetch": "web_fetch",
    "WebSearch": "web_search",
}

# Rutas y variables de entorno de Claude Code -> equivalente en MCode.
# El orden importa: se aplican de mas largo a mas corto.
PATH_REWRITES = [
    (r"\$\{?CLAUDE_PLUGIN_ROOT\}?", "{ECC_ROOT}"),
    (r"\$\{?CLAUDE_SKILL_DIR\}?", "{SKILL_DIR}"),
    (r"\$\{?CLAUDE_CONFIG_DIR\}?", "__MCODE_DATA_DIR__"),
    (r"\$\{?CLAUDE_PROJECT_DIR\}?", "__MCODE_PROJECT_DIR__"),
    (r"~/\.claude/projects/", "__MCODE_DATA_DIR__/sessions/"),
    (r"~/\.claude/settings\.local\.json", "__MCODE_DATA_DIR__/config.yaml"),
    (r"~/\.claude/settings\.json", "__MCODE_DATA_DIR__/config.yaml"),
    (r"~/\.claude/skills/", "__MCODE_SKILLS_ROOT__/"),
    (r"~/\.claude\.json", "__MCODE_DATA_DIR__/sessions/"),
    (r"~/\.claude", "__MCODE_DATA_DIR__"),
]

TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_-][A-Za-z0-9_-]*)\s*:\s*(.*)$")
TRIGGER_RE = re.compile(r"\b(when|trigger|use this|load this)\b", re.IGNORECASE)


# --- Utilidades de frontmatter ---------------------------------------------------


def split_frontmatter(text: str):
    """Devuelve (lineas_frontmatter, lineas_cuerpo, indice_cuerpo)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return [], lines, 0
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], lines[i + 1:], i + 1
    return [], lines, 0


def top_level_keys(fm_lines):
    """Indices de lineas que definen una clave de primer nivel."""
    return [i for i, l in enumerate(fm_lines) if TOP_LEVEL_KEY.match(l)]


def key_of(line: str):
    m = TOP_LEVEL_KEY.match(line)
    return m.group(1) if m else None


def value_of(line: str) -> str:
    m = TOP_LEVEL_KEY.match(line)
    return m.group(2).strip() if m else ""


def is_block_scalar(value: str) -> bool:
    return value in {"|", ">", "|-", ">-", "|+", ">+"}
# ---------------------------------------------------------------------------
# conversion
# ---------------------------------------------------------------------------


def convert_frontmatter(fm_lines, skill_name, stats):
    """Aplica las reglas 1 y 2 sobre las lineas de frontmatter."""
    out = []
    dropped_license = None
    i = 0

    while i < len(fm_lines):
        line = fm_lines[i]
        k = key_of(line)

        # Regla 1: claves prohibidas.
        if k in FORBIDDEN_FM_KEYS:
            if k == "license":
                dropped_license = value_of(line).strip("\"'")
            stats["fm_dropped"] += 1
            i += 1
            continue

        # Regla: 'tools' describe el conjunto de herramientas -> nombres nativos.
        if k == "tools":
            names = [n.strip() for n in value_of(line).split(",") if n.strip()]
            mapped = [TOOL_MAP.get(n, n.lower()) for n in names]
            if mapped != names:
                stats["tools_mapped"] += 1
            out.append(f"tools: {', '.join(mapped)}")
            i += 1
            continue

        out.append(line)

        # Regla 2: description necesita frase de disparo.
        if k == "description":
            value = value_of(line)
            if is_block_scalar(value):
                # Bloque multilinea: se recopilan las lineas indentadas y se
                # salta el indice mas alla del bloque para no duplicarlas.
                block = []
                j = i + 1
                while j < len(fm_lines) and (
                    fm_lines[j].startswith((" ", "\t")) or fm_lines[j].strip() == ""
                ):
                    block.append(fm_lines[j])
                    j += 1
                text = "\n".join(block).strip()
                if not TRIGGER_RE.search(text) and '"' not in text and "'" not in text:
                    indent = " " * 2
                    block.append(f"{indent}Use when working on {skill_name.replace('-', ' ')}.")
                    stats["trigger_added"] += 1
                out.extend(block)
                i = j
                continue

            desc = value.strip().strip("\"'")
            if not desc:
                desc = f"ECC skill {skill_name}."
                out[-1] = f'description: "{desc}"'
                stats["description_synthesized"] += 1
            if not TRIGGER_RE.search(desc) and '"' not in value and "'" not in value:
                topic = skill_name.replace("-", " ")
                out[-1] = f'description: "{desc} Use when working on {topic}."'
                stats["trigger_added"] += 1

        i += 1

    # Reubicar la licencia bajo metadata (queda como atribucion, no como clave prohibida).
    if dropped_license:
        if any(key_of(l) == "metadata" for l in out):
            idx = next(i for i, l in enumerate(out) if key_of(l) == "metadata")
            out.insert(idx + 1, f"  license: {dropped_license}")
        else:
            out.extend(["metadata:", "  origin: ECC", f"  license: {dropped_license}"])
    else:
        if not any(key_of(l) == "metadata" for l in out):
            out.extend(["metadata:", "  origin: ECC"])

    return out


def rewrite_tool_names(segment: str, stats) -> str:
    """Regla 4: reescribe nombres de herramienta, conservando la prosa."""
    for old, new in TOOL_MAP.items():
        segment = re.sub(r"`" + old + r"`", "`" + new + "`", segment)
        segment = re.sub(r"\b" + old + r"\s+tool\b", new + " tool", segment)
    segment = re.sub(r"\bEdit/Write\b", "edit/write", segment)
    return segment


def rewrite_body(body: str, stats) -> str:
    """Regla 4 aplicada por segmentos, saltando bloques de codigo."""
    parts = re.split(r"(```.*?```)", body, flags=re.DOTALL)
    result = []
    for part in parts:
        if part.startswith("```"):
            result.append(part)  # codigo: intacto
        else:
            result.append(rewrite_tool_names(part, stats))
    return "".join(result)


# Token de la raiz de ECC. Se resuelve al instalar, en la copia temporal, de
# modo que el catalogo publicado no lleva ninguna ruta de la maquina que lo
# genero. Apunta al runtime de hooks, que va vendorizado en el port.
ECC_ROOT_TOKEN = "__ECC_ROOT__"


def rewrite_paths(text: str, ecc_root: str, skill_dir: str, stats) -> str:
    """Regla 5: variables de entorno y rutas de Claude -> MCode."""
    for pattern, replacement in PATH_REWRITES:
        new = re.sub(pattern, replacement, text)
        if new != text:
            stats["paths_rewritten"] += 1
            text = new
    return text.replace("{ECC_ROOT}", ECC_ROOT_TOKEN).replace("{SKILL_DIR}", skill_dir)


def split_long_body(body: str, skill_name: str, stats):
    """Regla 3: mueve el excedente a references/<skill>-details.md."""
    lines = body.split("\n")
    if len(lines) <= MAX_BODY_LINES:
        return body, None

    ref_name = f"{skill_name}-details.md"
    pointer = (
        "\n## Detalle adicional\n\n"
        f"La continuacion de esta skill esta en `references/{ref_name}`.\n"
    )

    # Candidatos de corte: encabezados de nivel 2 (dejando al menos 120 lineas de
    # entrada) y, como ultimo recurso, un corte lineal.
    candidates = [i for i, l in enumerate(lines) if l.startswith("## ") and i >= 120]
    candidates.append(min(len(lines), MAX_BODY_LINES))

    # Se elige el corte mas grande cuyo cuerpo FINAL (incluido el puntero) quepa
    # en el limite. El ensamblado final anade 2 lineas mas (una en blanco antes
    # del cuerpo y el salto de linea final), asi que se descuenta del total.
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


# ---------------------------------------------------------------------------
# conversion por skill
# ---------------------------------------------------------------------------


def convert_skill(src_dir: Path, out_dir: Path, ecc_root: str, skill_dir_hint: str, stats):
    name = src_dir.name
    src_md = src_dir / "SKILL.md"
    text = src_md.read_text(encoding="utf-8", errors="replace")

    fm_lines, body_lines, _ = split_frontmatter(text)
    body = "\n".join(body_lines)

    new_fm = convert_frontmatter(fm_lines, name, stats)
    body = rewrite_body(body, stats)
    body, ref = split_long_body(body, name, stats)

    # Copiar recursos (todo el directorio salvo SKILL.md).
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir, ignore=shutil.ignore_patterns(".DS_Store", "SKILL.md"))

    # Regla 6: archivos prohibidos en la raiz -> references/.
    refs_dir = out_dir / "references"
    for filename in list(FORBIDDEN_ROOT_FILES):
        p = out_dir / filename
        if p.exists():
            refs_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(refs_dir / filename))
            stats["forbidden_moved"] += 1

    # Escribir el reference generado por el split.
    if ref:
        refs_dir.mkdir(parents=True, exist_ok=True)
        (refs_dir / ref[0]).write_text(ref[1], encoding="utf-8")

    # Ensamblar SKILL.md y aplicar el rewrite de rutas sobre todo el archivo.
    new_text = "---\n" + "\n".join(new_fm) + "\n---\n\n" + body.strip() + "\n"
    new_text = rewrite_paths(new_text, ecc_root, skill_dir_hint, stats)
    (out_dir / "SKILL.md").write_text(new_text, encoding="utf-8")

    return {
        "name": name,
        "body_lines": len(body.split("\n")),
        "has_reference": ref is not None,
        "resources": sorted(
            p.name for p in out_dir.iterdir() if p.is_dir() and p.name != "references"
        ),
    }


def main():
    ap = argparse.ArgumentParser(description="Convierte skills de ECC al formato MCode.")
    ap.add_argument("--ecc", required=True, help="Ruta del checkout de ECC")
    ap.add_argument("--out", required=True, help="Directorio de salida para skills/")
    ap.add_argument("--install-dir", default="", help="Ruta donde quedaran instaladas (para rutas)")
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
        "trigger_added": 0,
        "description_synthesized": 0,
        "tools_mapped": 0,
        "body_split": 0,
        "forbidden_moved": 0,
        "paths_rewritten": 0,
    }
    results = []
    for src in sorted(p for p in src_root.iterdir() if p.is_dir()):
        name = src.name
        out_dir = out_root / name
        install_hint = (
            f"{args.install_dir.rstrip('/')}/{name}" if args.install_dir else f"__MCODE_SKILLS_ROOT__/{name}"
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

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps({"stats": stats, "skills": results}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
