#!/usr/bin/env python3
"""
measure_hooks.py — mide el tiempo real de ejecucion de los hooks de ECC.

MCode concede 10 s por handler y comparte 15 s entre todos los handlers que
coinciden en un mismo evento (3 s para SessionEnd). Este script mide cuanto
tarda cada hook para decidir que cabe en el presupuesto.

Uso:
  python3 tools/measure_hooks.py --ecc <ruta ECC>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths import ecc_root as _ecc_root  # noqa: E402

# El checkout de ECC sale de profiles/paths.yaml (o de ECC_ROOT en el entorno),
# no de una ruta escrita a mano. El normalizador se busca junto al script.
ECC = os.environ.get("ECC_ROOT", "").strip() or _ecc_root()
NORMALIZER = str(Path(__file__).resolve().parent.parent / "hooks" / "normalize-hook-input.js")

# (evento, hookId, script relativo, perfiles)
TARGETS = [
    ("PreToolUse", "pre:bash", "scripts/hooks/pre-bash-dispatcher.js", None),
    ("PreToolUse", "pre:write:doc-file-warning", "scripts/hooks/doc-file-warning.js", "standard,strict"),
    ("PreToolUse", "pre:edit-write:suggest-compact", "scripts/hooks/suggest-compact.js", "standard,strict"),
    ("PreToolUse", "pre:observe", "scripts/hooks/observe-runner.js", "standard,strict"),
    ("PreToolUse", "pre:governance-capture", "scripts/hooks/governance-capture.js", "standard,strict"),
    ("PreToolUse", "pre:config-protection", "scripts/hooks/config-protection.js", "standard,strict"),
    ("PreToolUse", "pre:mcp-health-check", "scripts/hooks/mcp-health-check.js", "standard,strict"),
    ("PreToolUse", "pre:edit-write:gateguard", "scripts/hooks/gateguard-fact-force.js", "standard,strict"),
    ("PreToolUse", "pre:hookify-runtime", "scripts/hooks/hookify-runtime.js", "minimal,standard,strict"),
    ("UserPromptSubmit", "prompt:hookify-runtime", "scripts/hooks/hookify-runtime.js", "minimal,standard,strict"),
    ("UserPromptSubmit", "user-prompt:context-gate", "scripts/hooks/context-gate.js", "standard,strict"),
    ("PreCompact", "pre:compact", "scripts/hooks/pre-compact.js", "standard,strict"),
    ("SessionStart", "session-start", "scripts/hooks/session-start-bootstrap.js", None),
    ("SessionStart", "session-start:plan-canvas", "scripts/hooks/plan-canvas-sessions.js", "standard,strict"),
]


def payload(event: str, tool: str = "bash") -> str:
    return json.dumps(
        {
            "hook_event_name": event,
            "session_id": "00000000-0000-4000-8000-000000000000",
            "cwd": "/tmp",
            "tool_name": tool,
            "tool_input": {"command": "echo hello", "file_path": "/tmp/x.md"},
        }
    )


def run(event, hook_id, rel, profiles, data) -> tuple:
    env_prefix = ["env", f"ECC_PLUGIN_ROOT={ECC}", f"CLAUDE_PLUGIN_ROOT={ECC}"]
    if profiles is None:
        cmd = env_prefix + ["node", f"{ECC}/{rel}"]
    else:
        cmd = env_prefix + [
            "node",
            f"{ECC}/scripts/hooks/plugin-hook-bootstrap.js",
            "node",
            "scripts/hooks/run-with-flags.js",
            hook_id,
            rel,
            profiles,
        ]
    t0 = time.monotonic()
    proc = subprocess.run(
        cmd,
        input=data,
        capture_output=True,
        text=True,
        timeout=40,
    )
    elapsed = (time.monotonic() - t0) * 1000
    return elapsed, proc.returncode, proc.stdout, proc.stderr


def main():
    global ECC
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecc", default=ECC)
    args = ap.parse_args()
    ECC = args.ecc
    if not ECC or not Path(ECC).is_dir():
        print(f"ERROR: checkout de ECC no encontrado: {ECC!r}", file=sys.stderr)
        return 2

    results = []
    for event, hook_id, rel, profiles in TARGETS:
        data = payload(event)
        # Se normaliza primero, igual que hara el shim en produccion.
        norm = subprocess.run(
            ["node", NORMALIZER], input=data, capture_output=True, text=True
        ).stdout
        try:
            ms, rc, out, err = run(event, hook_id, rel, profiles, norm)
        except subprocess.TimeoutExpired:
            ms, rc, out, err = 40000, -1, "", "TIMEOUT"
        results.append((event, hook_id, rel, ms, rc, out[:80], err[:120]))
        flag = "OK " if ms < 10000 and rc in (0, 1, 2) else "!! "
        print(f"{flag}{ms:8.0f}ms  rc={rc:<3} {event:18} {hook_id}")

    print("\n--- detalle ---")
    for event, hook_id, rel, ms, rc, out, err in results:
        print(f"{event} | {hook_id} | {ms:.0f}ms | rc={rc}")
        if err.strip():
            print(f"    stderr: {err.strip()[:150]}")
        if out.strip():
            print(f"    stdout: {out.strip()[:150]!r}")

    total = {}
    for event, hook_id, rel, ms, rc, out, err in results:
        total[event] = total.get(event, 0) + ms
    print("\n--- presupuesto por evento (limite MCode: 15s; SessionEnd: 3s) ---")
    for event, ms in sorted(total.items()):
        limit = 15000
        print(f"{event:20} {ms:7.0f}ms  {'OK' if ms < limit else 'EXCEDE'} (limite {limit}ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
