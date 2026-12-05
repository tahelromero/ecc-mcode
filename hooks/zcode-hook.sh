#!/bin/sh
# zcode-hook.sh — ejecuta un hook de ECC dentro de ZCode.
#
# Interfaz:
#   zcode-hook.sh plugin   <mode> <relPath> [args...]  -> plugin-hook-bootstrap.js
#   zcode-hook.sh lifecycle <hookId> <relScript> <profiles> <timeoutMs>
#   zcode-hook.sh direct   <relScript> [args...]
#
# ZCode ya habla el idioma de Claude Code: los nombres de herramienta son
# "Bash", "Read", "Write", "Edit", "Agent" y las herramientas MCP se llaman
# "mcp__servidor__herramienta". Por eso, a diferencia de MCode, aqui no hace
# falta traducir el payload: se normaliza igual, pero el normalizador es
# idempotente y no altera un payload ya compatible.
#
# Lo que si hace falta:
#
#   1. Enseñarle a ECC donde esta: el bootstrap busca su raiz en
#      CLAUDE_PLUGIN_ROOT o en ~/.claude/plugins. En ZCode no existe ninguna de
#      las dos, asi que se exporta ECC_PLUGIN_ROOT con el checkout de ECC.
#   2. Aislar el estado: ECC_AGENT_DATA_HOME apunta a un directorio propio, de
#      modo que los hooks no leen ni escriben en ~/.claude, que en esta maquina
#      pertenece a Claude Code. Sin aislamiento, ECC lee la configuracion real
#      de Claude Code y sus guardas llegan a bloquear herramientas ajenas.
#   3. Respetar la regla de Stop: si el hook de Stop intenta bloquear en un
#      turno en el que ya se esta continuando (stop_hook_active), no debe
#      volver a bloquear, o ZCode repite la continuacion hasta tres veces.

set -u

PORT_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA_HOME="${ECC_AGENT_DATA_HOME:-$HOME/.ecc-agent-data}"

# El checkout de ECC se resuelve en este orden: variable de entorno, fichero
# `ecc-root` al lado del shim (lo escribe el instalador) y fichero `ecc-root`
# del estado compartido. Asi la ruta no queda incrustada en el codigo.
if [ -n "${ECC_ROOT:-}" ]; then
  :
elif [ -f "$PORT_DIR/ecc-root" ]; then
  ECC_ROOT="$(cat "$PORT_DIR/ecc-root")"
elif [ -f "$DATA_HOME/ecc-root" ]; then
  ECC_ROOT="$(cat "$DATA_HOME/ecc-root")"
else
  echo "zcode-hook.sh: no se donde esta el checkout de ECC (define ECC_ROOT o escribe $PORT_DIR/ecc-root)" >&2
  exit 0
fi
ECC_ROOT="${ECC_ROOT%/}"

if [ ! -d "$ECC_ROOT/scripts/hooks" ]; then
  echo "zcode-hook.sh: el checkout de ECC en $ECC_ROOT no existe o no tiene scripts/hooks" >&2
  exit 0
fi

[ $# -ge 1 ] || { echo "zcode-hook.sh: falta el modo" >&2; exit 0; }

MODE="$1"
shift

mkdir -p "$DATA_HOME" 2>/dev/null || true

# El payload se guarda en disco porque hay que poder inspeccionarlo para
# aplicar la regla de stop_hook_active.
TMP="$(mktemp "${TMPDIR:-/tmp}/zcode-hook.XXXXXX")"
trap 'rm -f "$TMP"' EXIT INT TERM

node "$PORT_DIR/normalize-hook-input.js" > "$TMP" 2>/dev/null

case "$MODE" in
  plugin)
    # plugin-hook-bootstrap.js espera: mode relPath [args...]
    ECC_PLUGIN_ROOT="$ECC_ROOT" \
    ECC_AGENT_DATA_HOME="$DATA_HOME" \
      node "$ECC_ROOT/scripts/hooks/plugin-hook-bootstrap.js" "$@" < "$TMP"
    rc=$?
    ;;
  lifecycle)
    # lifecycle-hook-bootstrap.js espera: hookId relScriptPath profiles timeoutMs
    ECC_PLUGIN_ROOT="$ECC_ROOT" \
    ECC_AGENT_DATA_HOME="$DATA_HOME" \
      node "$ECC_ROOT/scripts/hooks/lifecycle-hook-bootstrap.js" "$@" < "$TMP"
    rc=$?
    ;;
  direct)
    SCRIPT="$1"
    shift
    ECC_PLUGIN_ROOT="$ECC_ROOT" \
    ECC_AGENT_DATA_HOME="$DATA_HOME" \
      node "$ECC_ROOT/scripts/hooks/$SCRIPT" "$@" < "$TMP"
    rc=$?
    ;;
  *)
    echo "zcode-hook.sh: modo desconocido: $MODE" >&2
    rc=0
    ;;
esac

# Regla de Stop: si el hook intenta bloquear en un turno que ya se esta
# continuando, no debe volver a bloquear.
if [ "$rc" = 2 ] && grep -q '"stop_hook_active"[[:space:]]*:[[:space:]]*true' "$TMP" 2>/dev/null; then
  rc=0
fi

exit $rc
