#!/usr/bin/env python3
"""
test_hooks.py — valida el shim de hooks de ECC dentro de MCode.

Ejecuta cada handler generado en dist/mcode/hooks.json con un payload
representativo y comprueba:
  * que el shim termina con un codigo de salida valido para MCode
    (0 = ok, 1 = fallo silencioso, 2 = bloquea)
  * que el hook Stop no bloquea cuando stop_hook_active es true
  * que el tiempo total por evento cabe en el presupuesto de MCode
    (15 s por evento, 3 s para SessionEnd)

Uso:
  python3 tools/test_hooks.py --out dist/mcode
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

BUDGET = {"SessionEnd": 3.0}
DEFAULT_BUDGET = 15.0


def payload(event: str, tool: str | None = None, stop_active: bool = False) -> str:
    data = {
        "hook_event_name": event,
        "session_id": "00000000-0000-4000-8000-000000000000",
        "cwd": "/tmp",
    }
    if tool:
        data["tool_name"] = tool
        data["tool_input"] = {"command": "echo hello", "file_path": "/tmp/ecc-hook-test.md"}
    if event == "UserPromptSubmit":
        data["prompt"] = "resumen de prueba"
    if event == "Stop":
        data["stop_hook_active"] = stop_active
    return json.dumps(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dist/mcode")
    args = ap.parse_args()

    hooks_file = Path(args.out) / "hooks.json"
    config = json.loads(hooks_file.read_text(encoding="utf-8"))

    failures = []
    totals = {}

    for event, groups in config["hooks"].items():
        total = 0.0
        for group in groups:
            for handler in group["hooks"]:
                cmd = handler["command"]
                tool = group.get("matcher", "").split("|")[0] if group.get("matcher") else None
                stop_active = event == "Stop"
                data = payload(event, tool, stop_active)

                t0 = time.monotonic()
                try:
                    proc = subprocess.run(
                        cmd,
                        input=data,
                        capture_output=True,
                        text=True,
                        timeout=15,
                        # MCode ejecuta los hooks a traves de /bin/sh: se replica
                        # ese modelo para que la prueba sea representativa.
                        shell=True,
                    )
                    rc = proc.returncode
                    err = proc.stderr.strip()[:160]
                    out = proc.stdout.strip()[:160]
                except subprocess.TimeoutExpired:
                    rc, err, out = -1, "TIMEOUT", ""
                elapsed = time.monotonic() - t0
                total += elapsed

                label = handler["name"]
                status = "OK " if rc in (0, 1, 2) else "!! "
                if rc not in (0, 1, 2):
                    failures.append((event, label, rc, err))
                # Un hook Stop con stop_hook_active=true nunca debe bloquear.
                if event == "Stop" and stop_active and rc == 2:
                    failures.append((event, label, rc, "bloquea pese a stop_hook_active"))
                if rc == 2:
                    failures.append((event, label, rc, f"BLOQUEO: {out or err}"))
                print(f"{status}{elapsed:6.2f}s rc={rc:<3} {event:18} {label[:44]}")
        totals[event] = total

    print("\n--- presupuesto por evento ---")
    for event, total in sorted(totals.items()):
        budget = BUDGET.get(event, DEFAULT_BUDGET)
        ok = total < budget
        if not ok:
            failures.append((event, "budget", -1, f"{total:.2f}s > {budget}s"))
        print(f"{event:18} {total:6.2f}s / {budget}s  {'OK' if ok else 'EXCEDE'}")

    print()
    if failures:
        print(f"FALLOS: {len(failures)}")
        for f in failures:
            print(f"  - {f[0]} | {f[1]} | rc={f[2]} | {f[3]}")
        return 1
    print("Todos los hooks se comportan dentro de las reglas de MCode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
