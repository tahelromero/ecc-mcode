#!/usr/bin/env python3
"""
convert_hooks.py — traduce los hooks de ECC (formato Claude Code) al formato de
hooks de MiniMax Code.

Entrada:  <ECC>/hooks/hooks.json
Salida:   <out>/hooks.json   (formato MCode) + <out>/hooks-report.json

Traducciones aplicadas:

  * Eventos: los que existen en ambos se mantienen. `PostToolUseFailure` no
    existe en MCode; sus dos handlers se montan sobre `PostToolUse`, que es
    donde MCode reporta el fin de una herramienta.
  * Matchers: nombres de herramienta de Claude ("Bash", "Write", "Skill") por
    los nombres nativos de MCode ("bash", "write", "skill"). `^mcp__` se
    traduce a `mcp_invoke`, que es como MCode enruta las herramientas MCP.
    `PowerShell` se descarta: MCode no tiene esa herramienta.
    `.*` se convierte en la ausencia de matcher (se ejecuta siempre).
  * Bootstrap: el inline `node -e "..."` de Claude se sustituye por
    `ecc-hook.sh`, que normaliza el payload y aísla el estado de ECC.
  * Timeout: MCode admite de 1 a 10 s. Los timeouts de ECC (30 s) se recortan.
  * `SessionEnd` comparte solo 3 s en MCode, asi que su timeout se recorta a 2.

Uso:
  python3 tools/convert_hooks.py --ecc <ruta ECC> --out dist/mcode
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Herramientas de Claude Code -> nombres nativos de MCode.
TOOL_MAP = {
    "Bash": "bash",
    "Read": "read",
    "Write": "write",
    "Edit": "edit",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "Grep": "grep",
    "Glob": "glob",
    "Task": "task",
    "Skill": "skill",
    "TodoWrite": "todowrite",
    "WebFetch": "web_fetch",
    "WebSearch": "web_search",
}

# Eventos que no existen en MCode -> evento en el que se monta.
EVENT_FALLBACK = {"PostToolUseFailure": "PostToolUse"}

MAX_TIMEOUT = 10
SESSION_END_TIMEOUT = 2

# Token que el instalador resuelve a la ruta final del shim. En vez de una
# ruta absoluta, para que dist/ no dependa de donde este el port.
SHIM_TOKEN = "__MCODE_HOOK_SHIM__"


def translate_matcher(matcher: str | None):
    """Devuelve (matcher_traducido|None, herramientas_descartadas)."""
    if not matcher:
        return None, []
    if matcher == ".*":
        return None, []

    dropped = []
    parts = []
    for raw in matcher.split("|"):
        part = raw.strip()
        if part == "PowerShell":
            dropped.append(part)
            continue
        if part == "^mcp__":
            # En MCode las herramientas MCP se invocan con la herramienta mcp_invoke.
            parts.append("mcp_invoke")
            continue
        parts.append(TOOL_MAP.get(part, part))

    if not parts:
        return None, dropped
    # MCode hace match exacto de nombres separados por |.
    return "|".join(dict.fromkeys(parts)), dropped


def classify(command: str):
    """Clasifica el patron de bootstrap de un handler de ECC."""
    args = ""
    if '"' in command:
        args = command.rsplit('"', 1)[-1].strip()

    if "lifecycle-hook-bootstrap.js" in command:
        return "lifecycle", args

    if ".cli()" in command:
        # Dispatch directo: el objetivo es el unico scripts/hooks/*.js del inline.
        targets = [t for t in re.findall(r"scripts/hooks/([a-z0-9-]+\.js)", command)]
        target = targets[0] if targets else ""
        return "direct", f"{target} {args}".strip()

    # Bootstrap de plugin: los argumentos ya vienen con el modo y la ruta.
    return "plugin", args


def build_command(mode: str, args: str, shim: str) -> str | None:
    parts = args.split() if args else []
    if mode == "plugin":
        if not parts:
            return None
        # args = "<mode> <relPath> [extra...]"
        return f"{shim} plugin {' '.join(parts)}"
    if mode == "lifecycle":
        if len(parts) < 4:
            return None
        return f"{shim} lifecycle {' '.join(parts[:4])}"
    if mode == "direct":
        if not parts:
            return None
        return f"{shim} direct {' '.join(parts)}"
    return None


def timeout_for(event: str, original) -> int:
    """Traduce el timeout de ECC al rango de MCode (1-10 s).

    OJO: los timeouts de ECC estan en SEGUNDOS, no en milisegundos.
    """
    if event == "SessionEnd":
        # MCode comparte solo 3 s entre los hooks de SessionEnd.
        return SESSION_END_TIMEOUT
    if original is not None:
        try:
            seconds = float(str(original).strip())
        except ValueError:
            seconds = 5
        if seconds >= 1:
            return max(1, min(MAX_TIMEOUT, int(round(seconds))))
    return 5


def handler_label(mode: str, args: str) -> str:
    """Etiqueta legible para Settings (<=64 caracteres)."""
    parts = args.split()
    if mode == "plugin":
        # node scripts/hooks/run-with-flags.js <hookId> <rel> <profiles>
        if len(parts) > 2 and parts[1].endswith("run-with-flags.js"):
            return f"ECC {parts[2]}"
        # node scripts/hooks/<script>.js  (hooks que no pasan por run-with-flags)
        if len(parts) > 1 and parts[1].endswith(".js"):
            return f"ECC {parts[1].split('/')[-1].replace('.js', '')}"
        return "ECC hook"
    if mode == "lifecycle":
        return f"ECC {parts[0]}" if parts else "ECC hook"
    if mode == "direct":
        script = parts[0].split("/")[-1].replace(".js", "") if parts else "hook"
        return f"ECC posttooluse {parts[1]}" if len(parts) > 1 else f"ECC {script}"
    return "ECC hook"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True, help="Directorio de salida (contiene hooks.json)")
    ap.add_argument("--shim", default="", help=f"Ruta o token del shim (default: {SHIM_TOKEN})")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src = ecc / "hooks" / "hooks.json"
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    shim = args.shim or SHIM_TOKEN

    data = json.loads(src.read_text(encoding="utf-8"))
    hooks: dict = {}
    report = {"handlers": [], "dropped": []}

    for event, groups in data.get("hooks", {}).items():
        mcode_event = EVENT_FALLBACK.get(event, event)
        for group in groups:
            matcher, dropped_tools = translate_matcher(group.get("matcher"))
            for handler in group.get("hooks", []):
                mode, args = classify(handler.get("command", ""))
                command = build_command(mode, args, shim)
                label = handler_label(mode, args)

                if command is None:
                    report["dropped"].append(
                        {"event": event, "reason": "no se pudo derivar el comando", "args": args}
                    )
                    continue

                # Un handler cuyo unico matcher era PowerShell no tiene equivalente.
                if matcher is None and dropped_tools and group.get("matcher") == "PowerShell":
                    report["dropped"].append(
                        {"event": event, "reason": "PowerShell no existe en MCode", "args": args}
                    )
                    continue

                entry = {
                    "type": "command",
                    "name": label[:64],
                    "command": command,
                    "timeout": timeout_for(mcode_event, handler.get("timeout")),
                }

                bucket = hooks.setdefault(mcode_event, [])
                if matcher is None:
                    bucket.append({"hooks": [entry]})
                else:
                    bucket.append({"matcher": matcher, "hooks": [entry]})

                report["handlers"].append(
                    {
                        "event": event,
                        "mcode_event": mcode_event,
                        "matcher_in": group.get("matcher"),
                        "matcher_out": matcher,
                        "mode": mode,
                        "timeout": entry["timeout"],
                        "dropped_tools": dropped_tools,
                    }
                )

    out_file = out / "hooks.json"
    out_file.write_text(
        json.dumps({"enabled": True, "hooks": hooks}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out / "hooks-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    total = sum(len(g["hooks"]) for gs in hooks.values() for g in gs)
    print(f"Hooks generados: {total} en {len(hooks)} eventos")
    for ev, groups in hooks.items():
        n = sum(len(g["hooks"]) for g in groups)
        print(f"  {ev:18} {n} handlers")
    print(f"Descartados: {len(report['dropped'])}")
    for d in report["dropped"]:
        print(f"  - {d['event']}: {d['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
