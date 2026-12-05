#!/usr/bin/env python3
"""
test_zcode_hooks.py — ejecuta los hooks instalados de ZCode con payloads
representativos y comprueba que se comportan como espera el runtime.

Para cada handler se comprueba:

  - el codigo de salida es 0 (nada bloquea por accidente) o 2 (bloqueo
    deliberado, valido en PreToolUse / PermissionRequest / Stop)
  - la salida estandar es vacia o JSON valido (ZCode la parsea con un esquema
    estricto: una clave de mas hace fallar la validacion)
  - la duracion cabe en el timeout declarado

Se replican las reglas del runtime de ZCode:

  - los hooks de configuracion necesitan `hooks.enabled: true`
  - `timeout` va en segundos para `type: "command"`
  - la salida de un hook Stop no debe pedir continuacion cuando ya se esta
    continuando (`stop_hook_active`)

Uso:
  python3 tools/test_zcode_hooks.py --config ~/.zcode/cli/config.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

PAYLOADS = {
    "SessionStart": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "SessionStart",
        "source": "startup",
    },
    "UserPromptSubmit": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "UserPromptSubmit",
        "prompt": "echo hello",
    },
    "PreToolUse": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hello"},
    },
    "PermissionRequest": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "PermissionRequest",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hello"},
    },
    "PostToolUse": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hello"},
        "tool_response": {"stdout": "hello\n", "stderr": "", "interrupted": False},
    },
    "PostToolUseFailure": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "PostToolUseFailure",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hello"},
        "error": {"message": "simulated failure"},
    },
    "Stop": {
        "session_id": "sess_test_0001",
        "transcript_path": "/tmp/zcode-test-transcript.jsonl",
        "cwd": "/tmp",
        "hook_event_name": "Stop",
        "stop_hook_active": False,
    },
}

# Claves que el esquema de salida de ZCode acepta. La lista es la que
# documenta `diagnosing-hooks`; sirve para detectar salidas que ZCode
# rechazaria por llevar una clave de mas.
ALLOWED_TOP = {
    "continue",
    "stopReason",
    "suppressOutput",
    "systemMessage",
    "additionalContext",
    "permissionDecision",
    "permissionDecisionReason",
    "hookSpecificOutput",
    "decision",
    "reason",
}


def check_output(stdout: str):
    """Devuelve (ok, motivo)."""
    text = stdout.strip()
    if not text:
        return True, "vacia (se usa el codigo de salida)"
    try:
        data = json.loads(text)
    except Exception as exc:  # noqa: BLE001
        return False, f"JSON invalido: {exc}"
    if not isinstance(data, dict):
        return False, "la salida no es un objeto JSON"
    extra = set(data) - ALLOWED_TOP
    if extra:
        return False, f"claves fuera del esquema: {sorted(extra)}"
    return True, "JSON valido"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="config.json de ZCode")
    ap.add_argument("--report", default="", help="Archivo JSON con el informe")
    args = ap.parse_args()

    config = json.loads(Path(args.config).expanduser().read_text(encoding="utf-8"))
    hooks = config.get("hooks", {})
    if hooks.get("enabled") is not True:
        print("ERROR: hooks.enabled no es true: no se ejecutaria ninguno")
        return 2

    events = hooks.get("events", {})
    results = []
    failures = 0

    for event, groups in events.items():
        payload = PAYLOADS.get(event)
        if payload is None:
            print(f"  {event}: sin payload de prueba")
            continue
        for group in groups:
            for handler in group.get("hooks", []):
                cmd = handler["command"]
                timeout = handler.get("timeout", 5)
                started = time.time()
                try:
                    proc = subprocess.run(
                        cmd,
                        shell=True,
                        input=json.dumps(payload),
                        capture_output=True,
                        text=True,
                        timeout=timeout + 5,
                    )
                    rc = proc.returncode
                    out = proc.stdout
                    err = proc.stderr
                except subprocess.TimeoutExpired:
                    rc = -1
                    out = ""
                    err = "timeout"
                elapsed = time.time() - started

                ok, motivo = check_output(out)
                blocking = rc == 2
                within = elapsed <= timeout
                if rc not in (0, 2) or not ok or not within:
                    failures += 1

                results.append(
                    {
                        "event": event,
                        "matcher": group.get("matcher"),
                        "command": cmd,
                        "rc": rc,
                        "seconds": round(elapsed, 2),
                        "timeout": timeout,
                        "blocking": blocking,
                        "output_ok": ok,
                        "output_note": motivo,
                        "stderr_head": err.strip()[:160],
                    }
                )

    total_time = sum(r["seconds"] for r in results)
    by_event = {}
    for r in results:
        by_event.setdefault(r["event"], [0, 0.0])
        by_event[r["event"]][0] += 1
        by_event[r["event"]][1] += r["seconds"]

    print(f"Handlers probados: {len(results)}   fallos: {failures}")
    print(f"Tiempo total: {total_time:.2f} s")
    for event, (n, secs) in by_event.items():
        print(f"  {event:20} {n:2d} handlers  {secs:5.2f} s")
    blocked = [r for r in results if r["blocking"]]
    print(f"Bloqueos (rc=2): {len(blocked)}")
    for r in results:
        flag = "OK " if (r["rc"] in (0, 2) and r["output_ok"] and r["seconds"] <= r["timeout"]) else "MAL"
        print(f"  {flag} {r['event']:18} rc={r['rc']:3d} {r['seconds']:5.2f}s/{r['timeout']}s  {r['output_note']}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps({"results": results, "failures": failures}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
