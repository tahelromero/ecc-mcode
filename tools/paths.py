#!/usr/bin/env python3
"""
paths.py — resuelve las rutas locales declaradas en `profiles/paths.yaml`.

El objetivo es que ninguna herramienta tenga una ruta de esta maquina escrita
a mano. Antes, `build.sh`, `measure_hooks.py` y los shims de hooks tenian cada
uno su propia copia de la ruta del checkout de ECC, y mover el checkout
degradaba en silencio a los 72 agentes y a los hooks.

Uso:
  python3 tools/paths.py ecc_root          -> imprime la ruta y sale con 0
  python3 tools/paths.py ecc_root --check  -> ademas verifica que exista
  python3 tools/paths.py --json             -> imprime todo el mapa en JSON
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATHS = REPO_ROOT / "profiles" / "paths.yaml"
LOCAL_PATHS = REPO_ROOT / "profiles" / "paths.local.yaml"


def _read_yaml(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        import yaml
    except ImportError:
        # Fallback minimo: el fichero es "clave: valor" plano.
        data = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip().strip("'\"")
        return data
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def load(path: Path | None = None) -> dict:
    """Lee el mapa de rutas.

    Se mergean dos ficheros, en este orden:

      1. `profiles/paths.yaml`      — la configuracion que se versiona.
      2. `profiles/paths.local.yaml` — la config local de la maquina (no se
         versiona). Es donde va la ruta del checkout de ECC.

    Si se pasa `--paths`, ese fichero se usa en lugar de los dos.
    """
    if path:
        return _read_yaml(Path(path))
    data = _read_yaml(DEFAULT_PATHS)
    data.update(_read_yaml(LOCAL_PATHS))
    return data


def ecc_root(path: Path | None = None) -> str:
    return str(load(path).get("ecc_root", "")).strip()


def main():
    ap = argparse.ArgumentParser(description="Resuelve rutas de profiles/paths.yaml.")
    ap.add_argument("key", nargs="?", default="", help="Clave a imprimir (p.ej. ecc_root)")
    ap.add_argument("--paths", default="", help="Ruta alternativa a paths.yaml")
    ap.add_argument("--json", action="store_true", help="Imprime el mapa completo en JSON")
    ap.add_argument("--check", action="store_true", help="Verifica que la ruta exista")
    args = ap.parse_args()

    data = load(Path(args.paths) if args.paths else None)

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    key = args.key
    if not key:
        print("ERROR: falta la clave (usa --json para ver todas)", file=sys.stderr)
        return 2

    value = str(data.get(key, "")).strip()
    if not value:
        print(f"ERROR: '{key}' no esta definido en profiles/paths.yaml", file=sys.stderr)
        return 2

    if args.check and not Path(value).exists():
        print(f"ERROR: '{key}' apunta a {value}, que no existe", file=sys.stderr)
        return 1

    print(value)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
