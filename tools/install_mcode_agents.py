#!/usr/bin/env python3
"""
install_mcode_agents.py — materializa los agentes de ECC en el arbol de
MiniMax Code.

Por que existe: `convert_agents.py` produce `dist/mcode/agents.json`, una
descripcion de los 72 agentes, pero el runtime de MCode no la lee: cada agente
es un DIRECTORIO con tres ficheros dentro:

    <raiz_agentes>/<nombre>/
        agent.md             frontmatter (name, description, x-mavis) + prompt
        config.yaml          modelo del agente
        .agent-instance-id   identidad de la instancia

Este script es el que escribe esos ficheros. Antes de existir, `build.sh
--install` instalaba solo las skills, de modo que en una maquina nueva los
agentes y los hooks se quedaban en la build anterior sin avisar.

Decisiones:

  * El prompt del agente NO se inlinea (72 specs completos son ~360 KB que
    habria que reenviar en cada carga). Se enruta a un fichero `ecc-spec.md`
    que se copia junto al agente, de modo que el agente instalado es
    autocontenido y no depende del checkout de ECC.
  * El `avatar` y el `.agent-instance-id` existentes se conservan: son
    identidad visual y de instancia, no contenido, y rehacerlos en cada
    instalacion dariaSemantic diff espurio al operador.
  * No borra nada. Un agente que desaparece del catalogo se reporta en el
    doctor, pero no se borra solo.

Uso:
  python3 tools/install_mcode_agents.py --agents "$HOME/.minimax/agents" \
      --dist dist/mcode
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from yamlout import scalar  # noqa: E402

SPEC_TOKEN = "__ECC_AGENT_SPEC__"
SPEC_FILENAME = "ecc-spec.md"
AVATAR_PREFIX = "mavis-agent-avatar://default/v1/"


def titleize(name: str) -> str:
    return " ".join(w.capitalize() for w in name.split("-"))


def existing_avatar(agent_md: Path) -> str | None:
    """Lee el avatar ya instalado, si lo hay."""
    if not agent_md.is_file():
        return None
    for line in agent_md.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("avatar:"):
            return stripped.split(":", 1)[1].strip().strip("'\"")
    return None


def fallback_avatar(name: str) -> str:
    """Avatar determinista para un agente que aun no existe.

    Se deriva del nombre para que dos instalaciones den el mismo resultado y
    el diff del repositorio de la app no cambie en cada rebuild.
    """
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    return f"{AVATAR_PREFIX}{int(digest, 16) % 10}"


def render_agent_md(agent: dict, spec_path: Path, avatar: str) -> str:
    """Construye el agent.md: frontmatter YAML + prompt del agente."""
    prompt = agent["system_prompt"].replace(SPEC_TOKEN, str(spec_path))
    return (
        "---\n"
        f"name: {scalar(agent['name'])}\n"
        f"description: {scalar(agent.get('description', ''))}\n"
        "x-mavis:\n"
        f"  displayName: {scalar(agent.get('display_name') or titleize(agent['name']))}\n"
        f"  avatar: {scalar(avatar)}\n"
        "---\n"
        "\n"
        f"{prompt.rstrip()}\n"
    )


def main():
    ap = argparse.ArgumentParser(description="Instala los agentes de ECC en MiniMax Code.")
    ap.add_argument("--agents", required=True, help="Raiz de agentes (p.ej. ~/.minimax/agents)")
    ap.add_argument("--dist", default="", help="Directorio dist/mcode (default: ../dist/mcode)")
    ap.add_argument("--report", default="", help="Fichero JSON de informe")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent.parent
    dist = Path(args.dist) if args.dist else here / "dist" / "mcode"
    agents_root = Path(args.agents).expanduser()

    manifest = dist / "agents.json"
    specs_dir = dist / "specs"
    if not manifest.is_file():
        print(f"ERROR: no existe {manifest} — ejecuta primero tools/convert_agents.py", file=sys.stderr)
        return 2
    if not specs_dir.is_dir():
        print(f"ERROR: no existe {specs_dir} — el catalogo de specs esta vacio", file=sys.stderr)
        return 2

    agents = json.loads(manifest.read_text(encoding="utf-8"))
    agents_root.mkdir(parents=True, exist_ok=True)

    installed = []
    reused_id = 0
    new_id = 0
    missing_spec = []

    for agent in agents:
        name = agent["name"]
        target_dir = agents_root / name
        target_dir.mkdir(parents=True, exist_ok=True)

        spec_src = specs_dir / f"{name}.md"
        if not spec_src.is_file():
            missing_spec.append(name)
            continue
        spec_dst = target_dir / SPEC_FILENAME
        spec_dst.write_text(spec_src.read_text(encoding="utf-8"), encoding="utf-8")

        agent_md = target_dir / "agent.md"
        avatar = existing_avatar(agent_md) or fallback_avatar(name)
        agent_md.write_text(
            render_agent_md(agent, spec_dst, avatar),
            encoding="utf-8",
        )

        (target_dir / "config.yaml").write_text(
            f"model: {agent.get('model', 'minimax/MiniMax-M3')}\n",
            encoding="utf-8",
        )

        instance_id = target_dir / ".agent-instance-id"
        if instance_id.is_file() and instance_id.read_text(encoding="utf-8").strip():
            reused_id += 1
        else:
            instance_id.write_text(str(uuid.uuid4()) + "\n", encoding="utf-8")
            new_id += 1

        installed.append(name)

    print(f"Agentes instalados: {len(installed)} en {agents_root}")
    print(f"  .agent-instance-id reutilizados: {reused_id} | nuevos: {new_id}")
    if missing_spec:
        print(f"  AVISO: sin spec copiado ({len(missing_spec)}): {', '.join(missing_spec)}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps(
                {
                    "installed": installed,
                    "instance_ids_reused": reused_id,
                    "instance_ids_created": new_id,
                    "missing_spec": missing_spec,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    return 1 if missing_spec else 0


if __name__ == "__main__":
    raise SystemExit(main())
