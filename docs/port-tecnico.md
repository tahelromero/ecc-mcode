# ecc-port

Puente entre el catálogo de [ECC](https://github.com/affaan-m/ECC) (Affaan Mustafa, MIT)
y **MiniMax Code** y **ZCode**. Este repo no contiene skills: contiene el **conversor**
que las produce de forma reproducible, más la documentación del mapeo.

```text
ECC (upstream, MIT)  ──convert_skills.py──▶  dist/mcode/skills/  ──install.sh────▶  MiniMax Code
ECC (upstream, MIT)  ──convert_zcode_*.py─▶  dist/zcode/         ──install_zcode.sh▶  ZCode
```

## Por qué un conversor y no un fork

ECC se actualiza con frecuencia (v2.2.3 al momento de escribir esto). Un fork
obligaría a reconciliar manualmente cada cambio upstream. Con un conversor, subir
de versión es `git pull` en ECC + `build.sh`, y el diff queda auditable.

## Uso

```bash
# 1. Convertir el catálogo completo de skills
python3 tools/convert_skills.py \
  --ecc <ruta a ECC> \
  --out  dist/mcode/skills \
  --report dist/report-skills.json

# 2. Verificar con el linter real de MiniMax Code
LINT="$HOME/.minimax/.builtin-skills/skill-creator/scripts/lint-skill.js"
for d in dist/mcode/skills/*/; do node "$LINT" "$d" || echo "FALLA: $d"; done

# 3. Instalar (dry-run primero)
./tools/install.sh <destino_skills> dry-run
./tools/install.sh <destino_skills> install

# 4. Recortar las descripciones (el catálogo que se inyecta en cada turno)
python3 tools/compress_descriptions.py --skills <destino_skills> --max-chars 180

# 5. Comprobar el coste resultante
python3 tools/measure_catalog.py --skills <destino_skills>
```

O todo de una vez, para las dos aplicaciones:

```bash
./tools/build.sh --install
```

El conversor **no** escribe nunca dentro del directorio de datos de la aplicación:
las rutas de MiniMax Code se emiten como tokens (`__MCODE_DATA_DIR__`,
`__MCODE_SKILLS_ROOT__`, `__MCODE_PROJECT_DIR__`) y las resuelve `install.sh`
en el momento de instalar, sobre una copia temporal — `dist/` queda intacto y
portable, y el instalador es idempotente.

---

# Cómo se opera

La idea es que **no hay que activar nada**. Todo el catálogo está instalado en
las raíces que las dos aplicaciones escelan solas.

## MiniMax Code

| Recurso | Cantidad | Cómo se usa |
|---|---|---|
| Skills | 427 | **Automático**: el modelo lee el catálogo y carga la que encaja con tu petición. También puedes pedirla por nombre: *"carga la skill `laravel-patterns` y revisa este controller"*. |
| Subagentes | 72 | Pides la tarea en lenguaje natural y el agente primario despacha al especialista: *"pásale esto al revisor de PHP"*. Se pueden pedir por nombre (`php-reviewer`, `django-reviewer`, `go-build-resolver`…). |
| Hooks | 27 | **Automático**, sin acción. Corren en cada sesión. |

Medido en el log del runtime tras el reinicio:

```json
{"event":"skill_catalog_window","skills":522,"catalog_tokens":7967,"descriptions_dropped":386}
```

522 skills en el catálogo (las 427 de ECC más las tuyas y las del plugin
integrado) por **7.967 tokens**: el runtime aplica su propio presupuesto y
lista sin descripción las 386 que no caben. Esas siguen siendo **cargables por
nombre**, solo se les da menos pista al modelo para que las descubra sola.

Los 72 subagentes aparecen con `showInAgentList: true` y `agentRole: worker`.
El listado `agent_list` pagina de 25 en 25.

### Los 99 comandos de ECC en MCode

MCode no tiene comandos, así que los 99 se instalaron como skills. 86 conservan
su nombre original; 13 colisionaban con una skill y llevan sufijo `-cmd`
(`code-review-cmd`, `orch-build-mvp-cmd`, `plan-canvas-cmd`…). Todas están
marcadas con `metadata.kind: command` en el frontmatter.

### La Fact-Forcing Gate

El hook `pre-bash-dispatcher` de ECC **deniega el primer comando Bash de cada
sesión** y pide presentar, en una frase, la petición del usuario y qué verifica
el comando. Es el diseño de ECC, no un fallo, pero conviene saberlo: la primera
orden de terminal de cada sesión te va a pedir ese contexto.

Se desactiva en **Settings → Hooks → Global**, quitando ese handler.

## ZCode

Hay que **reiniciar ZCode** (o abrir sesión nueva) para que recoja el catálogo.

| Recurso | Cantidad | Cómo se usa |
|---|---|---|
| Skills | 328 | **Automático**, o forzadas con `/skill <nombre> <petición>` |
| Comandos | 99 | `/nombre-comando` en el composer, o el menú `/` |
| Subagentes | 72 | Se listan en **Settings → Subagents**; el agente primario los despacha |
| Hooks | 25 | **Automático** (`hooks.enabled: true` en `~/.zcode/cli/config.json`) |

Aquí los 99 comandos de ECC son **comandos nativos**, con su nombre original:
`/code-review`, `/orch-build-mvp`, `/plan-canvas`… sin sufijos.

## Ejemplos directos

| Quiero… | Digo |
|---|---|
| Una skill concreta | *"usa la skill `laravel-patterns` para revisar este controller"* |
| Que se dispare sola | *"revisa este código PHP"* (el modelo elige `php-reviewer` + `laravel-patterns`) |
| Un comando de ECC | *"ejecuta `/orch-build-mvp` con esta feature"* |
| Un subagente | *"manda esto al `go-build-resolver`"* |
| Ver el catálogo | *"¿qué skills tienes disponibles para Rust?"* |

## Mantenimiento

```bash
# Subir de versión de ECC
git -C <ruta a ECC> pull
cd <ruta a este repo> && ./tools/build.sh --install

# Recortar el catálogo de MCode (208 skills en vez de 427)
./tools/apply_profiles.sh core
./tools/apply_profiles.sh all      # volver al catálogo completo
```

**ZCode necesita reinicio** después de cualquier cambio: el catálogo se calcula
al abrir la sesión. MCode lo recalcula por turno.



## Mapeo aplicado

| Origen ECC | Destino en MCode | Regla |
|---|---|---|
| `skills/<n>/SKILL.md` | skill con el mismo nombre | copia + normalización |
| frontmatter `license` | `metadata.license` | `license` está prohibido por el linter |
| frontmatter `allowed-tools` | *eliminada* | idem |
| frontmatter `tools:` | nombres nativos | `Read`→`read`, `Write`→`write`, `Task`→`task`… |
| `description` sin frase de disparo | frase añadida | el linter exige un disparador explícito |
| body > 500 líneas | corte a `references/<skill>-details.md` | límite duro del linter |
| `README.md` en la raíz | `references/README.md` | archivo prohibido en la raíz |
| `${CLAUDE_PLUGIN_ROOT}` | ruta absoluta del checkout de ECC | las skills se instalan fuera del plugin |
| `${CLAUDE_SKILL_DIR}` | `<skills-root>/<skill>` | idem |
| `${CLAUDE_CONFIG_DIR}` | `<data-dir>` | |
| `${CLAUDE_PROJECT_DIR}` | `${MINIMAX_PROJECT_DIR}` | variable nativa de los hooks |
| `~/.claude/*` | `<data-dir>/*` | |
| `Read`/`Write`/`Task`… en prosa | intactos | solo se reescriben entre acentos graves o seguidos de “tool”, y nunca dentro de bloques de código |

### Lo que **no** se puede portar tal cual

- **`PostToolUseFailure`** — evento de Claude Code que no existe en MCode. Sus dos
  handlers se montan sobre `PostToolUse`. Como MCode no expone `tool_response`
  en ese evento, la detección de fallos MCP se degrada a no-op.
- **Los hooks como plugin** — el formulario de submission de MiniMax Code no
  acepta el campo `hooks` ni archivos Hook JSON. Un plugin publicado es
  Skills + MCP + App. Los hooks se instalan aparte en `hooks.json`.
- **Los comandos como comandos** — MCode no tiene capacidad `commands` en
  plugins. Se convierten en skills (ver `tools/convert_commands.py`).

## Hooks

Los 28 hooks de ECC se traduyen a **27 handlers de MCode** (se descarta el de
PowerShell: esa herramienta no existe en MCode).

```bash
python3 tools/convert_hooks.py --ecc <ruta ECC> --out dist/mcode
python3 tools/test_hooks.py --out dist/mcode     # valida contra las reglas de MCode
cp dist/mcode/hooks.json <data-dir>/hooks.json && chmod 600 <data-dir>/hooks.json
```

### El shim: `hooks/ecc-hook.sh`

El hook inline de ECC (`node -e "..."`) es un bootstrap que resuelve la raíz de
ECC y delega en `scripts/hooks/`. Se sustituye por el shim, que hace tres cosas
que MCode no cubre:

1. **Normaliza el payload.** Los scripts de ECC comparan el nombre de la
   herramienta contra los nombres de Claude Code (`Bash`, `Write`, `Skill`,
   `mcp__x__y`). MCode usa nombres nativos en minúscula (`bash`, `write`,
   `skill`, `mcp_invoke`). Sin normalizar, los hooks se ejecutarían pero no
   detectarían nada.
2. **Aísla el estado.** `ECC_AGENT_DATA_HOME` apunta a `~/.ecc-agent-data`. Sin
   esto, ECC lee la configuración real de Claude Code de `~/.claude` y sus
   guardas llegan a **bloquear herramientas ajenas** — reproducirlo durante el
   desarrollo de este port fue exactamente lo que motivó el aislamiento.
3. **Respeta la regla de Stop de MCode.** Un hook `Stop` que bloquea debe
   salir con 0 cuando `stop_hook_active` es true, o el agente continúa hasta
   ocho veces más en el mismo turno.

### Traducción de matchers

| Claude Code | MiniMax Code |
|---|---|
| `Bash` | `bash` |
| `Write` / `Edit` / `MultiEdit` / `NotebookEdit` | `write` / `edit` |
| `Skill` | `skill` |
| `^mcp__` | `mcp_invoke` |
| `.*` | sin matcher (se ejecuta siempre) |
| `PowerShell` | descartado |

### Tiempos medidos

Cada hook se midió con un payload representativo. El presupuesto de MCode es
10 s por handler y 15 s compartidos por evento (3 s en `SessionEnd`):

| Evento | Suma de los handlers | Presupuesto |
|---|---|---|
| PreToolUse (9) | ~2,2 s | 15 s |
| Stop (8) | ~2,5 s | 15 s |
| PostToolUse (4) | ~1,2 s | 15 s |
| SessionStart (2) | ~0,6 s | 15 s |
| UserPromptSubmit (2) | ~0,4 s | 15 s |
| PreCompact (1) | ~0,3 s | 15 s |
| SessionEnd (1) | ~0,3 s | 3 s |

Ningún handler bloqueó en las pruebas y los hooks `Stop` respetaron
`stop_hook_active`.

## Agents

Los 72 agentes de ECC se crean con `agent_create`. El `system_prompt` **no**
inlinea el spec completo (72 cuerpos serían ~360 KB de contexto): enruta al
fichero upstream, de modo que el agente se mantiene al día cuando ECC se
actualiza.

```bash
python3 tools/convert_agents.py --ecc <ruta ECC> --out dist/mcode/agents.json
```

| Nivel de ECC | Modelo en MCode | Agentes |
|---|---|---|
| `opus` | `minimax/MiniMax-M4` | 4 |
| `sonnet` | `minimax/MiniMax-M3` | 62 |
| `haiku` | `minimax/MiniMax-M3.1-Flash` | 6 |

El modelo se fija en `config.yaml` dentro del directorio del agente.

## Disponibilidad: el operador no tiene que activar nada

MCode no tiene forma de **activar o desactivar skills individuales**: el
catálogo es el conjunto de directorios que la app escanea, y todo lo que
encuentra se inyecta en cada turno. Tampoco hay un plugin local instalable
(las rutas de plugin son de la app), y el ámbito de proyecto
(`<repo>/.minimax/skills/`) *suma* al ámbito de usuario: no puede ocultarlo.

De ahí la única forma de que las 427 skills estén al alcance del operador sin
que tenga que hacer nada: **instalarlas todas en la raíz de usuario**. Eso es lo
que hace `install.sh`, y es el estado por defecto tras la instalación.

```
~/.minimax/skills/     →  427 skills, visibles en todas las sesiones
~/.minimax/skills-library/  →  vacío por defecto
```

Verificado: `laravel-patterns` y `django-tdd` cargan por nombre desde la raíz de
usuario, incluidas las que en una fase anterior estaban apartadas.

### Palancas de recorte (opcionales)

Si en algún momento el catálogo completo resulta pesado, se recorta sin
perder ninguna skill: las que no se ven siguen instaladas y vuelven con un
comando.

```bash
./tools/apply_profiles.sh                  # todo visible (por defecto)
./tools/apply_profiles.sh core             # solo las 208 de core
./tools/activate_stack.sh --stack php      # solo el stack php
./tools/apply_profiles.sh all              # volver al catálogo completo
```

El script es idempotente y nunca borra: solo mueve directorios entre la raíz de
usuario y la biblioteca. Los perfiles son YAML editable
(`profiles/core.yaml`, `dev.yaml`, `library.yaml`), no una heurística opaca:
mover una skill de un perfil a otro es editar una línea.

Stacks disponibles: `php` `python` `js` `java` `mobile` `data` `infra`.

## Costo en contexto

El coste no viene del cuerpo de la skill —7,2 MB que solo se cargan al
activarla— sino del bloque `<available_skills>`, que inyecta **nombre y
descripción** de todas las skills visibles en cada turno.

Con el catálogo completo sin recortar eran ~28.400 tokens por turno. El recorte
de longitud (no de alcance) lo deja en ~19.800 manteniendo las 427 skills
disponibles.

### Longitud: qué ocupa cada descripción

```bash
python3 tools/compress_descriptions.py --skills ~/.minimax/skills --max-chars 180
```

El recorte conserva la primera frase (*qué es*) y la de disparo (*cuándo se
activa*), y descarta el resto de la prosa. Si la frase de disparo no la acepta el
linter —que exige `when`, `trigger`, `use this`, `load this` o comillas— se
reformula en `Use this skill when: …` sin perder la enumeración de casos.

Corta por frontera de cláusula cuando puede y elimina conectores colgantes
(`… or checking responsive layout and.` → `… or checking responsive layout.`),
de modo que ninguna descripción queda con la frase rota. Hay una comprobación
automática de cierres colgantes sobre las 427.

El resultado se valida siempre contra `lint-skill.js`: **427/427 pasan**.

### Resultado

| | Skills | Tokens por turno |
|---|---|---|
| Catálogo completo sin recortar | 427 | ~28.400 |
| Catálogo completo recortado (**por defecto**) | 427 | ~19.800 |
| Solo perfil `core` | 208 | ~11.100 |

Se paga ~8.600 tokens por turno para que las 219 skills que estaban apartadas
vuelvan a estar disponibles al instante.

---

# ZCode

El mismo catálogo, convertido a la superficie de **ZCode** (z.ai). El mapeo es
más directo que en MiniMax Code: ZCode tiene comandos y subagentes nativos, así
que casi nada se deforma.

## Superficie de ZCode (verificada)

Todo lo que sigue está confirmado contra los plugins oficiales que ZCode trae
instalados (`~/.zcode/cli/plugins/cache/zcode-plugins-official/`: `zcode-guide`,
`skill-creator`, `diagnosing-*`) y contra el binario de la app
(`/Applications/ZCode.app/Contents/Resources/app.asar`).

| Recurso | Dónde vive | Nota |
|---|---|---|
| Skills | `~/.zcode/skills/<n>/SKILL.md` | también `~/.agents/skills/` |
| Comandos | `~/.zcode/commands/<n>.md` | también `~/.agents/commands/` |
| Subagentes | `~/.zcode/agents/<n>.md` | `<repo>/.zcode/agents/` en ámbito proyecto |
| Hooks | `~/.zcode/cli/config.json` → `hooks` | `enabled: true` o no se ejecutan |
| Instrucciones | `~/.zcode/AGENTS.md` | `CLAUDE.md` **no** se lee en runtime |

El orden de descubrimiento es: `~/.zcode/skills` → `~/.agents/skills` →
`<repo>/.zcode/skills` → `<repo>/.agents/skills` → plugins. En el mismo nivel
`.zcode` gana a `.agents`.

## Instalación

```bash
# 1. Convertir
python3 tools/convert_zcode_skills.py   --ecc <ECC> --out dist/zcode/skills
python3 tools/convert_zcode_commands.py --ecc <ECC> --out dist/zcode/commands
python3 tools/convert_zcode_agents.py   --ecc <ECC> --out dist/zcode/agents \
    --models profiles/zcode-models.yaml
python3 tools/convert_zcode_hooks.py   --ecc <ECC> --out dist/zcode

# 2. Validar contra las reglas del runtime
python3 tools/validate_zcode.py --root dist/zcode --hooks dist/zcode/hooks-config.json

# 3. Instalar (dry-run primero)
./tools/install_zcode.sh "$HOME/.zcode" dry-run
./tools/install_zcode.sh "$HOME/.zcode" install

# 4. Comprobar los hooks con payloads reales
python3 tools/test_zcode_hooks.py --config "$HOME/.zcode/cli/config.json"
```

## Qué se instala

| | Cantidad | Dónde |
|---|---|---|
| Skills | 328 | `~/.zcode/skills/<n>/SKILL.md` |
| Comandos | 99 | `~/.zcode/commands/<n>.md` |
| Subagentes | 72 | `~/.zcode/agents/<n>.md` |
| Hooks | 25 | `~/.zcode/cli/config.json` → `hooks.events` |

## Diferencias con MiniMax Code

| | MiniMax Code | ZCode |
|---|---|---|
| Comandos de ECC | convertidos en skills (no hay comandos) | **comandos nativos** en el menú `/` |
| Colisiones nombre skill/comando | 13 nombres had que llevar sufijo `-cmd` | ninguna: son espacios distintos |
| `allowed-tools` en comandos | se elimina | **se conserva** (ZCode lo reconoce) |
| `model` en comandos | se elimina | **se conserva** |
| Evento `PostToolUseFailure` | no existe → se monta sobre `PostToolUse` | **existe de forma nativa** |
| Eventos `PreCompact` / `SessionEnd` | no existen | no existen → se descartan |
| Nombres de herramienta en hooks | nativos en minúscula (`bash`, `write`) | **estilo Claude** (`Bash`, `Write`) |
| Subagentes | `agent_create` + `config.yaml` | `.md` con frontmatter, el cuerpo es el prompt |
| Hooks | `hooks.json` propio de la app | bloque `hooks` dentro de `config.json` |

## Reglas del runtime que hay que respetar

**Skills.** El frontmatter se parsea con un **parser YAML real** (no es un
parser plano): un escape mal hecho invalida el fichero entero y la skill se
queda sin descripción, es decir, se descubre pero nunca se activa. Por eso
`tools/yamlout.py` emite todos los escalares con comillas simples y duplica las
comillas simples internas.

- `name` y `description` son obligatorios; una `description` de más de 1024
  caracteres descarta la skill.
- Al presentar la skill al modelo, la `description` se trunca a ~250
  caracteres: el disparador tiene que caber ahí. El conversor lo adelanta
  recortando la parte de "qué es".
- Las descripciones en CJK se conservan intactas: su disparador va en chino y
  los detectores en inglés no lo verían.

**Comandos.**

- El nombre viene del **nombre del archivo** y debe cumplir
  `^[a-z0-9][a-z0-9_:-]{0,63}$`; en otro caso el comando se descarta.
- El frontmatter es plano: las claves con sangría se ignoran.
- El shell dinámico (bloques ```!```) se rechaza.

**Subagentes.** `name` y `description` obligatorios; `model` con formato
`<providerId>/<modelId>`; `color` dentro del conjunto válido. El cuerpo del
archivo es el prompt del sistema, así que aquí **se inlinea** el spec completo
(72 cuerpos, ~360 KB en disco) en lugar de enrutar al fichero upstream como se
hace en MCode: así el subagente es autocontenido.

**Hooks.**

- `hooks.enabled: true` es obligatorio: los hooks de configuración están
  desactivados por defecto.
- Siete eventos exactos. `PostToolUseFailure` es nativo; `PreCompact` y
  `SessionEnd` de ECC se descartan.
- Los matchers son expresiones regulares **sensibles a mayúsculas** contra el
  nombre de la herramienta. Como ZCode usa los nombres de Claude Code
  (`Bash`, `Read`, `Write`, `Edit`, `Agent`), los de ECC no necesitan traducción.
- `timeout` va en **segundos**; `timeoutMs` en milisegundos.

## El shim: `hooks/zcode-hook.sh`

A diferencia de MCode, aquí no hace falta traducir el payload: ZCode ya usa
los nombres de herramienta de Claude Code. El shim se ocupa de lo demás:

1. **Enseñarle a ECC dónde está.** El bootstrap de ECC busca su raíz en
   `CLAUDE_PLUGIN_ROOT` o en `~/.claude/plugins`; en ZCode no existe ninguna de
   las dos. Se exporta `ECC_PLUGIN_ROOT` con el checkout de ECC.
2. **Aislar el estado.** `ECC_AGENT_DATA_HOME` apunta a `~/.ecc-agent-data`, de
   modo que los hooks no leen ni escriben en `~/.claude`, que en esta máquina
   pertenece a Claude Code. Sin aislamiento, ECC lee la configuración real de
   Claude Code y sus guardas llegan a bloquear herramientas ajenas.
3. **Respetar la regla de Stop.** Si el hook de Stop intenta bloquear en un
   turno que ya se está continuando (`stop_hook_active`), no vuelve a bloquear.

## Modelos de los subagentes

El mapeo vive en `profiles/zcode-models.yaml`, editable:

| Nivel ECC | Modelo en ZCode | Agentes |
|---|---|---|
| `opus` | `glm-5.4` | 4 |
| `sonnet` | `GLM-5.3-Flash` | 62 |
| `haiku` | `GLM-4.7-Flash` | 6 |

El `providerId` (`account:zai-start-plan`) y los `modelId` son los de la cuenta
de Z.ai activa en esta máquina; se pueden confirmar en
`~/.zcode/v2/provider_config.json` y en la tabla `model_usage` de
`~/.zcode/cli/db/db.sqlite`.

## Resultados medidos

| Comprobación | Resultado |
|---|---|
| Skills descubiertas por el algoritmo de ZCode | 328/328 |
| Frontmatter YAML inválido | 0 |
| Skills sin descripción (no se activarían) | 0 |
| Comandos con nombre válido | 99/99 |
| Subagentes con `name` y `description` | 72/72 |
| Hooks ejecutados con payload real | 25/25, rc=0, sin bloqueos |
| Salida de hooks | vacía o JSON dentro del esquema |
| Tiempo total de los 25 hooks | ~6,9 s (máx. por evento: 2,6 s) |
| Escrituras de los hooks en `~/.claude` | ninguna |

El catálogo que ZCode inyecta por turno (nombre + descripción de las 328 skills
y de los 99 comandos) queda en **~23.000 tokens**.

### Una nota sobre la "Fact-Forcing Gate"

El hook `pre-bash-dispatcher` de ECC devuelve `permissionDecision: "deny"` en
el primer comando Bash de cada sesión, pidiendo presentar la petición en una
frase y para qué sirve el comando. Es el comportamiento diseñado de ECC, no un
fallo. Si molesta en ZCode, se quita ese handler de
`~/.zcode/cli/config.json` → `hooks.events.PreToolUse`.

## Licencia

El contenido portado es MIT de ECC. Se conserva la atribución:

```
ECC — the agent harness operating system
Copyright (c) Affaan Mustafa
https://github.com/affaan-m/ECC — MIT License
```

Este repositorio de tooling se distribuye bajo la misma licencia MIT.
