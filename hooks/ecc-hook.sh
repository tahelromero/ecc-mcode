#!/bin/sh
# ecc-hook.sh — ejecuta un hook de ECC dentro de MiniMax Code.
#
# Interfaz:
#   ecc-hook.sh plugin   <mode> <relPath> [args...]   -> plugin-hook-bootstrap.js
#   ecc-hook.sh lifecycle <hookId> <relScript> <profiles> <timeoutMs>
#   ecc-hook.sh direct   <relScript> [args...]
#
# Hace tres cosas que el hook de ECC necesita y MCode no da:
#
#   1. Normaliza el payload: los scripts de ECC comparan el nombre de la
#      herramienta contra los nombres de Claude Code ("Bash", "Skill",
#      "mcp__x__y"). MCode usa nombres nativos en minuscula ("bash", "skill",
#      "mcp_invoke"). Sin normalizar, los hooks se ejecutarian pero no
#      detectarian nada.
#   2. Aisla el estado: ECC_AGENT_DATA_HOME apunta a un directorio propio, de
#      modo que los hooks no escriben en ~/.claude, que en esta maquina
#      pertenece a Claude Code. Sin aislamiento, ECC lee la configuracion real
#      de Claude Code y sus guardas pueden bloquear herramientas ajenas.
#   3. Respeta la regla de Stop de MCode: un hook Stop que bloquea debe salir
#      con 0 cuando stop_hook_active es true, o el agente continua hasta ocho
#      veces mas en el mismo turno.

set -u

PORT_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA_HOME="${ECC_AGENT_DATA_HOME:-$HOME/.ecc-agent-data}"

# El checkout de ECC se resuelve en este orden:
#
#   1. La variable ECC_ROOT del entorno.
#   2. El fichero `ecc-root` que hay al lado de este shim. Lo escribe el
#      instalador, de modo que la ruta no queda incrustada en el codigo y se
#      puede corregir sin reinstalar.
#   3. El fichero `ecc-root` del estado compartido de ECC.
#
# Si no hay ninguna, el hook avisa por stderr y sale sin bloquear: es mejor
# que el hook se quede mudo a que se caiga el turno entero.
if [ -n "${ECC_ROOT:-}" ]; then
  :
elif [ -f "$PORT_DIR/ecc-root" ]; then
  ECC_ROOT="$(cat "$PORT_DIR/ecc-root")"
elif [ -f "$DATA_HOME/ecc-root" ]; then
  ECC_ROOT="$(cat "$DATA_HOME/ecc-root")"
else
  echo "ecc-hook.sh: no se donde esta el checkout de ECC (define ECC_ROOT o escribe $PORT_DIR/ecc-root)" >&2
  exit 0
fi
ECC_ROOT="${ECC_ROOT%/}"

if [ ! -d "$ECC_ROOT/scripts/hooks" ]; then
  echo "ecc-hook.sh: el checkout de ECC en $ECC_ROOT no existe o no tiene scripts/hooks" >&2
  exit 0
fi

[ $# -ge 1 ] || { echo "ecc-hook.sh: falta el modo" >&2; exit 0; }

MODE="$1"
shift

mkdir -p "$DATA_HOME" 2>/dev/null || true

# El payload normalizado se guarda en disco porque hay que poder inspeccionarlo
# para aplicar la regla de stop_hook_active.
TMP="$(mktemp "${TMPDIR:-/tmp}/ecc-hook.XXXXXX")"
trap 'rm -f "$TMP"' EXIT INT TERM

node "$PORT_DIR/normalize-hook-input.js" > "$TMP" 2>/dev/null

run_bootstrap() {
  ECC_PLUGIN_ROOT="$ECC_ROOT" \
  ECC_AGENT_DATA_HOME="$DATA_HOME" \
    node "$ECC_ROOT/scripts/hooks/$1" "$@" 2>&1
  return $?
}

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
    echo "ecc-hook.sh: modo desconocido: $MODE" >&2
    rc=0
    ;;
esac

# Regla de Stop de MCode: si el hook de Stop intenta bloquear en un turno en el
# que ya se esta continuando, no debe volver a bloquear.
if [ "$rc" = 2 ] && grep -q '"stop_hook_active"[[:space:]]*:[[:space:]]*true' "$TMP" 2>/dev/null; then
  rc=0
fi

exit $rc
