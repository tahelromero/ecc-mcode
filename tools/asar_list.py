#!/usr/bin/env python3
"""
asar_list.py — inspecciona el indice de un .asar de Electron sin extraerlo.

Sirve para verificar en el binario real de ZCode qué rutas y reglas aplica,
en vez de fiarse de la documentacion.

Uso:
  python3 tools/asar_list.py list <asar> [prefijo]
  python3 tools/asar_list.py get  <asar> <ruta-interna> [salida]

El formato .asar es: 16 bytes de cabecera (4 uint32 little-endian) y a
continuacion el indice JSON de ficheros. El ultimo uint32 de la cabecera es
la longitud del JSON.
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path


def load(asar: Path):
    with asar.open("rb") as f:
        a, b, c, d = struct.unpack("<IIII", f.read(16))
        f.seek(16)
        index = json.loads(f.read(d).decode("utf-8"))
    return index, b


def walk(node, prefix=""):
    out = []
    for name, info in node.get("files", {}).items():
        p = f"{prefix}/{name}" if prefix else name
        if "files" in info:
            out.extend(walk(info, p))
        else:
            out.append((p, info))
    return out


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2

    mode = sys.argv[1]
    asar = Path(sys.argv[2])

    if mode == "list":
        index, _ = load(asar)
        prefix = sys.argv[3] if len(sys.argv) > 3 else ""
        for p, info in walk(index):
            if p.startswith(prefix):
                print(f"{info.get('size', 0):10d}  {p}")
        return 0

    if mode == "get":
        index, base = load(asar)
        target = sys.argv[3]
        node = index
        for part in target.split("/"):
            node = node["files"][part]
        with asar.open("rb") as f:
            f.seek(8 + base + int(node["offset"]))
            raw = f.read(node["size"])
        if len(sys.argv) > 4:
            Path(sys.argv[4]).write_bytes(raw)
            print(f"escrito: {sys.argv[4]} ({len(raw)} bytes)")
        else:
            sys.stdout.buffer.write(raw)
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
