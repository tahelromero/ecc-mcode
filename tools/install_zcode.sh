#!/usr/bin/env bash
# install_zcode.sh — instala en ZCode las skills, comandos, subagentes y hooks
# convertidos desde ECC.
#
# Uso:
#   ./tools/install_zcode.sh [destino_zcode] [install|dry-run]
#
#   destino_zcode  directorio de datos de ZCode (por defecto, el que hay en
#                  el HOME del usuario)
#   modo           install (default) | dry-run
#
# Que instala:
#
#   <destino>/skills/<nombre>/SKILL.md    328 skills
#   <destino>/commands/<nombre>.md         99 comandos (menu `/`)
#   <destino>/agents/<nombre>.md           72 subagentes
#   <destino>/cli/config.json              bloque `hooks` (25 handlers)
#
# El script no contiene rutas del estado de la aplicacion: el destino se recibe
# como argumento y las rutas internas se derivan de el. No borra nada: sobre
# escribe fichero a fichero, de modo que se puede relanzar sin miedo.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# BASE contiene los arboles `mcode/` y `zcode/`. Por defecto es el area de
# trabajo del build; la instalacion publica usa `catalog/`.
BASE="${ECC_PORT_DIST:-$HERE/dist}"
DIST="$BASE/zcode"
MODE="${2:-install}"
DEST="${1:-$HOME/.zcode}"
SHIM_SRC="$HERE/hooks/zcode-hook.sh"
NORMALIZER_SRC="$HERE/hooks/normalize-hook-input.js"

# El shim se instala dentro del arbol de ZCode en vez de apuntar al repositorio
# del port: asi el config.json no contiene ninguna ruta de esta maquina.
RUNTIME_DIR="$DEST/ecc-port"
SHIM="$RUNTIME_DIR/zcode-hook.sh"

if [ "$MODE" = "dry-run" ]; then
  echo "DRY-RUN: destino $DEST"
  echo "  skills   : $(find "$DIST/skills" -maxdepth 1 -mindepth 1 -type d | wc -l | tr -d ' ')"
  echo "  comandos : $(find "$DIST/commands" -maxdepth 1 -mindepth 1 -type f -name '*.md' | wc -l | tr -d ' ')"
  echo "  agentes  : $(find "$DIST/agents" -maxdepth 1 -mindepth 1 -type f -name '*.md' | wc -l | tr -d ' ')"
  echo "  hooks    : $(python3 -c "
import json
d=json.load(open('$DIST/hooks-config.json'))
ev=d['hooks']['events']
print(sum(len(g['hooks']) for groups in ev.values() for g in groups))")"
  echo "  shim     : $SHIM"
  exit 0
fi

for d in "$DIST/skills" "$DIST/commands" "$DIST/agents"; do
  [ -d "$d" ] || { echo "ERROR: no existe $d — ejecuta primero los conversores" >&2; exit 1; }
done
[ -f "$DIST/hooks-config.json" ] || { echo "ERROR: falta hooks-config.json" >&2; exit 1; }

mkdir -p "$DEST/skills" "$DEST/commands" "$DEST/agents" "$DEST/cli" "$RUNTIME_DIR"

# 0. Shim del port dentro del arbol de ZCode.
echo "==> Instalando el shim en $RUNTIME_DIR"
cp "$SHIM_SRC" "$SHIM"; chmod 755 "$SHIM"
cp "$NORMALIZER_SRC" "$RUNTIME_DIR/normalize-hook-input.js"

# El runtime de hooks: primero el vendorizado en este repo (que es lo que
# hace posible una instalacion autocontenida) y, si no esta, el checkout de
# ECC. En ambos casos la ruta queda en un fichero al lado del shim: no se
# incrusta en el codigo y se corrige sin reinstalar.
VENDORED="$HERE/vendor/ecc-runtime"
if [ -d "$VENDORED/scripts/hooks" ]; then
  find "$RUNTIME_DIR/runtime" -depth -delete 2>/dev/null || true
  mkdir -p "$RUNTIME_DIR/runtime"
  cp -R "$VENDORED/scripts" "$RUNTIME_DIR/runtime/"
  printf '%s\n' "$RUNTIME_DIR/runtime" > "$RUNTIME_DIR/ecc-root"
  echo "    runtime vendorizado -> $RUNTIME_DIR/runtime"
else
  ECC_ROOT="$(python3 "$HERE/tools/paths.py" ecc_root 2>/dev/null || true)"
  if [ -n "$ECC_ROOT" ]; then
    printf '%s\n' "$ECC_ROOT" > "$RUNTIME_DIR/ecc-root"
    echo "    runtime externo -> $ECC_ROOT"
  else
    echo "    AVISO: sin runtime de hooks (ni vendor ni checkout de ECC). Los hooks no funcionaran."
  fi
fi

# 1. Skills.
echo "==> Instalando skills en $DEST/skills"
count=0
for src in "$DIST/skills"/*/; do
  name="$(basename "$src")"
  mkdir -p "$DEST/skills/$name"
  cp -R "$src/." "$DEST/skills/$name/"
  count=$((count + 1))
done
echo "    $count skills"

# 2. Comandos.
echo "==> Instalando comandos en $DEST/commands"
count=0
for src in "$DIST/commands"/*.md; do
  name="$(basename "$src")"
  cp "$src" "$DEST/commands/$name"
  count=$((count + 1))
done
echo "    $count comandos"

# 3. Subagentes.
echo "==> Instalando subagentes en $DEST/agents"
count=0
for src in "$DIST/agents"/*.md; do
  name="$(basename "$src")"
  cp "$src" "$DEST/agents/$name"
  count=$((count + 1))
done
echo "    $count subagentes"

# 4. Tokens de ruta -> rutas reales de esta maquina.
echo "==> Resolviendo tokens de ruta"
find "$DEST/skills" "$DEST/commands" "$DEST/agents" -type f \
  \( -name '*.md' -o -name '*.sh' -o -name '*.json' -o -name '*.yaml' \) -exec \
  sed -i '' \
    -e "s|__ZCODE_DATA_DIR__|$DEST|g" \
    -e "s|__ZCODE_SKILLS_ROOT__|$DEST/skills|g" \
    -e "s|__ECC_ROOT__|$DEST/ecc-port/runtime|g" {} +

# 5. Hooks: se fusiona el bloque `hooks` en el config.json del usuario.
echo "==> Fusionando hooks en $DEST/cli/config.json"
if [ -f "$DEST/cli/config.json" ]; then
  cp "$DEST/cli/config.json" "$DEST/cli/config.json.bak"
fi

python3 - "$DIST/hooks-config.json" "$DEST/cli/config.json" "$SHIM" "$DEST" <<'PY'
import json, sys

hooks_src, config_path, shim, zcode_home = sys.argv[1:5]

with open(hooks_src, encoding="utf-8") as f:
    hooks = json.load(f)

# El shim se guarda con una ruta absoluta: ZCode lo ejecuta desde el shell.
text = json.dumps(hooks)
text = text.replace("__ZCODE_HOOK_SHIM__", shim)
hooks = json.loads(text)

config = {}
try:
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)
except FileNotFoundError:
    config = {}
except Exception as exc:
    raise SystemExit(f"ERROR: {config_path} no es JSON valido: {exc}")

if not isinstance(config, dict):
    raise SystemExit(f"ERROR: {config_path} no es un objeto JSON")

config["hooks"] = hooks["hooks"]

with open(config_path, "w", encoding="utf-8") as f:
    json.dump(config, f, indent=2, ensure_ascii=False)
    f.write("\n")

n = sum(len(g["hooks"]) for groups in hooks["hooks"]["events"].values() for g in groups)
print(f"    {n} handlers en {len(hooks['hooks']['events'])} eventos, enabled={hooks['hooks'].get('enabled')}")
PY

echo
echo "Listo. Comprobacion:"
echo "  python3 tools/validate_zcode.py --root \"$DEST\" --hooks \"$DEST/cli/config.json\""
