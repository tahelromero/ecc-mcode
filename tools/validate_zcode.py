#!/usr/bin/env python3
"""
validate_zcode.py — valida el artefacto de ZCode contra las reglas reales del
runtime (verificadas contra los plugins oficiales `skill-creator` y
`zcode-guide` que ZCode trae instalados, y contra el binario de la app).

No existe un linter de skills de ZCode equivalente al `lint-skill.js` de
MiniMax Code, asi que este script aplica las reglas del runtime:

  Skills (~/.zcode/skills/<n>/SKILL.md)
    - el directorio y `name` coinciden
    - `name` en kebab-case, de 1 a 64 caracteres
    - `description` presente, no vacia y de 1024 caracteres como maximo
      (por encima, el runtime descarta la skill)
    - el disparador cabe en los ~250 caracteres que el runtime presenta
      al modelo (aviso, no error)
    - frontmatter YAML valido y con las claves que el runtime reconoce

  Comandos (~/.zcode/commands/<n>.md)
    - el nombre del archivo cumple `^[a-z0-9][a-z0-9_:-]{0,63}$`; en otro
      caso el comando se descarta
    - `description` o cuerpo no vacio
    - frontmatter plano (el parser ignora las claves indentadas)
    - sin shell dinamico (ZCode lo rechaza)

  Subagentes (~/.zcode/agents/<n>.md)
    - `name` y `description` obligatorios
    - `model` con formato <providerId>/<modelId>
    - `color` dentro del conjunto valido
    - cuerpo (prompt del sistema) no vacio

  Hooks (bloque `hooks` de ~/.zcode/cli/config.json)
    - `hooks.enabled: true` (si no, no se ejecuta ninguno)
    - solo los siete eventos soportados
    - campos coherentes con el `type` del handler
    - timeout entre 1 y 10 segundos

Uso:
  python3 tools/validate_zcode.py --root dist/zcode [--hooks dist/zcode/hooks-config.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("ERROR: este validador necesita PyYAML (pip install pyyaml)", file=sys.stderr)
    raise SystemExit(2)

SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
COMMAND_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_:-]{0,63}$")
MODEL_RE = re.compile(r"^[^/\s]+/\S+$")

MAX_DESC_CHARS = 1024
TRIGGER_WINDOW = 250
MAX_BODY_LINES = 500

SKILL_FM_KEYS = {"name", "description", "when_to_use", "license", "metadata"}
COMMAND_FM_KEYS = {
    "description",
    "argument-hint",
    "allowed-tools",
    "model",
    "skills",
    "disable-noninteractive",
}
AGENT_FM_KEYS = {
    "name",
    "description",
    "model",
    "thoughtLevel",
    "tools",
    "disallowedTools",
    "skills",
    "color",
    "permissionMode",
    "maxTurns",
    "background",
    "injectAgentsMd",
    "mcpServers",
}

VALID_COLORS = {
    "red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan",
}

ZCODE_EVENTS = {
    "SessionStart",
    "UserPromptSubmit",
    "PreToolUse",
    "PermissionRequest",
    "PostToolUse",
    "PostToolUseFailure",
    "Stop",
}

COMMAND_HOOK_FIELDS = {"type", "command", "shell", "timeout", "timeoutMs", "statusMessage"}
PROCESS_HOOK_FIELDS = {"type", "command", "args", "timeoutMs", "statusMessage"}

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")

DYNAMIC_SHELL_RE = re.compile(r"^```!|(?<![A-Za-z0-9_!])!`[^`]+`", re.MULTILINE)

# Palabras que delatan un disparador en el texto de la descripcion.
TRIGGER_WORDS = re.compile(
    r"\b(use|when|trigger|invoke|activate|load|apply|read|must be used|"
    r"whenever|for)\b",
    re.IGNORECASE,
)


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)


def split_frontmatter(text: str):
    """Devuelve (yaml_text, fm_lineas, cuerpo, tiene_frontmatter)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return "", [], lines, False
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), lines[1:i], lines[i + 1:], True
    return "", [], lines, False


def parse_fm(fm_text: str):
    try:
        data = yaml.safe_load(fm_text)
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, "el frontmatter no es un mapa"
    return data, None


def check_skills(root: Path, rep: Report):
    count = 0
    for skill_md in sorted(root.glob("*/SKILL.md")):
        count += 1
        name = skill_md.parent.name
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        fm_text, fm_lines, body_lines, has_fm = split_frontmatter(text)

        if not has_fm:
            rep.error(f"skill/{name}: sin frontmatter (no se activaria nunca)")
            continue

        data, err = parse_fm(fm_text)
        if err:
            rep.error(f"skill/{name}: frontmatter invalido ({err})")
            continue

        for key in data:
            if key not in SKILL_FM_KEYS:
                rep.warn(f"skill/{name}: clave de frontmatter no reconocida por ZCode: {key}")

        fname = data.get("name")
        if not fname:
            rep.error(f"skill/{name}: falta `name`")
        elif fname != name:
            rep.error(f"skill/{name}: `name` ({fname}) no coincide con el directorio")
        elif not SKILL_NAME_RE.match(str(fname)):
            rep.error(f"skill/{name}: `name` no es kebab-case valido")

        desc = data.get("description")
        if not desc or not str(desc).strip():
            rep.error(f"skill/{name}: falta `description` (la skill no se activaria nunca)")
        else:
            desc = str(desc)
            if len(desc) > MAX_DESC_CHARS:
                rep.error(f"skill/{name}: `description` de {len(desc)} caracteres (max {MAX_DESC_CHARS})")
            window = desc[:TRIGGER_WINDOW]
            # En descripciones con ideogramas el disparador va en otro idioma:
            # el detector en ingles daria un falso positivo.
            if not CJK_RE.search(desc) and not TRIGGER_WORDS.search(window):
                rep.warn(f"skill/{name}: no hay senal de disparo en los primeros {TRIGGER_WINDOW} caracteres")

        if len(body_lines) > MAX_BODY_LINES:
            rep.warn(f"skill/{name}: cuerpo de {len(body_lines)} lineas (objetivo: <= {MAX_BODY_LINES})")

    return count


def check_commands(root: Path, rep: Report):
    count = 0
    for cmd in sorted(root.glob("*.md")):
        count += 1
        name = cmd.stem
        if not COMMAND_NAME_RE.match(name):
            rep.error(f"command/{name}: nombre de archivo invalido (se descarta)")
        text = cmd.read_text(encoding="utf-8", errors="replace")
        fm_text, fm_lines, body_lines, has_fm = split_frontmatter(text)

        data = {}
        if has_fm:
            parsed, err = parse_fm(fm_text)
            if err:
                rep.error(f"command/{name}: frontmatter invalido ({err})")
            else:
                data = parsed
                for key in data:
                    if key not in COMMAND_FM_KEYS:
                        rep.warn(f"command/{name}: clave no reconocida por ZCode: {key}")

        body = "\n".join(body_lines).strip()
        if not data.get("description") and not body:
            rep.error(f"command/{name}: sin descripcion y sin cuerpo (se descarta)")

        if DYNAMIC_SHELL_RE.search(body):
            rep.error(f"command/{name}: contiene shell dinamico (ZCode lo rechaza)")

    return count


def check_agents(root: Path, rep: Report):
    count = 0
    for agent in sorted(root.glob("*.md")):
        count += 1
        name = agent.stem
        text = agent.read_text(encoding="utf-8", errors="replace")
        fm_text, fm_lines, body_lines, has_fm = split_frontmatter(text)

        if not has_fm:
            rep.error(f"agent/{name}: sin frontmatter (se descarta)")
            continue

        data, err = parse_fm(fm_text)
        if err:
            rep.error(f"agent/{name}: frontmatter invalido ({err})")
            continue

        for key in data:
            if key not in AGENT_FM_KEYS:
                rep.warn(f"agent/{name}: clave no reconocida por ZCode: {key}")

        if not data.get("name"):
            rep.error(f"agent/{name}: falta `name`")
        elif str(data["name"]) != name:
            rep.error(f"agent/{name}: `name` ({data['name']}) no coincide con el archivo")

        if not data.get("description") or not str(data["description"]).strip():
            rep.error(f"agent/{name}: falta `description`")

        model = data.get("model")
        if model and not MODEL_RE.match(str(model)):
            rep.error(f"agent/{name}: `model` ({model}) no tiene el formato provider/model")

        color = data.get("color")
        if color and str(color).lower() not in VALID_COLORS:
            rep.error(f"agent/{name}: `color` ({color}) no es valido")

        if not "\n".join(body_lines).strip():
            rep.error(f"agent/{name}: cuerpo vacio (el prompt del sistema se quedaria vacio)")

    return count


def check_hooks(path: Path, rep: Report, require_resolved: bool = False):
    if not path.is_file():
        rep.error(f"hooks: no existe {path}")
        return 0

    raw = path.read_text(encoding="utf-8")
    if "__ZCODE_HOOK_SHIM__" in raw:
        msg = "hooks: el shim no se ha resuelto (queda el token __ZCODE_HOOK_SHIM__)"
        if require_resolved:
            rep.error(msg)
        else:
            rep.warn(msg + "; se resuelve al instalar")

    try:
        data = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        rep.error(f"hooks: JSON invalido ({exc})")
        return 0

    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        rep.error("hooks: falta el objeto `hooks`")
        return 0

    if hooks.get("enabled") is not True:
        rep.error("hooks: `hooks.enabled` no es true (los hooks de configuracion no se ejecutan)")

    events = hooks.get("events")
    if not isinstance(events, dict):
        rep.error("hooks: falta `hooks.events`")
        return 0

    total = 0
    for event, groups in events.items():
        if event not in ZCODE_EVENTS:
            rep.error(f"hooks: evento no soportado por ZCode: {event}")
            continue
        for group in groups:
            matcher = group.get("matcher")
            if matcher is not None:
                try:
                    re.compile(matcher)
                except re.error as exc:
                    rep.error(f"hooks/{event}: matcher invalido ({matcher}): {exc}")
            for handler in group.get("hooks", []):
                total += 1
                htype = handler.get("type")
                allowed = COMMAND_HOOK_FIELDS if htype == "command" else PROCESS_HOOK_FIELDS
                extra = set(handler) - allowed
                if extra:
                    rep.error(
                        f"hooks/{event}: campos {sorted(extra)} no validos para type={htype}"
                    )
                if not handler.get("command"):
                    rep.error(f"hooks/{event}: handler sin `command`")
                t = handler.get("timeout")
                if t is not None and not (1 <= int(t) <= 10):
                    rep.error(f"hooks/{event}: timeout {t}s fuera del rango 1-10")
    return total


def main():
    ap = argparse.ArgumentParser(description="Valida el artefacto de ZCode.")
    ap.add_argument("--root", required=True, help="Directorio con skills/, commands/ y agents/")
    ap.add_argument("--hooks", default="", help="Ruta del hooks-config.json")
    ap.add_argument(
        "--require-resolved",
        action="store_true",
        help="exigir que el shim ya tenga la ruta resuelta (arbol instalado)",
    )
    ap.add_argument("--report", default="", help="Archivo JSON con el informe")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    rep = Report()

    skills = check_skills(root / "skills", rep)
    commands = check_commands(root / "commands", rep)
    agents = check_agents(root / "agents", rep)
    hooks_path = Path(args.hooks) if args.hooks else root / "hooks-config.json"
    hooks = check_hooks(hooks_path, rep, args.require_resolved)

    print(f"Skills   : {skills}")
    print(f"Comandos : {commands}")
    print(f"Agentes  : {agents}")
    print(f"Hooks    : {hooks}")
    print(f"Errores  : {len(rep.errors)}")
    print(f"Avisos   : {len(rep.warnings)}")

    for e in rep.errors[:40]:
        print(f"  ERROR {e}")
    if len(rep.errors) > 40:
        print(f"  ... y {len(rep.errors) - 40} errores mas")
    for w in rep.warnings[:20]:
        print(f"  aviso {w}")
    if len(rep.warnings) > 20:
        print(f"  ... y {len(rep.warnings) - 20} avisos mas")

    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps(
                {
                    "skills": skills,
                    "commands": commands,
                    "agents": agents,
                    "hooks": hooks,
                    "errors": rep.errors,
                    "warnings": rep.warnings,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    return 1 if rep.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
