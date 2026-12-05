#!/usr/bin/env python3
"""
install_mcode_hooks.py — instala los hooks de ECC en MiniMax Code.

Por que existe: `build.sh --install` instalaba las skills pero NO los hooks.
El `hooks.json` de la app se quedaba en la build anterior, y como el build
daba verde, nadie se enteraba. Este script cierra ese hueco.

Que instala:

    <data_dir>/hooks.json          bloque de hooks de MCode (modo 600)
    <data_dir>/ecc-port/ecc-hook.sh        shim de ejecucion
    <data_dir>/ecc-port/normalize-hook-input.js
    <data_dir>/ecc-port/ecc-root   ruta del checkout de ECC que usa el shim

El shim se instala DENTRO del arbol de la app en vez de apuntar al repositorio
del port: asi el `hooks.json` no contiene ninguna ruta de esta maquina y el
port se puede mover o clonar donde sea sin volver a instalar.

El checkout de ECC si es una dependencia de runtime (los hooks ejecutan
`scripts/hooks/*.js` de ECC). Para no incrustar esa ruta en el shim, se
resuelve en un fichero `ecc-root` junto al shim: se cambia moviendolo o
editandolo, y el doctor avisa si apunta a un sitio que ya no existe.

Uso:
  python3 tools/install_mcode_hooks.py --data-dir "$HOME/.minimax" \
      --dist dist/mcode --shim hooks/ecc-hook.sh \
      --normalizer hooks/normalize-hook-input.js
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

SHIM_TOKEN = "__MCODE_HOOK_SHIM__"
ECC_ROOT_TOKEN = "__ECC_ROOT__"


def main():
    ap = argparse.ArgumentParser(description="Instala los hooks de ECC en MiniMax Code.")
    ap.add_argument("--data-dir", required=True, help="Directorio de datos de MCode (p.ej. ~/.minimax)")
    ap.add_argument("--dist", default="", help="Directorio dist/mcode (default: ../dist/mcode)")
    ap.add_argument("--shim", default="", help="Ruta del shim fuente (default: hooks/ecc-hook.sh)")
    ap.add_argument("--normalizer", default="", help="Ruta del normalizador fuente")
    ap.add_argument("--ecc-root", default="", help="Checkout de ECC que usaran los hooks")
    ap.add_argument(
        "--runtime-src",
        default="",
        help="Runtime de hooks vendorizado (default: vendor/ecc-runtime). Si existe, se copia dentro de la app y los hooks no dependen del checkout de ECC.",
    )
    ap.add_argument("--report", default="", help="Fichero JSON de informe")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent.parent
    dist = Path(args.dist) if args.dist else here / "dist" / "mcode"
    data_dir = Path(args.data_dir).expanduser()
    shim_src = Path(args.shim).expanduser() if args.shim else here / "hooks" / "ecc-hook.sh"
    norm_src = (
        Path(args.normalizer).expanduser()
        if args.normalizer
        else here / "hooks" / "normalize-hook-input.js"
    )
    runtime_src = (
        Path(args.runtime_src).expanduser()
        if args.runtime_src
        else here / "vendor" / "ecc-runtime"
    )

    manifest = dist / "hooks.json"
    if not manifest.is_file():
        print(f"ERROR: no existe {manifest} — ejecuta primero tools/convert_hooks.py", file=sys.stderr)
        return 2
    if not shim_src.is_file():
        print(f"ERROR: no existe el shim {shim_src}", file=sys.stderr)
        return 2

    # 1. Shim + normalizador dentro del arbol de la app.
    runtime_dir = data_dir / "ecc-port"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    shim_dst = runtime_dir / "ecc-hook.sh"
    shutil.copyfile(shim_src, shim_dst)
    shim_dst.chmod(0o755)
    if norm_src.is_file():
        shutil.copyfile(norm_src, runtime_dir / "normalize-hook-input.js")

    # 2. El runtime de hooks.
    #
    #    Preferencia: el runtime vendorizado en este repo, que se copia dentro
    #    del arbol de la app. Asi los hooks no dependen del checkout de ECC y
    #    el hooks.json no lleva ninguna ruta de esta maquina.
    #
    #    Alternativa: el checkout de ECC, cuya ruta queda en un fichero al lado
    #    del shim (no incrustada en el codigo).
    ecc_root = ""
    runtime_dst = runtime_dir / "runtime"
    if (runtime_src / "scripts" / "hooks").is_dir():
        if runtime_dst.exists():
            shutil.rmtree(runtime_dst)
        runtime_dst.mkdir(parents=True, exist_ok=True)
        shutil.copytree(runtime_src / "scripts", runtime_dst / "scripts")
        ecc_root = str(runtime_dst)
    else:
        ecc_root = args.ecc_root
        if not ecc_root:
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                from paths import ecc_root as read_ecc_root  # noqa: PLC0415

                ecc_root = read_ecc_root()
            except Exception:  # noqa: BLE001
                ecc_root = ""

    # La ruta del runtime queda SIEMPRE en un fichero al lado del shim: no se
    # incrusta en el codigo y se corrige sin reinstalar.
    if ecc_root:
        (runtime_dir / "ecc-root").write_text(
            str(ecc_root).rstrip("/") + "\n", encoding="utf-8"
        )

    # 3. hooks.json con las rutas ya resueltas.
    raw = manifest.read_text(encoding="utf-8")
    raw = raw.replace(SHIM_TOKEN, str(shim_dst))
    if ecc_root:
        raw = raw.replace(ECC_ROOT_TOKEN, str(ecc_root))
    hooks = json.loads(raw)

    target = data_dir / "hooks.json"
    backup = None
    if target.is_file():
        backup = target.with_suffix(".json.bak")
        shutil.copyfile(target, backup)
    target.write_text(json.dumps(hooks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    target.chmod(0o600)

    total = sum(len(g["hooks"]) for groups in hooks.get("hooks", {}).values() for g in groups)
    events = len(hooks.get("hooks", {}))

    print(f"Hooks instalados: {total} en {events} eventos -> {target}")
    print(f"  shim    : {shim_dst}")
    print(f"  ecc-root: {(runtime_dir / 'ecc-root').read_text(encoding='utf-8').strip() if ecc_root else '(sin definir)'}")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps(
                {
                    "hooks_file": str(target),
                    "handlers": total,
                    "events": events,
                    "shim": str(shim_dst),
                    "ecc_root": ecc_root,
                    "backup": str(backup) if backup else None,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
