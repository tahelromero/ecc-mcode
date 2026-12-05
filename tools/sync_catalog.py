#!/usr/bin/env python3
"""
sync_catalog.py — copia el arbol generado en `dist/` al catalogo publicable
`catalog/`.

Por que existen las dos carpetas:

  * `dist/`    es el area de trabajo del build. Se regenera, se mide y se
               borra sin despeinar. No se versiona.
  * `catalog/` es lo que se distribuye: el catalogo ya convertido, listo para
               instalar con un solo comando, sin tener el checkout de ECC.

La copia es total: `catalog/` se vacia antes, de modo que si upstream retira
una skill, desaparece tambien del catalogo publicado y no queda fantasma.

Uso:
  python3 tools/sync_catalog.py --dist dist --catalog catalog
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


def sync(src: Path, dst: Path) -> tuple[int, int]:
    if not src.is_dir():
        raise FileNotFoundError(src)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".DS_Store"))
    files = sum(1 for p in dst.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file())
    return files, size


def main():
    ap = argparse.ArgumentParser(description="Sincroniza dist/ -> catalog/.")
    ap.add_argument("--dist", default="dist", help="Directorio de trabajo")
    ap.add_argument("--catalog", default="catalog", help="Directorio publicable")
    args = ap.parse_args()

    dist = Path(args.dist).resolve()
    catalog = Path(args.catalog).resolve()

    total_files = 0
    total_size = 0
    for name in ("mcode", "zcode"):
        src = dist / name
        if not src.is_dir():
            print(f"ERROR: no existe {src}", file=sys.stderr)
            return 2
        files, size = sync(src, catalog / name)
        total_files += files
        total_size += size
        print(f"  catalog/{name}: {files} ficheros, {size / 1_048_576:.1f} MB")

    print(f"  total: {total_files} ficheros, {total_size / 1_048_576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
