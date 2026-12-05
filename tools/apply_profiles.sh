#!/usr/bin/env bash
# apply_profiles.sh — decide que conjunto de skills queda VISIBLE en cada turno.
#
#   ./tools/apply_profiles.sh [perfil]
#
#   perfil   all     (por defecto) las 427 skills quedan en la raiz de usuario:
#                     el operador las tiene disponibles sin activar nada.
#            core    solo las 208 del perfil core quedan visibles; el resto
#                    se aparta a la biblioteca (coste de contexto minimo).
#            stack X solo las skills del stack X quedan visibles; el resto se
#                    aparta a la biblioteca.
#
# Stacks: php python js java mobile data infra
#
# Donde:
#   DEST  raiz de skills de usuario (lo que la app escanea en cada turno)
#   LIB   biblioteca (fuera de las raices que la app escanea)
#
# El script es idempotente: se puede relanzar tantas veces como haga falta y
# nunca borra nada. Solo mueve directorios de skills.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIB="$HOME/.minimax/skills-library"
PROFILES="$HERE/profiles"

# El primer argumento es el perfil; el segundo es el destino (opcional).
PROFILE="all"
DEST="$HOME/.minimax/skills"
STACK=""

if [ $# -gt 0 ]; then
  case "$1" in
    all|core)
      PROFILE="$1"; shift
      ;;
    stack)
      PROFILE="stack"; shift
      STACK="${1:-}"
      [ -n "$STACK" ] || { echo "ERROR: stack requiere un valor (php python js java mobile data infra)" >&2; exit 2; }
      shift
      ;;
  esac
fi

[ $# -gt 0 ] && DEST="$1"

[ -d "$DEST" ] || { echo "ERROR: no existe $DEST" >&2; exit 1; }
mkdir -p "$LIB"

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

# ¿Debe esta skill quedar visible?
is_visible() {
  local name="$1"
  case "$PROFILE" in
    all)   return 0 ;;
    core)
      grep -qx -- "$name" <(grep '^  - ' "$PROFILES/core.yaml" | sed 's/^  - //')
      return $?
      ;;
    stack)
      local p
      for p in $(stack_patterns "$STACK"); do
        case "$name" in "$p"*) return 0 ;; esac
      done
      return 1
      ;;
  esac
  return 1
}

to_dest=0; to_lib=0

# 1. Traer de la biblioteca todo lo que debe ser visible.
for d in "$LIB"/*/; do
  [ -d "$d" ] || continue
  name="$(basename "$d")"
  if is_visible "$name"; then
    if [ -e "$DEST/$name" ]; then
      continue
    fi
    mv "$d" "$DEST/$name"
    to_dest=$((to_dest + 1))
  fi
done

# 2. Apartar a la biblioteca lo que no debe ser visible.
for d in "$DEST"/*/; do
  [ -d "$d" ] || continue
  name="$(basename "$d")"
  if is_visible "$name"; then
    continue
  fi
  if [ -e "$LIB/$name" ]; then
    continue
  fi
  mv "$d" "$LIB/$name"
  to_lib=$((to_lib + 1))
done

visible=$(ls -1 "$DEST" | wc -l | tr -d ' ')
hidden=$(ls -1 "$LIB" | wc -l | tr -d ' ')

echo "perfil aplicado: $PROFILE${STACK:+ ($STACK)}"
echo "  visibles en $DEST : $visible"
echo "  en biblioteca      : $hidden"
echo
case "$PROFILE" in
  all)
    echo "Las $visible skills estan disponibles automaticamente en cada sesion."
    ;;
  *)
    echo "Para devolver el catalogo completo:"
    echo "  $HERE/tools/apply_profiles.sh all"
    ;;
esac
