#!/usr/bin/env python3
"""
convert_zcode_agents.py — convierte los agentes de ECC a subagentes de ZCode.

Entrada:  <ECC>/agents/<nombre>.md
Salida:   <out>/agents/<nombre>.md

Un subagente de ZCode es un archivo `.md` en `~/.zcode/agents/` con frontmatter
YAML y el cuerpo como prompt del sistema. Claves que el runtime reconoce
(verificado contra `parseSubagentMarkdown` en el binario de ZCode):

  - `name` (obligatorio), `description` (obligatorio)
  - `model`            -> <providerId>/<modelId>
  - `tools`, `disallowedTools`, `skills`
  - `color`, `permissionMode`, `maxTurns`, `background`, `injectAgentsMd`

A diferencia de MCode, aqui el cuerpo se INLINEA: ZCode usa el cuerpo del
archivo como prompt del sistema, de modo que el subagente es autocontenido y
no depende de que el checkout de ECC siga presente en disco.

El mapeo de niveles de ECC a modelos de ZCode vive en
`profiles/zcode-models.yaml`, que es editable a mano.

Uso:
  python3 tools/convert_zcode_agents.py --ecc <ruta ECC> --out dist/zcode/agents \
      --models profiles/zcode-models.yaml --report dist/report-zcode-agents.json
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

# Colores que acepta el runtime de ZCode.
VALID_COLORS = {
    "red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan",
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


def load_models(path: Path) -> tuple[str, dict]:
    """Lee profiles/zcode-models.yaml (formato plano, sin dependencias)."""
    provider = ""
    levels = {}
    section = ""
    for raw in path.read_text(encoding="utf-8").split("\n"):
        line = raw.split("#")[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                if k == "provider":
                    provider = v
                    section = ""
                elif k == "levels":
                    section = "levels"
                else:
                    section = ""
            continue
        if section == "levels" and ":" in line:
            k, v = line.strip().split(":", 1)
            levels[k.strip()] = v.strip()
    if not provider or not levels:
        raise SystemExit(f"ERROR: {path} incompleto (provider y levels son obligatorios)")
    return provider, levels


def normalize_tools(value) -> str:
    if isinstance(value, (list, tuple)):
        parts = [str(p).strip() for p in value]
    else:
        v = str(value).strip()
        if v.startswith("[") and v.endswith("]"):
            v = v[1:-1]
        parts = [p.strip().strip("\"'") for p in v.split(",")]
    # Los nombres de herramienta de ZCode son los de Claude Code (Bash, Read,
    # Write, Edit, Agent), asi que no hace falta traducirlos.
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


def convert_agent(src: Path, out_dir: Path, ecc_root: str, provider: str, levels: dict, stats):
    name = src.stem
    text = src.read_text(encoding="utf-8", errors="replace")
    fm_lines, body_lines = split_frontmatter(text)
    data = parse_frontmatter(fm_lines)

    values = {k: v for k, v in data.items() if isinstance(v, str)}
    for key in ("tools",):
        if key in data:
            values[key] = data[key]

    desc = " ".join(values.get("description", "").split())
    if not desc:
        desc = f"Subagente de ECC: {name}."
        stats["description_synthesized"] += 1

    head = [f"name: {name}", f"description: {scalar(desc)}"]

    level = values.get("model", "").strip().lower()
    model_id = levels.get(level)
    if model_id:
        head.append(f"model: {provider}/{model_id}")
        key = f"model_{level}"
        stats[key] = stats.get(key, 0) + 1
    else:
        # Sin modelo explicito, el subagente usa el modelo de la sesion.
        stats["model_default"] = stats.get("model_default", 0) + 1

    if values.get("tools"):
        head.append(f"tools: {normalize_tools(values['tools'])}")

    color = values.get("color", "").strip().lower()
    if color:
        if color in VALID_COLORS:
            head.append(f"color: {color}")
        else:
            stats["color_dropped"] += 1

    body = "\n".join(body_lines).strip()

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{name}.md"
    content = "---\n" + "\n".join(head) + "\n---\n\n" + body + "\n"
    content = rewrite_paths(content, ecc_root, stats)
    out_file.write_text(content, encoding="utf-8")

    return {
        "name": name,
        "level": level,
        "model": f"{provider}/{model_id}" if model_id else "",
        "body_lines": len(body.split("\n")),
        "body_chars": len(body),
    }


def main():
    ap = argparse.ArgumentParser(description="Convierte agentes de ECC a subagentes de ZCode.")
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True, help="Directorio de salida para agents/")
    ap.add_argument("--models", required=True, help="YAML con el mapeo de niveles a modelos")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src_root = ecc / "agents"
    out_root = Path(args.out).resolve()
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    provider, levels = load_models(Path(args.models).resolve())

    stats = {
        "description_synthesized": 0,
        "model_default": 0,
        "color_dropped": 0,
        "paths_rewritten": 0,
    }
    results = []
    for src in sorted(src_root.glob("*.md")):
        try:
            results.append(convert_agent(src, out_root, str(ecc), provider, levels, stats))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR en {src.name}: {exc}", file=sys.stderr)
            stats.setdefault("errors", []).append({"name": src.stem, "error": str(exc)})

    print(f"Subagentes convertidos: {len(results)}")
    print(f"  proveedor: {provider}")
    for k, v in stats.items():
        if k != "errors":
            print(f"  {k}: {v}")
    if "errors" in stats:
        print(f"  errors: {len(stats['errors'])}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps(
                {"stats": stats, "provider": provider, "levels": levels, "agents": results},
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
