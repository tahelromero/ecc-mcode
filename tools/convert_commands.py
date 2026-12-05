#!/usr/bin/env python3
"""
convert_commands.py — convierte los comandos de ECC (/slash) en skills de MiniMax Code.

MCode no tiene capacidad "commands" en sus plugins: un comando de ECC se vuelve
una skill que el modelo activa por descripcion, o que el usuario pide por nombre.

Entrada:  <ECC>/commands/<nombre>.md
Salida:   <out>/skills/<nombre>/SKILL.md

Diferencias semanticas que hay que resolver (no son solo de formato):

  * `$ARGUMENTS`        -> no existe en MCode. Se reescribe como "Entrada del usuario".
  * `allowed-tools`     -> prohibido por lint-skill.js. Se descarta (la skill
                           hereda las herramientas de la sesion).
  * `model`             -> prohibido. Se conserva en metadata.model.
  * `agent`             -> MCode no declara un agente en el frontmatter de una
                           skill. Se conserva en metadata.agent y se anade una
                           linea de delegacion en el cuerpo.
  * `disable-model-invocation` -> no existe en MCode. Se traduce a una instruccion
                           explicita en el cuerpo: el usuario debe invocarla.
  * `command` / `subtask` -> se conservan en metadata.
  * "Use for ..."      -> el linter exige "use this" / "when" / "trigger".
                           Se reescribe como "Use this when ...".

Uso:
  python3 tools/convert_commands.py --ecc <ruta ECC> --out dist/mcode/skills
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from convert_skills import (  # noqa: E402
    FORBIDDEN_FM_KEYS,
    FORBIDDEN_ROOT_FILES,
    is_block_scalar,
    key_of,
    rewrite_body,
    rewrite_paths,
    split_frontmatter,
    split_long_body,
    top_level_keys,
    value_of,
    TRIGGER_RE,
)

EXTRA_KEYS = {"agent", "command", "subtask", "disable-model-invocation", "name"}


def ensure_trigger(desc: str, name: str) -> str:
    """Garantiza una frase de disparo que el linter reconozca."""
    if TRIGGER_RE.search(desc) or '"' in desc or "'" in desc:
        return desc
    # "Use for X" -> "Use this when X"; "Use to X" -> "Use this to X"
    if re.search(r"\bUse for\b", desc):
        desc = re.sub(r"\bUse for\b", "Use this when", desc, count=1)
    elif re.search(r"\bUse to\b", desc):
        desc = re.sub(r"\bUse to\b", "Use this to", desc, count=1)
    else:
        desc = f"{desc.rstrip()} Use when working on {name.replace('-', ' ')}."
    return desc


def convert_command(src: Path, out_root: Path, ecc_root: str, taken: set, stats: dict):
    name = src.stem
    text = src.read_text(encoding="utf-8", errors="replace")
    fm_lines, body_lines, _ = split_frontmatter(text)
    body = "\n".join(body_lines)

    meta = {}
    desc_value = ""
    arg_hint = ""
    out_fm = []

    for line in fm_lines:
        k = key_of(line)
        v = value_of(line)

        if k in FORBIDDEN_FM_KEYS:
            if k == "model":
                meta["model"] = v.strip("\"'")
            stats["fm_dropped"] += 1
            continue

        if k == "description":
            desc_value = v.strip().strip("\"'")
            continue

        if k == "argument-hint":
            arg_hint = v.strip().strip("\"'")
            continue

        if k in EXTRA_KEYS:
            if k != "name":
                meta[k] = v.strip("\"'")
            continue

        out_fm.append(line)

    # Nombre: el del comando; si choca con una skill existente, se distingue.
    final_name = name
    if final_name in taken:
        final_name = f"{name}-cmd"
        stats["renamed"] += 1
    taken.add(final_name)

    desc = ensure_trigger(desc_value or f"ECC command {name}.", final_name)

    # Frontmatter de salida.
    new_fm = ["---", f"name: {final_name}"]
    if arg_hint:
        new_fm.append(f'argument-hint: "{arg_hint}"')
    new_fm.append(f'description: "{desc}"')
    if meta:
        new_fm.append("metadata:")
        new_fm.append("  origin: ECC")
        new_fm.append("  kind: command")
        for mk, mv in meta.items():
            new_fm.append(f"  {mk}: {mv}")
    else:
        new_fm.append("metadata:")
        new_fm.append("  origin: ECC")
        new_fm.append("  kind: command")
    new_fm.append("---")
    new_fm.append("")

    # Cuerpo.
    body = body.replace("$ARGUMENTS", "**Entrada del usuario:** (el texto que acompana a la invocacion)")
    body = rewrite_body(body, stats)

    notices = []
    if meta.get("disable-model-invocation"):
        notices.append(
            "> **Invocacion explicita:** esta skill no se activa sola. "
            "El usuario debe pedirla por nombre."
        )
    if meta.get("agent"):
        notices.append(
            f"> **Delegacion:** para ejecutar este flujo, delegar en el agente "
            f"`{meta['agent']}`."
        )
    if notices:
        body = "\n".join(notices) + "\n\n" + body

    body, ref = split_long_body(body, final_name, stats)

    out_dir = out_root / final_name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    if ref:
        refs = out_dir / "references"
        refs.mkdir()
        (refs / ref[0]).write_text(ref[1], encoding="utf-8")

    new_text = "\n".join(new_fm) + body.strip() + "\n"
    new_text = rewrite_paths(new_text, ecc_root, f"__MCODE_SKILLS_ROOT__/{final_name}", stats)
    (out_dir / "SKILL.md").write_text(new_text, encoding="utf-8")

    return {"name": final_name, "origin": name}


def main():
    ap = argparse.ArgumentParser(description="Convierte comandos de ECC en skills de MCode.")
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True, help="Directorio de skills (mismo que convert_skills.py)")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src_root = ecc / "commands"
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    if not src_root.is_dir():
        print(f"ERROR: no existe {src_root}", file=sys.stderr)
        return 2

    taken = {p.name for p in out_root.iterdir() if p.is_dir()}
    stats = {"fm_dropped": 0, "renamed": 0, "body_split": 0, "paths_rewritten": 0}
    results = []
    for src in sorted(src_root.glob("*.md")):
        try:
            results.append(convert_command(src, out_root, str(ecc), taken, stats))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR en {src.name}: {exc}", file=sys.stderr)

    print(f"Comandos convertidos: {len(results)}")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps({"stats": stats, "commands": results}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
