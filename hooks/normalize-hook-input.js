#!/usr/bin/env node
'use strict';

/**
 * normalize-hook-input.js
 *
 * Puente entre el payload de un hook de MiniMax Code y el que espera ECC.
 *
 * ECC esta escrito para Claude Code. Sus scripts internos comparan el nombre
 * de la herramienta contra los nombres de Claude ("Bash", "Write", "Skill",
 * "mcp__server__tool"...) y no contra los de MCode, que son en minuscula y
 * nativos ("bash", "write", "skill", "mcp_invoke").
 *
 * Sin esta normalizacion, los hooks de ECC se ejecutarian pero no detectarian
 * nada: compararian "bash" con "Bash" y no coincidiria nunca.
 *
 * Se lee el JSON del hook por stdin, se reescribe y se emite por stdout para
 * que lo consuma el bootstrap de ECC. El bootstrap usa el stdout que le
 * devuelve el script hijo para detectar el patron "passthrough" (el script
 * devuelve el input original sin modificar), por lo que el valor normalizado
 * sirve tanto de entrada como de referencia de comparacion: no se rompe.
 */

const TOOL_MAP = {
  bash: 'Bash',
  read: 'Read',
  write: 'Write',
  edit: 'Edit',
  grep: 'Grep',
  glob: 'Glob',
  task: 'Task',
  skill: 'Skill',
  todowrite: 'TodoWrite',
  web_fetch: 'WebFetch',
  web_search: 'WebSearch',
};

// Eventos de Claude Code que no existen en MCode. Se descartan mas abajo.
const UNSUPPORTED_EVENTS = new Set(['PostToolUseFailure', 'PreCompactRecovery']);

function normalizeToolName(data) {
  const tn = typeof data.tool_name === 'string' ? data.tool_name : '';
  if (!tn) return;

  // MCode enruta todas las herramientas MCP por 'mcp_invoke'; el nombre real
  // (mcp__server__tool) viaja dentro de tool_input.
  if (tn === 'mcp_invoke') {
    const input = data.tool_input;
    const inner =
      input && typeof input === 'object' && typeof input.tool_name === 'string'
        ? input.tool_name
        : '';
    data.tool_name = inner || 'mcp__unknown__unknown';
    return;
  }

  if (TOOL_MAP[tn]) data.tool_name = TOOL_MAP[tn];
}

function main() {
  let raw = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', chunk => {
    raw += chunk;
  });
  process.stdin.on('end', () => {
    const text = raw.trim();
    if (!text) {
      process.stdout.write(raw);
      return;
    }

    let data;
    try {
      data = JSON.parse(text);
    } catch {
      // Payload no-JSON: se reenvia tal cual para que el script de ECC lo trape.
      process.stdout.write(raw);
      return;
    }

    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      process.stdout.write(raw);
      return;
    }

    const event = typeof data.hook_event_name === 'string' ? data.hook_event_name : '';
    if (UNSUPPORTED_EVENTS.has(event)) {
      process.stdout.write(raw);
      return;
    }

    normalizeToolName(data);

    // Claude expone 'transcript_path'; MCode no. Se deja una pista en su lugar
    // para que los scripts que lo consulten no fallen con undefined.
    if (!data.transcript_path && typeof data.session_id === 'string') {
      data.transcript_path = '';
    }

    process.stdout.write(JSON.stringify(data));
  });
}

main();
