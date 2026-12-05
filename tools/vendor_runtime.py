#!/usr/bin/env python3
"""
vendor_runtime.py — copia el runtime de hooks de ECC dentro del port.

Por que existe: los hooks de ECC ejecutan `scripts/hooks/*.js` y
`scripts/lib/*.js` del checkout de ECC. Sin esta copia, quien instala el port
necesita el checkout completo de ECC (108 MB) solo para que los hooks
funcionen, y el `hooks.json` instalado acaba apuntando a una ruta de la
maquina de quien lo instalo.

Con el runtime dentro del port:

  * la instalacion es autocontenida (basta clonar este repo);
  * el `hooks.json` instalado no contiene ninguna ruta de esta maquina;
  * mover o borrar el checkout de ECC no rompe nada.

Lo que se copia es solo lo que los hooks necesitan. Se ha verificado que los
27 handlers de MCode y los 25 de ZCode se comportan igual (mismos codigos de
salida, mismos bloqueos, misma Fact-Forcing Gate) con el runtime reducido que
con el checkout completo de ECC.

Uso:
  python3 tools/vendor_runtime.py --ecc <ruta ECC> --out vendor/ecc-runtime
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

# Carpeta de ECC que se copia: `scripts/`. Es lo que necesitan los hooks
# (`scripts/hooks/*.js` hace `require('../lib/...')`) y las propias skills de
# ECC, que invocan scripts suyos (`scripts/astra-review.js`, ...).
VENDORED_DIR = "scripts"

README = """# Runtime de ECC (vendorizado)

Este directorio contiene una copia de una parte del runtime de
[ECC](https://github.com/affaan-m/ECC):

    scripts/   -> scripts/

Es lo que necesitan los hooks (`scripts/hooks/*.js` hace
`require('../lib/...')`) y las propias skills de ECC, que invocan scripts
suyos (`scripts/astra-review.js`, `scripts/ui-canvas.js`, ...).

Se han medido los 27 handlers de MiniMax Code y los 25 de ZCode con este
runtime: los mismos codigos de salida, los mismos bloqueos y la misma
Fact-Forcing Gate que con el checkout completo de ECC.

Se vendoriza para que la instalacion sea autocontenida y para que el
`hooks.json` instalado no dependa de donde este el checkout de ECC.

## Licencia

MIT, la misma que ECC. Ver `NOTICE.md` en la raiz del repositorio.

## Como se actualiza

    python3 tools/vendor_runtime.py --ecc <ruta ECC> --out vendor/ecc-runtime

El build lo hace automaticamente: `./tools/build.sh` refresca este directorio
cada vez que regenera el catalogo.
"""


def main():
    ap = argparse.ArgumentParser(description="Vendoriza el runtime de hooks de ECC.")
    ap.add_argument("--ecc", required=True, help="Checkout de ECC")
    ap.add_argument("--out", default="", help="Directorio destino (default: vendor/ecc-runtime)")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent.parent
    ecc = Path(args.ecc).resolve()
    out = Path(args.out) if args.out else here / "vendor" / "ecc-runtime"

    src_scripts = ecc / "scripts"
    if not src_scripts.is_dir():
        print(f"ERROR: no existe {src_scripts}", file=sys.stderr)
        return 2

    out_scripts = out / "scripts"

    total = 0
    # `src_scripts` ya es `<ECC>/scripts`; lo que se copia es esa carpeta
    # completa a `vendor/ecc-runtime/scripts`.
    src = src_scripts
    dst = out / "scripts"
    if not src.is_dir():
        print(f"AVISO: {src} no existe; se omite")
    else:
        if dst.exists():
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".DS_Store", "node_modules"))
        n = sum(1 for p in dst.rglob("*") if p.is_file())
        total += n
        print(f"  scripts/: {n} ficheros")

    (out / "README.md").write_text(README, encoding="utf-8")

    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"Runtime vendorizado en {out} ({total} ficheros, {size / 1_048_576:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
