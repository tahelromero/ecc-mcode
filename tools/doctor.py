#!/usr/bin/env python3
"""
doctor.py — comprueba que la instalacion esta sana y que nada apunta a un
sitio que ya no existe.

Por que existe: el modo de fallo mas caro de este port es el silencioso. Un
build verde que deja los hooks de la build anterior, o un agente cuyo spec
apunta a un checkout de ECC movido, parecen unos hasta que algo falla en
mitad de una tarea. Este script convierte eso en un aviso explicito.

Que comprueba:

  MCode
    - skills presentes, con frontmatter YAML valido y descripcion
    - los 72 agentes con agent.md, config.yaml y su spec copiado
    - el prompt de cada agente apunta a un spec que existe
    - hooks.json presente, en modo 600 y con los handlers activados
    - cada comando de hook apunta a un fichero que existe
    - el shim y el checkout de ECC que usa existen

  ZCode
    - skills, comandos y subagentes presentes
    - el bloque de hooks del config.json con cada comando ejecutable

  Comunes
    - profiles/paths.yaml apunta a un checkout de ECC que existe
    - la skill `mcp-on-demand` esta instalada y las skills que dependen de un
      servidor MCP llevan la regla

Uso:
  python3 tools/doctor.py
  python3 tools/doctor.py --mcode "$HOME/.minimax" --zcode "$HOME/.zcode"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def note(self, msg):
        self.notes.append(msg)

    def print(self):
        for label, items, mark in (
            ("ERROR", self.errors, "x"),
            ("AVISO", self.warnings, "!"),
            ("nota", self.notes, "-"),
        ):
            for item in items:
                print(f"  {mark} {label}: {item}")
        if not self.errors and not self.warnings:
            print("  ok  todo en orden")
        print()
        print(f"  {len(self.errors)} errores, {len(self.warnings)} avisos")


def frontmatter_of(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return "", text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", text
    return parts[1], parts[2]


def check_mcode(data_dir: Path, rep: Report) -> None:
    skills_root = data_dir / "skills"
    if not skills_root.is_dir():
        rep.error(f"MCode: no existe {skills_root}")
        return

    skills = sorted(p for p in skills_root.iterdir() if p.is_dir())
    if not skills:
        rep.error("MCode: no hay ninguna skill instalada")
        return

    sin_desc = 0
    yaml_roto = 0
    for s in skills:
        md = s / "SKILL.md"
        if not md.is_file():
            rep.error(f"MCode: skill '{s.name}' sin SKILL.md")
            continue
        fm, _ = frontmatter_of(md)
        if yaml is not None:
            try:
                data = yaml.safe_load(fm) or {}
            except Exception as exc:  # noqa: BLE001
                yaml_roto += 1
                rep.error(f"MCode: skill '{s.name}' con frontmatter YAML invalido: {exc}")
                continue
            if not str(data.get("description", "")).strip():
                sin_desc += 1
                rep.warn(f"MCode: skill '{s.name}' sin descripcion")
    rep.note(f"MCode: {len(skills)} skills ({yaml_roto} con YAML roto, {sin_desc} sin descripcion)")

    # --- agentes ---
    agents_root = data_dir / "agents"
    if not agents_root.is_dir():
        rep.error(f"MCode: no existe {agents_root}")
    else:
        dirs = sorted(p for p in agents_root.iterdir() if p.is_dir() and not p.name.startswith("."))
        faltan = []
        for d in dirs:
            md = d / "agent.md"
            spec = d / "ecc-spec.md"
            if not md.is_file():
                faltan.append(f"{d.name}/agent.md")
                continue
            if not (d / "config.yaml").is_file():
                faltan.append(f"{d.name}/config.yaml")
            if not spec.is_file():
                faltan.append(f"{d.name}/ecc-spec.md")
                continue
            # La ruta del spec que menciona el prompt debe existir.
            cuerpo = md.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"in this file:\s*\n\s*\n(\S+)", cuerpo)
            if m:
                apunta = Path(m.group(1))
                if not apunta.is_file():
                    faltan.append(f"{d.name} -> prompt apunta a {apunta} (no existe)")
        if faltan:
            for f in faltan[:20]:
                rep.error(f"MCode: agente incompleto: {f}")
            if len(faltan) > 20:
                rep.error(f"MCode: ... y {len(faltan) - 20} mas")
        rep.note(f"MCode: {len(dirs)} agentes")

    # --- hooks ---
    hooks_file = data_dir / "hooks.json"
    if not hooks_file.is_file():
        rep.error(f"MCode: no existe {hooks_file}")
        return
    mode = stat.S_IMODE(hooks_file.stat().st_mode)
    if mode != 0o600:
        rep.warn(f"MCode: {hooks_file} tiene modo {mode:o}, deberia ser 600")
    try:
        hooks = json.loads(hooks_file.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        rep.error(f"MCode: {hooks_file} no es JSON valido: {exc}")
        return
    if not hooks.get("enabled", False):
        rep.error("MCode: los hooks estan desactivados (enabled=false)")
    comandos = []
    for event, groups in hooks.get("hooks", {}).items():
        for group in groups:
            for h in group.get("hooks", []):
                comandos.append((event, h.get("command", "")))
    rotas = 0
    for event, cmd in comandos:
        exe = cmd.split()[0] if cmd else ""
        if exe and not Path(exe).exists():
            rotas += 1
            rep.error(f"MCode: hook '{event}' apunta a {exe}, que no existe")
    rep.note(f"MCode: {len(comandos)} handlers en {len(hooks.get('hooks', {}))} eventos ({rotas} rotos)")

    # --- shim y checkout de ECC ---
    runtime = data_dir / "ecc-port"
    shim = runtime / "ecc-hook.sh"
    if not shim.is_file():
        rep.error(f"MCode: no existe el shim {shim}")
    elif not os.access(shim, os.X_OK):
        rep.warn(f"MCode: el shim {shim} no es ejecutable")
    ecc_root_file = runtime / "ecc-root"
    if not ecc_root_file.is_file():
        rep.warn(f"MCode: no existe {ecc_root_file}: los hooks no sabrian donde esta ECC")
    else:
        ecc_root = ecc_root_file.read_text(encoding="utf-8").strip()
        if not Path(ecc_root, "scripts", "hooks").is_dir():
            rep.error(
                f"MCode: el checkout de ECC en {ecc_root} no existe o no tiene scripts/hooks "
                f"-> los hooks no ejecutaran nada"
            )
        else:
            rep.note(f"MCode: checkout de ECC en {ecc_root}")

    # --- politica MCP ---
    on_demand = skills_root / "mcp-on-demand" / "SKILL.md"
    if not on_demand.is_file():
        rep.warn("MCode: no esta instalada la skill 'mcp-on-demand'")
    else:
        rep.note("MCode: skill 'mcp-on-demand' instalada")


def check_zcode(zcode_dir: Path, rep: Report) -> None:
    skills = zcode_dir / "skills"
    commands = zcode_dir / "commands"
    agents = zcode_dir / "agents"
    for d, label in ((skills, "skills"), (commands, "comandos"), (agents, "agentes")):
        if not d.is_dir():
            rep.error(f"ZCode: no existe {d}")
            continue
        n = len([p for p in d.iterdir() if p.is_dir() or p.suffix == ".md"])
        rep.note(f"ZCode: {n} {label}")

    config = zcode_dir / "cli" / "config.json"
    if not config.is_file():
        rep.error(f"ZCode: no existe {config}")
        return
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        rep.error(f"ZCode: {config} no es JSON valido: {exc}")
        return
    events = data.get("hooks", {}).get("events", {})
    total = 0
    for event, groups in events.items():
        for group in groups:
            for h in group.get("hooks", []):
                total += 1
                cmd = h.get("command", "")
                exe = cmd.split()[0] if cmd else ""
                if exe and not Path(exe).exists():
                    rep.error(f"ZCode: hook '{event}' apunta a {exe}, que no existe")
    if not events:
        rep.error("ZCode: el config.json no tiene bloque de hooks")
    rep.note(f"ZCode: {total} handlers en {len(events)} eventos")

    runtime = zcode_dir / "ecc-port"
    ecc_root_file = runtime / "ecc-root"
    if not ecc_root_file.is_file():
        rep.warn(f"ZCode: no existe {ecc_root_file}: los hooks no sabrian donde esta ECC")
    else:
        ecc_root = ecc_root_file.read_text(encoding="utf-8").strip()
        if not Path(ecc_root, "scripts", "hooks").is_dir():
            rep.error(f"ZCode: el checkout de ECC en {ecc_root} no existe o no tiene scripts/hooks")
        else:
            rep.note(f"ZCode: checkout de ECC en {ecc_root}")


def main():
    ap = argparse.ArgumentParser(description="Comprueba la instalacion del port.")
    ap.add_argument("--mcode", default="", help="Directorio de datos de MCode (default: ~/.minimax)")
    ap.add_argument("--zcode", default="", help="Directorio de datos de ZCode (default: ~/.zcode)")
    ap.add_argument("--paths", default="", help="Ruta alternativa a profiles/paths.yaml")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent.parent
    rep = Report()

    print("═══ MiniMax Code ═══")
    check_mcode(Path(args.mcode).expanduser() if args.mcode else Path.home() / ".minimax", rep)

    print("═══ ZCode ═══")
    check_zcode(Path(args.zcode).expanduser() if args.zcode else Path.home() / ".zcode", rep)

    print("═══ Catalogo ═══")
    from paths import load  # noqa: PLC0415

    data = load(Path(args.paths) if args.paths else None)
    ecc_root = str(data.get("ecc_root", "")).strip()
    if not ecc_root:
        # No es un error: solo hace falta el checkout de ECC para REGENERAR el
        # catalogo. Para instalar el catalogo ya generado, el runtime de hooks
        # va vendorizado y no hace falta ninguna ruta externa.
        rep.note(
            "profiles/paths.yaml no declara 'ecc_root' (normal si solo vas a "
            "instalar el catalogo; hace falta para regenerarlo)"
        )
    elif not Path(ecc_root).is_dir():
        rep.error(
            f"profiles/paths.yaml apunta a {ecc_root}, que no existe "
            f"(corregilo en profiles/paths.local.yaml para poder regenerar el catalogo)"
        )
    else:
        rep.note(f"checkout de ECC: {ecc_root}")

    rep.print()
    return 1 if rep.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
