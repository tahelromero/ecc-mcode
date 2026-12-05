#!/usr/bin/env bash
# activate_stack.sh — deja visible solo el stack de un proyecto.
#
#   ./tools/activate_stack.sh --stack <stack>     reduce el catalogo GLOBAL
#   ./tools/activate_stack.sh <proyecto> --stack <stack>   ambito de proyecto
#
# Stacks: php python js java mobile data infra
#
# Nota sobre el ambito de proyecto: MCode combina las skills de ambito de
# proyecto con las de ambito de usuario y no sabe ocultar unas frente a otras.
# Enlazar skills a un repo NO reduce el catalogo global, solo lo duplica. Por
# eso el modo de proyecto enlaza desde la copia maestra (dist/mcode/skills) y
# sirve para anadir skills concretas a un repositorio, no para recortarlas.
# Para recortar de verdad, usa el modo global, que es el que mueve skills de la
# raiz de usuario a la biblioteca.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MASTER="$HERE/dist/mcode/skills"

stack_patterns() {
  case "$1" in
    php)     echo "laravel- php- mysql- postgres- redis- doctrine-" ;;
    python)  echo "python- django- fastapi- pytorch-" ;;
    js)      echo "react- vue- typescript- nextjs- nuxt vite- nestjs- angular- javascript-" ;;
    java)    echo "java- kotlin- springboot- quarkus- gradle- jpa- mybatis-" ;;
    mobile)  echo "android- compose- swift flutter- dart- ios-" ;;
    data)    echo "clickhouse- postgres- mysql- redis- prisma- database-" ;;
    infra)   echo "docker- kubernetes- terraform- deployment- pm2" ;;
    *)       echo "stack desconocido: $1" >&2; exit 2 ;;
  esac
}

# ---- modo global ------------------------------------------------------
if [ $# -ge 1 ] && [ "$1" = "--stack" ]; then
  shift
  STACK="${1:-}"
  [ -n "$STACK" ] || { echo "ERROR: falta el stack (php python js java mobile data infra)" >&2; exit 2; }
  exec "$HERE/tools/apply_profiles.sh" stack "$STACK"
fi

# ---- modo proyecto ----------------------------------------------------
PROJECT="${1:-}"
[ -n "$PROJECT" ] || {
  echo "Uso: $0 --stack <stack>            # reduce el catalogo global" >&2
  echo "     $0 <proyecto> --stack <stack> # ambito de proyecto (no reduce el global)" >&2
  exit 2
}
shift || true

STACK=""
for arg in "$@"; do
  case "$arg" in
    --stack) STACK="next" ;;
    *) if [ "$STACK" = "next" ]; then STACK="$arg"; else echo "argumento desconocido: $arg" >&2; exit 2; fi ;;
  esac
done
[ -n "$STACK" ] || { echo "ERROR: falta --stack <stack>" >&2; exit 2; }

[ -d "$MASTER" ] || { echo "ERROR: no existe la copia maestra $MASTER" >&2; exit 1; }

PATTERNS="$(stack_patterns "$STACK")"
TARGET="$PROJECT/.minimax/skills"
mkdir -p "$TARGET"

linked=0
for dir in "$MASTER"/*/; do
  [ -d "$dir" ] || continue
  name="$(basename "$dir")"
  match=0
  for p in $PATTERNS; do
    case "$name" in "$p"*) match=1; break ;; esac
  done
  [ $match -eq 1 ] || continue
  ln -sfn "$dir" "$TARGET/$name"
  linked=$((linked + 1))
done

echo "$linked skills enlazadas en $TARGET (stack: $STACK)"
echo
echo "Recordatorio: las skills de ambito de usuario siguen visibles en este"
echo "proyecto. Para reducir el catalogo global usa:"
echo "  $HERE/tools/activate_stack.sh --stack $STACK"
