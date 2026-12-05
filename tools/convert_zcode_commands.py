#!/usr/bin/env python3
"""
convert_zcode_commands.py — convierte los comandos de ECC a comandos nativos de
ZCode (slash commands).

Entrada:  <ECC>/commands/<nombre>.md
Salida:   <out>/commands/<nombre>.md

En MCode los 99 comandos de ECC hubo que convertirlos en skills, porque MCode no
tiene capacidad de comandos. ZCode si la tiene, asi que aqui conservan su
naturaleza: cada comando es un archivo `.md` que aparece en el menu `/` con su
nombre y su descripcion.

Formato de un comando en ZCode (verificado contra `diagnosing-commands`):

  - El nombre viene del NOMBRE DEL ARCHIVO y debe cumplir
    `^[a-z0-9][a-z0-9_:-]{0,63}$`.
  - Frontmatter plano (una clave por linea, sin sangrias). Claves que se
    reconocen: `description`, `argument-hint`, `allowed-tools`, `model`,
    `skills`, `disable-noninteractive`.
  - Se necesita `description` o un cuerpo no vacio; si no, el comando se
    descarta.
  - `$ARGUMENTS` y `$1`/`$2` se sustituyen de forma nativa.
  - El shell dinamico (bloques ```!```) se rechaza: los comandos de ECC no lo
    usan, y el conversor lo verifica.

Claves de ECC que no existen en ZCode y su traduccion:

  | clave ECC               | en ZCode                                   |
  |-------------------------|--------------------------------------------|
  | `name`                  | se elimina (el nombre sale del archivo)    |
  | `command`               | se elimina                                 |
  | `agent` / `subtask`     | se convierte en nota al inicio del cuerpo   |
  | `disable-model-invocation` | nota al inicio del cuerpo                |

Uso:
  python3 tools/convert_zcode_commands.py --ecc <ruta ECC> --out dist/zcode/commands \
      --report dist/report-zcode-commands.json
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

# --- Reglas de ZCode -------------------------------------------------------------

COMMAND_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_:-]{0,63}$")

# Claves de frontmatter que ZCode reconoce en un comando.
RECOGNIZED_FM_KEYS = ("description", "argument-hint", "allowed-tools", "model")

# Claves de ECC que se traducen a una nota en el cuerpo.
BODY_NOTE_KEYS = {
    "agent": "Este comando delegaba en un subagente de ECC (`agent`).",
    "subtask": "Este comando se ejecutaba como subtarea en ECC.",
    "disable-model-invocation": (
        "En ECC este comando estaba marcado como `disable-model-invocation`: "
        "solo se ejecutaba de forma explicita, nunca por invocacion automatica."
    ),
}

# Rutas y variables de entorno de Claude Code -> equivalente en ZCode.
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

# Shell dinamico que ZCode rechaza: un bloque cercado que empieza por ```! o un
# fragmento inline !`cmd`. La `!` no puede ir precedida por una letra, digito o
# por otra `!`, para no confundirla con `assert!` de Rust o `!!` de Kotlin.
DYNAMIC_SHELL_RE = re.compile(r"^```!|(?<![A-Za-z0-9_!])!`[^`]+`", re.MULTILINE)


def split_frontmatter(text: str):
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


def normalize_list(value: str) -> str:
    """`["Read", "Bash"]` -> `Read, Bash` (formato inline que espera ZCode)."""
    v = value.strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    parts = [p.strip().strip("\"'") for p in v.split(",")]
    return ", ".join(p for p in parts if p)


# Token de la raiz de ECC. Se resuelve al instalar, en la copia temporal, de
# modo que el catalogo publicado no lleva ninguna ruta de la maquina que lo
# genero. Apunta al runtime de hooks, que va vendorizado en el port.
ECC_ROOT_TOKEN = "__ECC_ROOT__"


def rewrite_paths(text: str, ecc_root: str, stats) -> str:
    for pattern, replacement in PATH_REWRITES:
        new = re.sub(pattern, replacement, text)
        if new != text:
            stats["paths_rewritten"] += 1
            text = new
    return text.replace("{ECC_ROOT}", ECC_ROOT_TOKEN)


def convert_command(src: Path, out_dir: Path, ecc_root: str, stats):
    name = src.stem
    text = src.read_text(encoding="utf-8", errors="replace")
    fm_lines, body_lines = split_frontmatter(text)
    data = parse_frontmatter(fm_lines)

    values = {k: v for k, v in data.items() if isinstance(v, str)}

    notes = []
    for key, note in BODY_NOTE_KEYS.items():
        if key in data:
            notes.append(note)
            stats["body_notes"] += 1
    for key in ("name", "command"):
        if key in data:
            stats["fm_dropped"] += 1

    body = "\n".join(body_lines).strip()

    if notes:
        note_block = "\n".join(f"> {n}" for n in notes)
        body = f"{note_block}\n\n{body}"
        stats["note_added"] += 1

    if DYNAMIC_SHELL_RE.search(body):
        stats["dynamic_shell"] += 1

    desc = " ".join(values.get("description", "").split())
    if not desc:
        desc = f"Comando de ECC: {name}."
        stats["description_synthesized"] += 1

    head = [f"description: {scalar(desc)}"]
    if values.get("argument-hint"):
        head.append(f"argument-hint: {scalar(values['argument-hint'])}")
    if values.get("allowed-tools"):
        head.append(f"allowed-tools: {normalize_list(values['allowed-tools'])}")
    if values.get("model"):
        head.append(f"model: {scalar(values['model'])}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{name}.md"
    content = "---\n" + "\n".join(head) + "\n---\n\n" + body + "\n"
    content = rewrite_paths(content, ecc_root, stats)
    out_file.write_text(content, encoding="utf-8")

    return {
        "name": name,
        "description_chars": len(desc),
        "body_lines": len(body.split("\n")),
        "valid_name": bool(COMMAND_NAME_RE.match(name)),
        "has_notes": bool(notes),
    }


def main():
    ap = argparse.ArgumentParser(description="Convierte comandos de ECC al formato ZCode.")
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True, help="Directorio de salida para commands/")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src_root = ecc / "commands"
    out_root = Path(args.out).resolve()
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    stats = {
        "fm_dropped": 0,
        "body_notes": 0,
        "note_added": 0,
        "description_synthesized": 0,
        "paths_rewritten": 0,
        "dynamic_shell": 0,
    }
    results = []
    for src in sorted(src_root.glob("*.md")):
        try:
            results.append(convert_command(src, out_root, str(ecc), stats))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR en {src.name}: {exc}", file=sys.stderr)
            stats.setdefault("errors", []).append({"name": src.stem, "error": str(exc)})

    print(f"Comandos convertidos: {len(results)}")
    for k, v in stats.items():
        if k != "errors":
            print(f"  {k}: {v}")
    if "errors" in stats:
        print(f"  errors: {len(stats['errors'])}")

    invalid = [r["name"] for r in results if not r["valid_name"]]
    if invalid:
        print(f"  NOMBRES INVALIDOS: {', '.join(invalid)}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps({"stats": stats, "commands": results}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
