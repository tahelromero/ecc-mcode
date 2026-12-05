#!/usr/bin/env python3
"""
convert_zcode_hooks.py — traduce los hooks de ECC al formato de hooks de ZCode.

Entrada:  <ECC>/hooks/hooks.json
Salida:   <out>/hooks-config.json   (bloque `hooks` de ~/.zcode/cli/config.json)
          <out>/hooks-report.json

Formato de hooks en ZCode (verificado contra `diagnosing-hooks`):

  {
    "hooks": {
      "enabled": true,                 # obligatorio: por defecto NO se ejecutan
      "events": {
        "<Evento>": [ { "matcher": "...", "hooks": [ { "type": "command", ... } ] } ]
      }
    }
  }

Diferencias con MCode que este conversor tiene en cuenta:

  * Los hooks de configuracion estan DESACTIVADOS por defecto: hay que poner
    `hooks.enabled: true` o no se ejecuta ninguno.
  * ZCode admite exactamente siete eventos. ECC usa ocho: `PreCompact` y
    `SessionEnd` no existen en ZCode y sus handlers se descartan.
  * `PostToolUseFailure` SI existe en ZCode: no hay que montarlo sobre otro
    evento como en MCode.
  * Los matchers de ZCode son expresiones regulares sensibles a mayusculas que
    se prueban contra el NOMBRE DE LA HERRAMIENTA (`Bash`, `Read`, `Write`,
    `Edit`, `Agent`) — los mismos nombres que usa Claude Code y que ya usan los
    hooks de ECC. No hace falta traducirlos.
  * `timeout` va en SEGUNDOS para `type: "command"`.
  * El timeout por defecto de ZCode son 60 s; se recorta a 10 s para que un hook
    colgado no detenga la sesion.

Uso:
  python3 tools/convert_zcode_hooks.py --ecc <ruta ECC> --out dist/zcode
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Los siete eventos que admite ZCode.
SUPPORTED_EVENTS = {
    "SessionStart",
    "UserPromptSubmit",
    "PreToolUse",
    "PermissionRequest",
    "PostToolUse",
    "PostToolUseFailure",
    "Stop",
}

# Herramientas que no existen en ZCode.
UNSUPPORTED_TOOLS = {"PowerShell"}

MAX_TIMEOUT = 10
DEFAULT_TIMEOUT = 5


def translate_matcher(matcher: str | None):
    """Devuelve (matcher|None, herramientas descartadas).

    `.*` se convierte en la ausencia de matcher (ZCode ejecuta siempre los
    handlers sin matcher).
    """
    if not matcher:
        return None, []
    if matcher == ".*":
        return None, []

    dropped = []
    parts = []
    for raw in matcher.split("|"):
        part = raw.strip()
        if part in UNSUPPORTED_TOOLS:
            dropped.append(part)
            continue
        parts.append(part)

    if not parts:
        return None, dropped
    return "|".join(dict.fromkeys(parts)), dropped


def classify(command: str):
    """Clasifica el patron de bootstrap de un handler de ECC."""
    args = ""
    if '"' in command:
        args = command.rsplit('"', 1)[-1].strip()

    if "lifecycle-hook-bootstrap.js" in command:
        return "lifecycle", args

    if ".cli()" in command:
        targets = re.findall(r"scripts/hooks/([a-z0-9-]+\.js)", command)
        target = targets[0] if targets else ""
        return "direct", f"{target} {args}".strip()

    return "plugin", args


def build_command(mode: str, args: str, shim_token: str) -> str | None:
    parts = args.split() if args else []
    if mode == "plugin":
        if not parts:
            return None
        return f"{shim_token} plugin {' '.join(parts)}"
    if mode == "lifecycle":
        if len(parts) < 4:
            return None
        return f"{shim_token} lifecycle {' '.join(parts[:4])}"
    if mode == "direct":
        if not parts:
            return None
        return f"{shim_token} direct {' '.join(parts)}"
    return None


def timeout_for(original) -> int:
    """Los timeouts de ECC estan en SEGUNDOS, no en milisegundos."""
    if original is not None:
        try:
            seconds = float(str(original).strip())
        except ValueError:
            seconds = DEFAULT_TIMEOUT
        if seconds >= 1:
            return max(1, min(MAX_TIMEOUT, int(round(seconds))))
    return DEFAULT_TIMEOUT


def handler_label(mode: str, args: str) -> str:
    parts = args.split()
    if mode == "plugin":
        if len(parts) > 2 and parts[1].endswith("run-with-flags.js"):
            return f"ECC {parts[2]}"
        if len(parts) > 1 and parts[1].endswith(".js"):
            return f"ECC {parts[1].split('/')[-1].replace('.js', '')}"
        return "ECC hook"
    if mode == "lifecycle":
        return f"ECC {parts[0]}" if parts else "ECC hook"
    if mode == "direct":
        script = parts[0].split("/")[-1].replace(".js", "") if parts else "hook"
        return f"ECC {script}"
    return "ECC hook"


def main():
    ap = argparse.ArgumentParser(description="Traduce los hooks de ECC al formato ZCode.")
    ap.add_argument("--ecc", required=True)
    ap.add_argument("--out", required=True, help="Directorio de salida")
    ap.add_argument("--shim", default="", help="Ruta del shim zcode-hook.sh")
    args = ap.parse_args()

    ecc = Path(args.ecc).resolve()
    src = ecc / "hooks" / "hooks.json"
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    shim = args.shim or str(
        Path(__file__).resolve().parent.parent / "hooks" / "zcode-hook.sh"
    )
    # En el artefacto se deja un token: la ruta absoluta se resuelve al instalar.
    shim_token = "__ZCODE_HOOK_SHIM__"

    data = json.loads(src.read_text(encoding="utf-8"))
    events: dict = {}
    report = {"handlers": [], "dropped": []}

    for event, groups in data.get("hooks", {}).items():
        if event not in SUPPORTED_EVENTS:
            for group in groups:
                for handler in group.get("hooks", []):
                    report["dropped"].append(
                        {
                            "event": event,
                            "reason": f"el evento {event} no existe en ZCode",
                            "command": handler.get("command", "")[:120],
                        }
                    )
            continue

        for group in groups:
            matcher, dropped_tools = translate_matcher(group.get("matcher"))
            for handler in group.get("hooks", []):
                mode, args_str = classify(handler.get("command", ""))
                command = build_command(mode, args_str, shim_token)
                label = handler_label(mode, args_str)

                if command is None:
                    report["dropped"].append(
                        {"event": event, "reason": "no se pudo derivar el comando"}
                    )
                    continue

                if matcher is None and dropped_tools and group.get("matcher") in UNSUPPORTED_TOOLS:
                    report["dropped"].append(
                        {
                            "event": event,
                            "reason": f"{group.get('matcher')} no existe en ZCode",
                        }
                    )
                    continue

                entry = {
                    "type": "command",
                    "command": command,
                    "timeout": timeout_for(handler.get("timeout")),
                    "statusMessage": label[:64],
                }

                bucket = events.setdefault(event, [])
                if matcher is None:
                    bucket.append({"hooks": [entry]})
                else:
                    bucket.append({"matcher": matcher, "hooks": [entry]})

                report["handlers"].append(
                    {
                        "event": event,
                        "matcher_in": group.get("matcher"),
                        "matcher_out": matcher,
                        "mode": mode,
                        "timeout": entry["timeout"],
                        "dropped_tools": dropped_tools,
                    }
                )

    config = {"hooks": {"enabled": True, "events": events}}
    (out / "hooks-config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out / "hooks-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    total = sum(len(g["hooks"]) for gs in events.values() for g in gs)
    print(f"Hooks generados: {total} en {len(events)} eventos")
    for ev, groups in events.items():
        n = sum(len(g["hooks"]) for g in groups)
        print(f"  {ev:20} {n} handlers")
    print(f"Descartados: {len(report['dropped'])}")
    for d in report["dropped"]:
        print(f"  - {d['event']}: {d['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
