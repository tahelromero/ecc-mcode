# ECC para MiniMax Code y ZCode

Catálogo completo de [ECC](https://github.com/affaan-m/ECC) —328 skills, 99
comandos, 72 agentes y 27 hooks— convertido al formato que entienden
**MiniMax Code** y **ZCode**, listo para instalar con un comando.

No hay que activar nada. El agente carga la skill que necesita cuando la
necesita.

```bash
git clone https://github.com/tahelromero/ecc-mcode.git
cd ecc-mcode
./install.sh
```

Reinicia la aplicación y ya está.

---

## Qué se instala

| | MiniMax Code (`~/.minimax`) | ZCode (`~/.zcode`) |
| --- | --- | --- |
| Skills | 428 en `skills/` | 329 en `skills/` |
| Comandos | (vienen como skills: `*-cmd`) | 99 nativos en `commands/` |
| Agentes | 72 en `agents/` | 72 subagentes en `agents/` |
| Hooks | 27 en `hooks.json` (7 eventos) | 25 en `cli/config.json` (6 eventos) |
| Runtime de hooks | `ecc-port/` (autocontenido) | `ecc-port/` (autocontenido) |

Los 13 comandos de ECC cuyo nombre choca con una skill de ECC reciben el
sufijo `-cmd` (`code-review-cmd`, `orch-build-mvp-cmd`, `plan-canvas-cmd`, …).

En ZCode los 99 comandos **siguen siendo comandos**, con su nombre original y
su `allowed-tools`: ZCode ya habla el idioma de Claude Code, así que ahí no
hace falta traducir nada.

El runtime de hooks va vendorizado (`vendor/ecc-runtime/`), de modo que la
instalación **no necesita el checkout de ECC** ni depende de dónde esté
clonado este repo.

## Comprobación

```bash
python3 tools/doctor.py
```

Verifica skills, agentes, hooks y rutas, y avisa de lo que haya quedado
apuntando a un sitio que ya no existe. Es la forma de saber si la
instalación está sana sin tener que leer los logs de la aplicación.

## Los servidores MCP se piden cuando hacen falta

El catálogo de ECC da por hecho que ciertos servidores MCP —Context7,
principalmente— ya están conectados. Si no lo están, el agente tiene dos
salidas malas: fingir la salida de una herramienta que no tiene, o fallar en
silencio.

Este port instala una skill propia, [`mcp-on-demand`](port-skills/mcp-on-demand/SKILL.md),
que entrena al agente para que:

1. compruebe la configuración MCP real antes de dar por hecho nada;
2. pida al usuario que autorice el servidor que le falta, indicando nombre,
   transporte, endpoint, autenticación y qué desbloquea;
3. lo configure (la credencial la introduce el usuario, no el agente);
4. reporte **configuración y conectividad por separado**, y
5. vuelva a la tarea.

Los datos de cada proveedor están en [`profiles/mcp-providers.yaml`](profiles/mcp-providers.yaml),
y las skills que dependen de uno llevan la regla inyectada.

**Context7 no viene conectado.** Cuando una tarea lo necesite, el agente te
lo preguntará en ese momento.

## Recortar el catálogo

Instalar todo es lo recomendado, pero se puede reducir:

```bash
python3 tools/classify_profiles.py          # reparte las skills en perfiles
./tools/apply_profiles.sh core              # solo el nucleo (208 skills)
./tools/apply_profiles.sh stack laravel    # nucleo + un stack
./tools/apply_profiles.sh all              # volver a instalar todo
```

Los perfiles son YAML editable en [`profiles/`](profiles/), no una heurística
opaca. La operación es reversible.

El coste en contexto se recorta por longitud, no por alcance: las descripciones
se comprimen a 180 caracteres conservando el disparador. El resultado medido
es de ~20 000 tokens de catálogo, y el runtime aplica además su propio
presupuesto.

## Para quien quiera regenerarlo desde upstream

Este repositorio no **es** un fork de ECC: el catálogo se regenera desde el
upstream, de modo que subir de versión es un `git pull` y un diff auditable.

```bash
git clone https://github.com/affaan-m/ECC.git
cp profiles/paths.yaml profiles/paths.local.yaml
$EDITOR profiles/paths.local.yaml     # ecc_root: /ruta/a/ECC
./tools/build.sh --install
```

El build:

1. convierte el catálogo completo (`dist/`),
2. valida contra las reglas del runtime de cada aplicación,
3. pasa el linter oficial de MiniMax Code sobre `dist/` **y sobre el árbol
   instalado** (si falta el linter, el build falla en vez de omitirlo),
4. instala en ambas aplicaciones,
5. refresca `catalog/`, que es lo que se versiona.

Para regenerar solo el catálogo, sin instalar:

```bash
./tools/build.sh
```

## Documentación técnica

- [`docs/port-tecnico.md`](docs/port-tecnico.md) — el mapeo completo: qué se
  traduce y cómo, los números medidos, el shim de hooks, el presupuesto por
  evento, las diferencias entre MCode y ZCode y qué queda fuera del port.
- [`NOTICE.md`](NOTICE.md) — qué parte de cada fichero viene de ECC y qué es
  trabajo de este port.

## Licencia

MIT. Ver [`LICENSE`](LICENSE) y [`NOTICE.md`](NOTICE.md).

El catálogo, los agentes y el runtime de hooks son obra de
[Affaan Mustafa y los colaboradores de ECC](https://github.com/affaan-m/ECC),
bajo licencia MIT. Este repositorio no está afiliado con ECC ni con MiniMax.
