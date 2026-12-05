# NOTICE

Este repositorio es un **port** de [ECC](https://github.com/affaan-m/ECC)
(`ecc-universal`, v2.2.3) para MiniMax Code y ZCode. No es un proyecto
independiente del que contenga trabajo original sobre ECC: la mayor parte de
lo que se distribuye aqui son las skills, comandos, agentes y hooks de ECC,
convertidos al formato que entienden esas dos aplicaciones.

## Origen

| Qué | De dónde viene | Licencia |
| --- | --- | --- |
| `catalog/mcode/skills/` | ECC `skills/` + ECC `commands/` | MIT |
| `catalog/mcode/specs/` | ECC `agents/` | MIT |
| `catalog/mcode/agents.json` | ECC `agents/` | MIT |
| `catalog/mcode/hooks.json` | ECC `hooks/hooks.json` | MIT |
| `catalog/zcode/` | ECC `skills/`, `commands/`, `agents/`, `hooks/` | MIT |
| `vendor/ecc-runtime/` | ECC `scripts/hooks/` + `scripts/lib/` | MIT |
| `tools/`, `install.sh`, `uninstall.sh`, `profiles/`, `hooks/`, `port-skills/` | Trabajo original de este port | MIT |

ECC es MIT: <https://github.com/affaan-m/ECC/blob/main/LICENSE>
Copyright (c) 2026 Affaan Mustafa.

## Lo que es trabajo de este port

El conversor, los instaladores, los validadores y la politica de MCP bajo
demanda son codigo de este repositorio. En concreto:

* **Traduccion del formato de skills.** ECC usa frontmatter con `name` y
  `description`; MiniMax Code y ZCode tienen requisitos propios sobre la
  descripcion (que sea un disparador, no un resumen) y sobre el limite de
  lineas del cuerpo.
* **Traduccion de los comandos.** En ZCode los 99 comandos de ECC siguen siendo
  comandos nativos (`~/.zcode/commands/`), con su nombre original y su
  `allowed-tools`. En MiniMax Code no hay comandos nativos, asi que se
  convierten en skills; 13 nombres colisionaban con skills existentes y
  reciben el sufijo `-cmd`.
* **Traduccion de los agentes.** En ZCode el spec se inlinea como prompt del
  sistema (subagentes autocontenidos). En MiniMax Code el prompt enruta a un
  fichero `ecc-spec.md` copiado junto al agente, para no reenviar ~360 KB de
  contexto en cada carga.
* **Traduccion de los hooks.** Los nombres de herramienta de Claude Code
  (`Bash`, `Write`, `Skill`) se traducen a los de MiniMax Code (`bash`, `write`,
  `skill`); `PostToolUseFailure` se monta sobre `PostToolUse`; `PreCompact` y
  `SessionEnd` no existen en ZCode y se descartan. En ZCode no hace falta
  traducir nada: ya usa los nombres de Claude Code.
* **Shim de ejecucion.** Los hooks de ECC son scripts de Node que esperan el
  payload de Claude Code y su `CLAUDE_PLUGIN_ROOT`. El shim normaliza el
  payload, exporta `ECC_PLUGIN_ROOT` y aisla el estado con
  `ECC_AGENT_DATA_HOME` para que los hooks no toquen el `~/.claude` de otras
  herramientas de la maquina.
* **Politica de MCP bajo demanda.** Las skills que dependen de un servidor MCP
  (Context7, sobre todo) se parchean para que el agente pida al usuario que
  lo autorice en el momento en que lo necesita, en vez de asumir que ya esta
  conectado. Ver `port-skills/mcp-on-demand/SKILL.md`.

## Licencia

MIT, la misma que ECC. Ver `LICENSE`.

Este repositorio no esta afiliado con ECC ni con MiniMax. ECC y sus
colaboradores son los autores originales de las skills, los comandos, los
agentes y los hooks que aqui se distribuyen.
