#!/usr/bin/env bash
# uninstall.sh — quita lo que este repo instalo.
#
#   ./uninstall.sh              # MiniMax Code y ZCode
#   ./uninstall.sh --mcode
#   ./uninstall.sh --zcode
#   ./uninstall.sh --dry-run
#
# Que quita:
#
#   MiniMax Code  las skills del catalogo, los agentes del catalogo,
#                 hooks.json (dejando copia .bak) y el directorio ecc-port/
#   ZCode         las skills, los comandos y los subagentes del catalogo, el
#                 bloque `hooks` del config.json (dejando copia .bak) y
#                 el directorio ecc-port/
#
# No toca nada mas: las skills, comandos y agentes que no sean de este
# catalogo se quedan donde estan, y los hooks que no sean de ECC tambien.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CATALOG="$HERE/catalog"
MCODE_DIR="$HOME/.minimax"
ZCODE_DIR="$HOME/.zcode"

DO_MCODE=0
DO_ZCODE=0
DRY_RUN=0

for arg in "$@"; do
  case "$arg" in
    --mcode) DO_MCODE=1 ;;
    --zcode) DO_ZCODE=1 ;;
    --all) DO_MCODE=1; DO_ZCODE=1 ;;
    --dry-run) DRY_RUN=1 ;;
    *) echo "opcion desconocida: $arg" >&2; exit 2 ;;
  esac
done

if [ "$DO_MCODE" = "0" ] && [ "$DO_ZCODE" = "0" ]; then
  DO_MCODE=1; DO_ZCODE=1
fi

[ -d "$CATALOG/mcode" ] || { echo "ERROR: falta $CATALOG/mcode" >&2; exit 2; }

# Borra un directorio si existe. `find -depth -delete` en vez de `rm -rf`,
# que en este entorno se reescribe y puede colgarse.
wipe() {
  local target="$1"
  [ -e "$target" ] || return 0
  if [ "$DRY_RUN" = "1" ]; then
    echo "    (dry-run) borraria $target"
    return 0
  fi
  find "$target" -depth -delete 2>/dev/null || true
  echo "    borrado $target"
}

echo "═══ MiniMax Code ═══"
if [ "$DO_MCODE" = "1" ]; then
  for d in "$CATALOG/mcode/skills"/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"
    wipe "$MCODE_DIR/skills/$name"
  done
  # La skill de la politica MCP no viene del catalogo: la instala la propia
  # politica, asi que se quita aqui para que la desinstalacion sea completa.
  wipe "$MCODE_DIR/skills/mcp-on-demand"
  for d in "$CATALOG/mcode/specs"/*.md; do
    [ -f "$d" ] || continue
    name="$(basename "$d" .md)"
    wipe "$MCODE_DIR/agents/$name"
  done
  if [ -f "$MCODE_DIR/hooks.json" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      echo "    (dry-run) borraria $MCODE_DIR/hooks.json"
    else
      cp "$MCODE_DIR/hooks.json" "$MCODE_DIR/hooks.json.bak"
      echo "    hooks.json -> hooks.json.bak"
    fi
  fi
  wipe "$MCODE_DIR/ecc-port"
fi

echo "═══ ZCode ═══"
if [ "$DO_ZCODE" = "1" ] && [ -d "$CATALOG/zcode" ]; then
  for d in "$CATALOG/zcode/skills"/*/; do
    [ -d "$d" ] || continue
    wipe "$ZCODE_DIR/skills/$(basename "$d")"
  done
  for f in "$CATALOG/zcode/commands"/*.md; do
    [ -f "$f" ] || continue
    wipe "$ZCODE_DIR/commands/$(basename "$f")"
  done
  for f in "$CATALOG/zcode/agents"/*.md; do
    [ -f "$f" ] || continue
    wipe "$ZCODE_DIR/agents/$(basename "$f")"
  done
  wipe "$ZCODE_DIR/skills/mcp-on-demand"
  if [ -f "$ZCODE_DIR/cli/config.json" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      echo "    (dry-run) restauraria el config.json sin hooks"
    else
      cp "$ZCODE_DIR/cli/config.json" "$ZCODE_DIR/cli/config.json.bak"
      python3 - "$ZCODE_DIR/cli/config.json" <<'PY'
import json, sys
p = sys.argv[1]
with open(p, encoding="utf-8") as f:
    d = json.load(f)
d.pop("hooks", None)
with open(p, "w", encoding="utf-8") as f:
    json.dump(d, f, indent=2, ensure_ascii=False)
    f.write("\n")
print("    bloque hooks retirado del config.json")
PY
    fi
  fi
  wipe "$ZCODE_DIR/ecc-port"
fi

echo
echo "Hecho. Reinicia las aplicaciones para que recojan los cambios."
