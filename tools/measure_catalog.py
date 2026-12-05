#!/usr/bin/env python3
"""
measure_catalog.py — mide el coste por turno del bloque <available_skills>.

MiniMax Code inyecta en cada turno el nombre y la descripcion de cada skill
visible. El cuerpo de la skill (SKILL.md) no se carga hasta activarla, asi que
la descripcion es la unica parte del catalogo que se paga en cada turno.

Este script calcula el coste de ese bloque para una raiz de skills:

  - numero de skills
  - caracteres de descripcion (suma)
  - tokens estimados (chars / 3.7, misma aproximacion que usa el compresor)

Uso:
  python3 tools/measure_catalog.py --skills <raiz> [--compare <raiz2>]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

CHARS_PER_TOKEN = 3.7

NAME_RE = re.compile(r"^name:\s*(.+)$", re.MULTILINE)
DESC_RE = re.compile(r"^description:\s*(.*)$", re.MULTILINE)


def frontmatter(text: str) -> str:
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    return text[3:end] if end > 0 else ""


def description_of(text: str) -> str:
    fm = frontmatter(text)
    m = DESC_RE.search(fm)
    if not m:
        return ""
    value = m.group(1).strip()
    if value in ("|", ">", "|-", ">-"):
        lines = fm.split("\n")
        idx = fm[: m.start()].count("\n") + 1
        block = []
        for line in lines[idx + 1 :]:
            if line.startswith((" ", "\t")) or not line.strip():
                block.append(line.strip())
            else:
                break
        return " ".join(x for x in block if x)
    return value.strip().strip("\"'")


def catalog(root: Path) -> dict:
    skills = []
    for path in sorted(root.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        fm = frontmatter(text)
        nm = NAME_RE.search(fm)
        name = nm.group(1).strip().strip("\"'") if nm else path.parent.name
        desc = description_of(text)
        skills.append((name, desc))
    desc_chars = sum(len(d) for _, d in skills)
    name_chars = sum(len(n) for n, _ in skills)
    longest = sorted(skills, key=lambda s: len(s[1]), reverse=True)[:5]
    return {
        "root": str(root),
        "count": len(skills),
        "name_chars": name_chars,
        "desc_chars": desc_chars,
        "total_chars": name_chars + desc_chars,
        "tokens": int((name_chars + desc_chars) / CHARS_PER_TOKEN),
        "longest": longest,
    }


def report(data: dict, label: str) -> None:
    print(f"[{label}] {data['root']}")
    print(f"  skills        : {data['count']}")
    print(f"  chars nombre  : {data['name_chars']:,}")
    print(f"  chars descr.  : {data['desc_chars']:,}")
    print(f"  tokens est.   : {data['tokens']:,}")
    longest = ", ".join(f"{n}={len(d)}" for n, d in data["longest"])
    print(f"  desc mas largas: {longest}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", required=True)
    ap.add_argument("--compare", default="")
    args = ap.parse_args()

    main_data = catalog(Path(args.skills))
    report(main_data, "actual")

    if args.compare:
        other = catalog(Path(args.compare))
        report(other, "comparacion")
        delta = other["tokens"] - main_data["tokens"]
        print(f"\n  diferencia de tokens: {delta:+,}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
