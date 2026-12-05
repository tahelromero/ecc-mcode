#!/usr/bin/env bash
# build.sh — regenera el artefacto completo para MiniMax Code y ZCode.
#
#   ./tools/build.sh [ruta ECC] [--install] [--skip-lint]
#
# Sin argumentos usa el checkout de ECC declarado en profiles/paths.yaml.
# Con --install instala ademas en los destinos de cada aplicacion.
# Con --skip-lint se salta el linter (solo si no esta disponible).
#
# Para subir de version de ECC:
#   git -C <ruta ECC> pull && ./tools/build.sh --install
#
# El build NO toca el estado de ninguna aplicacion: solo escribe en dist/.
# La instalacion es un paso aparte y explicito.
#
# El orden de la instalacion importa:
#
#   skills -> agentes -> hooks -> comprimir -> politica MCP -> lint
#
# La politica MCP va al final porque parchea los ficheros ya instalados, y el
# lint va el ultimo porque valida lo que el operador se va a encontrar, no lo
# que hay en dist/.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ECC=""
DO_INSTALL=0
SKIP_LINT=0

for arg in "$@"; do
  case "$arg" in
    --install) DO_INSTALL=1 ;;
    --skip-lint) SKIP_LINT=1 ;;
    --*) echo "opcion desconocida: $arg" >&2; exit 2 ;;
    *) ECC="$arg" ;;
  esac
done

if [ -z "$ECC" ]; then
  ECC="$(python3 "$HERE/tools/paths.py" ecc_root 2>/dev/null || true)"
fi
if [ -z "$ECC" ] || [ ! -d "$ECC" ]; then
  echo "ERROR: no se ha encontrado el checkout de ECC." >&2
  echo "  Definelo en profiles/paths.yaml (clave ecc_root) o pasalo como argumento." >&2
  exit 2
fi

cd "$HERE"

# El linter oficial de MiniMax Code. Sin el, el build no puede afirmar que
# las skills son validas: antes el build lo omitia en silencio y daba verde.
LINT="$HOME/.minimax/.builtin-skills/skill-creator/scripts/lint-skill.js"

lint_tree() {
  # lint_tree <directorio de skills> <fichero de informe>
  local dir="$1" report="$2"
  local total=0 fail=0
  : > "$report"
  for d in "$dir"/*/; do
    [ -d "$d" ] || continue
    total=$((total + 1))
    if ! node "$LINT" "$d" >> "$report" 2>&1; then
      fail=$((fail + 1)); echo "FALLA: $(basename "$d")" >> "$report"
    fi
  done
  echo "  $((total - fail))/$total skills pasan lint-skill.js"
  [ "$fail" -eq 0 ] || { echo "  FALLOS:"; grep '^FALLA:' "$report"; return 1; }
  return 0
}

echo "════════════════════════════════════════════════════════════"
echo " 1/4  MiniMax Code — conversion"
echo "════════════════════════════════════════════════════════════"
echo "  ECC: $ECC"
find dist/mcode/skills -depth -delete 2>/dev/null || true
find dist/mcode/specs -depth -delete 2>/dev/null || true
python3 tools/convert_skills.py   --ecc "$ECC" --out dist/mcode/skills --report dist/report-skills.json
python3 tools/convert_commands.py --ecc "$ECC" --out dist/mcode/skills --report dist/report-commands.json
python3 tools/convert_agents.py   --ecc "$ECC" --out dist/mcode/agents.json --specs dist/mcode/specs
python3 tools/convert_hooks.py    --ecc "$ECC" --out dist/mcode

echo
echo "-- Runtime de hooks vendorizado --"
python3 tools/vendor_runtime.py --ecc "$ECC" --out vendor/ecc-runtime

echo
echo "════════════════════════════════════════════════════════════"
echo " 2/4  ZCode — conversion"
echo "════════════════════════════════════════════════════════════"
find dist/zcode -depth -delete 2>/dev/null || true
python3 tools/convert_zcode_skills.py   --ecc "$ECC" --out dist/zcode/skills --report dist/report-zcode-skills.json
python3 tools/convert_zcode_commands.py --ecc "$ECC" --out dist/zcode/commands --report dist/report-zcode-commands.json
python3 tools/convert_zcode_agents.py   --ecc "$ECC" --out dist/zcode/agents --models profiles/zcode-models.yaml --report dist/report-zcode-agents.json
python3 tools/convert_zcode_hooks.py    --ecc "$ECC" --out dist/zcode

echo
echo "════════════════════════════════════════════════════════════"
echo " 3/4  Validacion"
echo "════════════════════════════════════════════════════════════"
echo "-- ZCode (reglas del runtime de ZCode) --"
python3 tools/validate_zcode.py --root dist/zcode --hooks dist/zcode/hooks-config.json --report dist/zcode-validation.json

echo
echo "-- MiniMax Code (linter oficial) --"
if [ "$SKIP_LINT" = "1" ]; then
  echo "  omitida por --skip-lint"
elif [ -f "$LINT" ]; then
  lint_tree dist/mcode/skills dist/lint-build.txt
else
  echo "ERROR: no se encuentra el linter oficial en $LINT" >&2
  echo "  Sin el, el build no puede afirmar que las skills son validas." >&2
  echo "  Usa --skip-lint solo si es intencionado." >&2
  exit 1
fi

echo
echo "════════════════════════════════════════════════════════════"
echo " 4/4  Instalacion"
echo "════════════════════════════════════════════════════════════"
if [ "$DO_INSTALL" = "1" ]; then
  echo "-- MiniMax Code --"
  ECC_PORT_DIST="$HERE/dist" ./tools/install.sh "$HOME/.minimax/skills" install
  python3 tools/install_mcode_agents.py --agents "$HOME/.minimax/agents" --dist dist/mcode --report dist/mcode-agents-report.json
  python3 tools/install_mcode_hooks.py  --data-dir "$HOME/.minimax" --dist dist/mcode --ecc-root "$ECC" --report dist/mcode-hooks-report.json
  python3 tools/compress_descriptions.py --skills "$HOME/.minimax/skills" --max-chars 180
  python3 tools/apply_mcp_policy.py --skills "$HOME/.minimax/skills" --agents "$HOME/.minimax/agents" --report dist/mcp-policy-mcode.json
  if [ "$SKIP_LINT" = "1" ]; then
    echo "  lint omitida por --skip-lint"
  elif [ -f "$LINT" ]; then
    echo "  lint del arbol INSTALADO:"
    lint_tree "$HOME/.minimax/skills" dist/lint-installed.txt
  fi
  python3 tools/measure_catalog.py --skills "$HOME/.minimax/skills"

  echo
  echo "-- ZCode --"
  ECC_PORT_DIST="$HERE/dist" ./tools/install_zcode.sh "$HOME/.zcode" install
  python3 tools/apply_mcp_policy.py --skills "$HOME/.zcode/skills" --agents "$HOME/.zcode/agents" --report dist/mcp-policy-zcode.json
  python3 tools/validate_zcode.py --root "$HOME/.zcode" --hooks "$HOME/.zcode/cli/config.json"
  echo
  python3 tools/test_zcode_hooks.py --config "$HOME/.zcode/cli/config.json" --report dist/zcode-hooks-report.json | head -12
else
  echo "Omitida (usa --install para instalar en las aplicaciones)."
fi

echo
echo "-- Catalogo publicable --"
python3 tools/sync_catalog.py --dist dist --catalog catalog

echo
echo "Listo."
