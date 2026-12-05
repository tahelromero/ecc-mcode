#!/usr/bin/env bash
# install.sh — instala en MiniMax Code las skills convertidas desde ECC.
#
# Uso:
#   ./tools/install.sh <destino_skills> [install|dry-run]
#
#   destino_skills  directorio donde viven las skills (p.ej. el directorio de
#                   datos de la aplicacion + /skills)
#   modo            install (default) | dry-run
#
# Caracteristicas:
#   - No muta dist/: los tokens de ruta se resuelven en una copia temporal.
#   - No borra nada del destino: sobreescribe fichero a fichero, de modo que
#     el script es idempotente y se puede relanzar para restaurar una skill a
#     su version original antes de recomprimirla.
#   - No contiene rutas del estado de la aplicacion: el destino se recibe como
#     argumento y las rutas internas se derivan de el.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# BASE contiene los arboles `mcode/` y `zcode/`. Por defecto es el area de
# trabajo del build; la instalacion publica usa `catalog/`.
BASE="${ECC_PORT_DIST:-$HERE/dist}"
DIST="$BASE/mcode/skills"
MODE="${2:-install}"

if [ $# -lt 1 ]; then
  echo "Uso: $0 <destino_skills> [install|dry-run]" >&2
  exit 2
fi

DEST="$1"
DATA_DIR="$(dirname "$DEST")"

if [ ! -d "$DIST" ]; then
  echo "ERROR: no existe $DIST — ejecuta primero tools/convert_skills.py" >&2
  exit 1
fi

if [ "$MODE" = "dry-run" ]; then
  echo "DRY-RUN: destino $DEST"
  echo "  skills a instalar: $(find "$DIST" -maxdepth 1 -mindepth 1 -type d | wc -l | tr -d ' ')"
  echo "  archivos totales : $(find "$DIST" -type f | wc -l | tr -d ' ')"
  echo "  tamano total      : $(du -sh "$DIST" | cut -f1)"
  exit 0
fi

# 1. Copia temporal: se resuelven aqui los tokens, dist/ queda intacto.
STAGE="$(mktemp -d)"
cleanup() { find "$STAGE" -depth -delete 2>/dev/null || true; }
trap cleanup EXIT

echo "==> Preparando copia temporal"
cp -R "$DIST/." "$STAGE/"

echo "==> Resolviendo tokens de ruta"
find "$STAGE" -type f \( -name '*.md' -o -name '*.json' -o -name '*.yaml' -o -name '*.yml' -o -name '*.sh' \) -exec \
  sed -i '' \
    -e "s|__MCODE_DATA_DIR__|$DATA_DIR|g" \
    -e "s|__MCODE_SKILLS_ROOT__|$DEST|g" \
    -e "s|__ECC_ROOT__|$DATA_DIR/ecc-port/runtime|g" \
    -e 's|__MCODE_PROJECT_DIR__|${MINIMAX_PROJECT_DIR}|g' {} +

# 2. Instalacion sobre el destino, skill por skill, sin borrar nada.
echo "==> Instalando en $DEST"
mkdir -p "$DEST"
count=0
for src in "$STAGE"/*/; do
  name="$(basename "$src")"
  mkdir -p "$DEST/$name"
  cp -R "$src/." "$DEST/$name/"
  count=$((count + 1))
done

echo "==> $count skills instaladas"
echo "    archivos: $(find "$DEST" -maxdepth 1 -mindepth 1 -type d | wc -l | tr -d ' ') directorios"
echo "    tamano  : $(du -sh "$DEST" | cut -f1)"
echo
echo "Siguiente paso (opcional, recomendado):"
echo "  python3 tools/compress_descriptions.py --skills \"$DEST\" --max-chars 180"
echo "Reduce el catalogo que la app inyecta en cada turno sin perder la senal"
echo "de activacion de cada skill."
