#!/usr/bin/env python3
"""
apply_mcp_policy.py — instala la skill `mcp-on-demand` y añade a las skills y
agentes que dependen de un servidor MCP la regla de pedirlo cuando falte.

Por que existe: el port de ECC arrastra skills que asumen que certain
servidores MCP (Context7 sobre todo) ya estan conectados. Si no lo estan, el
agente tiene dos salidas malas: fingir la salida de una herramienta que no
tiene, o fallar en silencio. Esta politica convierte eso en una peticion
explicita al usuario en el momento en que la falta se nota.

Que hace:

  1. Copia `port-skills/<nombre>/` al arbol de skills destino.
  2. Localiza las skills y los agentes que mencionan un proveedor declarado en
     `profiles/mcp-providers.yaml` y les anade un bloque con la regla.
  3. Es idempotente: el bloque lleva un marcador, asi que relanzarlo no
     duplica nada.

Uso:
  python3 tools/apply_mcp_policy.py --skills <raiz_skills> [--agents <raiz_agentes>]
      [--providers profiles/mcp-providers.yaml] [--port-skills port-skills]
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

MARKER = "<!-- mcp-on-demand:regla -->"

BLOCK = """
{marker}
## Si el servidor MCP no esta configurado

Esta skill usa `{provider}`, que puede no estar conectado todavia. No des por
hecho que sus herramientas existen: comprueba la configuracion y, si falta,
**pidele al usuario que lo autorice** siguiendo la skill `mcp-on-demand`. Si
no puedes consultarlo, dilo con claridad en vez de inventar el resultado.
"""


def load_providers(path: Path) -> dict:
    """Lee el registro de proveedores (YAML plano, sin dependencias)."""
    try:
        import yaml
    except ImportError:
        print("ERROR: este script necesita PyYAML (pip install pyyaml)", file=sys.stderr)
        raise SystemExit(2)

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def mentioned(text: str, provider: str) -> bool:
    """True si el texto menciona el proveedor por nombre."""
    return bool(re.search(r"\b" + re.escape(provider) + r"\b", text, re.IGNORECASE))


def patch_text(text: str, providers: dict) -> tuple[str, list[str]]:
    """Anade el bloque a un fichero que menciona proveedores MCP."""
    if MARKER in text:
        return text, []
    hits = [p for p in providers if mentioned(text, p)]
    if not hits:
        return text, []
    block = "".join(
        BLOCK.format(marker=MARKER, provider=p) for p in sorted(hits)
    )
    # El bloque va antes de las secciones de cierre que ya usa ECC
    # ("## Related Skills", "## Related Commands"): asi queda visible sin
    # quedar fuera del cuerpo principal.
    tail = re.search(
        r"^## (Related|Dependencias|Referencias|Related Commands|Related Skills)",
        text,
        re.MULTILINE,
    )
    if tail:
        return text[: tail.start()] + block.lstrip("\n") + "\n" + text[tail.start() :], hits
    return text.rstrip("\n") + "\n" + block, hits


def install_port_skills(port_skills: Path, dest: Path) -> int:
    if not port_skills.is_dir():
        return 0
    n = 0
    for src in sorted(p for p in port_skills.iterdir() if p.is_dir()):
        out = dest / src.name
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(src, out, ignore=shutil.ignore_patterns(".DS_Store"))
        n += 1
    return n


def bundle_providers(dest: Path, providers_path: Path) -> str | None:
    """Copia el registro de proveedores junto a la skill.

    Sin esto, la skill instalada diria "mira profiles/mcp-providers.yaml del
    repositorio", que no existe en la maquina del usuario: solo esta en el
    repo de quien instalo. Con el registro al lado de la skill, el agente
    puede consultarlo siempre.
    """
    if not providers_path.is_file():
        return None
    ref_dir = dest / "mcp-on-demand" / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    target = ref_dir / "mcp-providers.yaml"
    shutil.copyfile(providers_path, target)
    return str(target)


def main():
    ap = argparse.ArgumentParser(description="Aplica la politica MCP bajo demanda.")
    ap.add_argument("--skills", required=True, help="Raiz de skills destino")
    ap.add_argument("--agents", default="", help="Raiz de agentes destino (opcional)")
    ap.add_argument(
        "--providers",
        default=str(Path(__file__).resolve().parent.parent / "profiles" / "mcp-providers.yaml"),
    )
    ap.add_argument(
        "--port-skills",
        default=str(Path(__file__).resolve().parent.parent / "port-skills"),
    )
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    skills_root = Path(args.skills).expanduser()
    providers = load_providers(Path(args.providers))
    if not providers:
        print("ERROR: el registro de proveedores esta vacio", file=sys.stderr)
        return 2

    installed = install_port_skills(Path(args.port_skills), skills_root)
    print(f"skills del port instaladas: {installed}")

    bundled = bundle_providers(skills_root, Path(args.providers))
    if bundled:
        print(f"registro de proveedores copiado a: {bundled}")

    patched_skills = {}
    for md in sorted(skills_root.glob("*/SKILL.md")):
        if md.parent.name == "mcp-on-demand":
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        new, hits = patch_text(text, providers)
        if hits:
            md.write_text(new, encoding="utf-8")
            patched_skills[md.parent.name] = hits

    patched_agents = {}
    if args.agents:
        agents_root = Path(args.agents).expanduser()
        # En MiniMax Code cada agente es un directorio con un agent.md dentro;
        # en ZCode es un .md suelto en la raiz. Se cubren las dos formas.
        agent_files = sorted(agents_root.glob("*.md")) + sorted(
            agents_root.glob("*/*.md")
        )
        for md in agent_files:
            text = md.read_text(encoding="utf-8", errors="replace")
            new, hits = patch_text(text, providers)
            if hits:
                md.write_text(new, encoding="utf-8")
                patched_agents[md.parent.name] = hits

    print(f"skills con la regla añadida: {len(patched_skills)}")
    for name, hits in sorted(patched_skills.items()):
        print(f"  {name:32} -> {', '.join(hits)}")
    print(f"agentes con la regla añadida: {len(patched_agents)}")
    for name, hits in sorted(patched_agents.items()):
        print(f"  {name:32} -> {', '.join(hits)}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            __import__("json").dumps(
                {
                    "port_skills_installed": installed,
                    "patched_skills": patched_skills,
                    "patched_agents": patched_agents,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
