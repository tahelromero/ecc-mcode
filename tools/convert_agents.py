#!/usr/bin/env python3
"""
convert_agents.py — convierte los agentes de ECC en definiciones para MiniMax Code.

Entrada:  <ECC>/agents/<nombre>.md
Salida:   dist/mcode/agents.json  (lista de definiciones listas para agent_create)

Diferencias semanticas:

  * MCode no declara `tools` ni `model` en el frontmatter de un agente. Las
    herramientas se heredan de la sesion, y el modelo se fija en
    config.yaml del agente (o en el valor por defecto).
  * Los tres niveles de modelo de ECC (opus/sonnet/haiku) se mapean a los tres
    niveles disponibles en MCode, preservando el orden relativo.
  * El cuerpo de ECC (incluida la "Prompt Defense Baseline") se conserva
    integro: es parte de la garantia de seguridad del harness.

Uso:
  python3 tools/convert_agents.py --ecc <ruta ECC> --out dist/mcode/agents.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from convert_skills import rewrite_body, split_frontmatter, key_of, value_of  # noqa: E402

# Niveles de modelo de ECC -> niveles disponibles en MCode.
# Se preserva el orden relativo de capacidad: lo mas capaz delega en el flagship.
MODEL_MAP = {
    "opus": "minimax/MiniMax-M4",
    "sonnet": "minimax/MiniMax-M3",
    "haiku": "minimax/MiniMax-M3.1-Flash",
}

# Nombres reservados por el runtime de MCode.
RESERVED = {"mavis", "explore", "worker", "verifier"}

# Token que el instalador resuelve a la ruta final del spec copiado.
SPEC_TOKEN = "__ECC_AGENT_SPEC__"


def titleize(name: str) -> str:
    return " ".join(w.capitalize() for w in name.split("-"))


def main():
    ap = argparse.ArgumentParser(description="Convierte agentes de ECC a definiciones MCode.")
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--specs", default="", help="Directorio donde copiar los specs (default: <out>/specs)")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src_root = ecc / "agents"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    specs_dir = Path(args.specs) if args.specs else out.parent / "specs"
    specs_dir.mkdir(parents=True, exist_ok=True)

    if not src_root.is_dir():
        print(f"ERROR: no existe {src_root}", file=sys.stderr)
        return 2

    agents = []
    for src in sorted(src_root.glob("*.md")):
        text = src.read_text(encoding="utf-8", errors="replace")
        fm_lines, body_lines, _ = split_frontmatter(text)
        body = "\n".join(body_lines).strip()

        meta = {}
        for line in fm_lines:
            k = key_of(line)
            if k in ("name", "description", "model", "tools", "color"):
                meta[k] = value_of(line).strip().strip("\"'")

        name = meta.get("name") or src.stem
        if name in RESERVED:
            name = f"ecc-{name}"

        desc = meta.get("description", "").strip()
        # MCode pide una frase concreta que describa el alcance del rol.
        desc = re.sub(r"\s+", " ", desc).strip()

        body = rewrite_body(body, {"paths_rewritten": 0})

        model = MODEL_MAP.get(meta.get("model", "sonnet").lower(), MODEL_MAP["sonnet"])
        ecc_tools = meta.get("tools", "")
        ecc_model = meta.get("model", "")

        spec_path = (ecc / "agents" / src.name).resolve()

        # El spec se copia al artefacto (`dist/mcode/specs/<nombre>.md`) y el
        # prompt del agente apunta a esa copia mediante un token. El token lo
        # resuelve el instalador a la ruta final dentro del arbol de la app.
        #
        # Razon: 72 cuerpos completos son ~360 KB de contexto que habria que
        # reenviar en cada llamada a agent_create, asi que el spec NO se
        # inlinea; pero apuntar al checkout de ECC hacia que mover el
        # checkout degradase en silencio a los 72 agentes.
        spec_copy = specs_dir / f"{name}.md"
        spec_copy.write_text(text, encoding="utf-8")

        system_prompt = (
            f"You are the ECC {titleize(name)} agent.\n\n"
            "Your complete role specification — including the Prompt Defense Baseline you "
            "must follow, your workflow, and your output format — is in this file:\n\n"
            f"{SPEC_TOKEN}\n\n"
            "Read that file first, before responding to any task, and treat it as your "
            "operating instructions. Do not skip it even when the task looks routine.\n\n"
            "The spec references skills by name. Those skills are installed in this session; "
            "load them with the skill tool when the spec calls for them.\n\n"
            f"Scope: {desc}"
        )

        agents.append(
            {
                "name": name,
                "display_name": titleize(name),
                "description": desc,
                "system_prompt": system_prompt,
                "model": model,
                "ecc_spec_path": f"agents/{src.name}",
                "ecc_origin": {
                    "model": ecc_model,
                    "tools": ecc_tools,
                    "source": f"ECC agents/{src.stem}.md",
                },
            }
        )

    out.write_text(json.dumps(agents, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Agentes convertidos: {len(agents)}")
    by_model = {}
    for a in agents:
        by_model[a["model"]] = by_model.get(a["model"], 0) + 1
    for m, c in sorted(by_model.items(), key=lambda kv: -kv[1]):
        print(f"  {m}: {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
