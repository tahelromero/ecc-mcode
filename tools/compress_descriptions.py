#!/usr/bin/env python3
"""
compress_descriptions.py — acorta las descripciones de las skills.

El bloque <available_skills> que MCode inyecta en cada turno lleva, para cada
skill visible, el nombre y la descripcion. El cuerpo de la skill no se carga
hasta activarla, asi que la descripcion es el unico parte del catalogo que
paga un coste fijo en cada sesion.

La compresion es deterministica y conservadora: conserva la primera frase
(que es) y la primera frase con senal de disparo (cuando), y descarta el
resto de la prosa. No se reescribe el significado, solo se recorta.

  antes: "Expert code review specialist. Proactively reviews code for quality,
          security, and maintainability. Use immediately after writing or
          modifying code. MUST BE USED for all code changes."
  ahora: "Expert code review specialist. Proactively reviews code for quality,
          security, and maintainability. Use immediately after writing or
          modifying code."

Uso:
  python3 tools/compress_descriptions.py --skills <raiz> --profile profiles/daily.yaml
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yamlout import parse_frontmatter, replace_key, scalar, split_frontmatter  # noqa: E402

# Regla EXACTA del linter de MiniMax Code (lint-skill.js). Una descripcion
# solo es valida si contiene una de estas señales o un fragmento entrecomillado.
LINT_TRIGGER = re.compile(r"\b(when|trigger|use this|load this)\b", re.IGNORECASE)

# Candidatos a frase de disparo: mas amplio que el linter, para no perder la
# senal semantica ("Use for ...", "Use after ...", "Invoke ...").
BROAD_TRIGGER = re.compile(
    r"\b(use (?:when|for|to|this|after|before|during|if|on|proactively)|"
    r"when (?:you|the user|a |an |the )|trigger|activate|invoke|apply|load this)\b",
    re.IGNORECASE,
)

MAX_CHARS = 220


def set_max_chars(value: int) -> None:
    """Ajusta el tope global de caracteres por descripcion."""
    global MAX_CHARS
    MAX_CHARS = value


# Conectores y articulos que, al final de una frase, la dejan colgando
# ("... or checking responsive layout and."). Se retiran al recortar.
DANGLING = re.compile(
    r"\b(?:and|or|but|with|for|to|of|in|on|by|as|at|from|that|which|the|a|an|is|are|"
    r"was|were|plus|including|via|using|when|while|if|than|then|so|into|over|under|per|"
    r"such|its|their|your|our|this|these|those|it|they)\s*$",
    re.IGNORECASE,
)


def trim_dangling(text: str) -> str:
    """Quita conectores y articulos finales que dejan la frase incompleta."""
    prev = None
    while prev != text:
        prev = text
        text = DANGLING.sub("", text).rstrip()
    return text


def cut_at_clause(text: str, limit: int) -> str | None:
    """Corta en la ultima frontera de clausula razonable dentro del limite."""
    window = text[:limit]
    idx = max(window.rfind(", "), window.rfind("; "), window.rfind(": "))
    if idx > limit * 0.6:
        return window[:idx].rstrip(" ,;:")
    return None



def split_sentences(text: str) -> list[str]:
    # No parte dentro de un fragmento de codigo entre acentos graves.
    parts = re.split(r"(?<=[\.\!\?])\s+(?![^`]*`)", text)
    return [p.strip() for p in parts if p.strip()]


def truncate(text: str, limit: int) -> str:
    """Recorta por frontera de clausula o, en su defecto, por palabra."""
    if len(text) <= limit:
        return text
    cut = cut_at_clause(text, limit)
    if cut is None:
        cut = text[:limit]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
    cut = trim_dangling(cut).rstrip(" ,;:.-")
    return cut + "." if cut else ""


def lint_valid(text: str) -> bool:
    """True si el linter de MiniMax Code aceptaria esta descripcion."""
    return bool(LINT_TRIGGER.search(text)) or '"' in text or "'" in text


def make_lint_valid(sentence: str) -> str:
    """Reescribe una frase de disparo para que la acepte el linter.

    "Use for X" no cuenta como disparador para lint-skill.js, pero su
    significado si importa. Se reformula sin perder la enumeracion de
    casos: "Use this skill when: X".
    """
    if lint_valid(sentence):
        return sentence
    m = re.match(
        r"^(use|invoke|apply|activate)\s+(?:for|to|after|before|during|if|on)\s+(.*)$",
        sentence,
        re.IGNORECASE,
    )
    if m:
        return f"Use this skill when: {m.group(2)}"
    return f"Use this skill when: {sentence}"


def compress(text: str, name: str) -> str:
    """Conserva que es (primera frase) y cuando se activa (frase de disparo).

    La frase de disparo tiene prioridad: si no caben las dos, la primera se
    recorta. Perder el "cuando" degrada el matching de la skill, que es
    justamente lo que este recorte no puede costar.
    """
    text = text.strip()
    if len(text) <= MAX_CHARS:
        return text

    sentences = split_sentences(text)
    if not sentences:
        return text

    first = sentences[0]
    trigger = next((s for s in sentences[1:] if BROAD_TRIGGER.search(s)), None)

    if trigger is None:
        if BROAD_TRIGGER.search(first):
            # La primera frase ya es la de disparo: se conserva ella.
            return truncate(make_lint_valid(first), MAX_CHARS)
        trigger = f"Use when working on {name.replace('-', ' ')}."

    trigger = make_lint_valid(trigger)

    joined = f"{first} {trigger}"
    if len(joined) <= MAX_CHARS:
        return joined

    budget = MAX_CHARS - len(trigger) - 1
    if budget < 40:
        # La frase de disparo no deja sitio para la primera: se queda solo.
        return truncate(trigger, MAX_CHARS)
    return f"{truncate(first, budget)} {trigger}"


def read_description(text: str):
    """Devuelve el valor de `description` y las lineas donde vive.

    Se interpreta el frontmatter con un parser YAML real: recortar el texto a
    mano arrastra los escapes del original (`\"just do it\"`) al valor leido y
    luego invalidan el fichero al reescribirlo.
    """
    fm_lines, body_lines = split_frontmatter(text)
    if not fm_lines:
        return None
    data = parse_frontmatter(fm_lines)
    if "description" not in data:
        return None
    value = data["description"]
    if not isinstance(value, str):
        value = str(value)
    return value, fm_lines, body_lines


def write_description(fm_lines, body_lines, value: str):
    """Reescribe `description` con un escalar YAML siempre valido."""
    fm_lines = replace_key(fm_lines, "description", scalar(value))
    return "---\n" + "\n".join(fm_lines) + "\n---\n\n" + "\n".join(body_lines).strip() + "\n"



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", required=True)
    ap.add_argument("--profile", default="", help="YAML con las skills a comprimir")
    ap.add_argument(
        "--max-chars",
        type=int,
        default=MAX_CHARS,
        help="tope de caracteres por descripcion (defecto: %d)" % MAX_CHARS,
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    set_max_chars(args.max_chars)

    root = Path(args.skills)
    names = None
    if args.profile:
        # El perfil se escribe como "  - nombre"; el indice 4 es el final del
        # prefijo "  - ". Aplicar strip() antes dejaria "- nombre" y cortaria
        # los cuatro primeros caracteres del nombre.
        names = [
            l[4:].strip()
            for l in Path(args.profile).read_text(encoding="utf-8").split("\n")
            if l.startswith("  - ")
        ]
    if names is None:
        names = [p.name for p in root.iterdir() if (p / "SKILL.md").is_file()]

    before = after = 0
    changed = 0
    samples = []

    for name in names:
        path = root / name / "SKILL.md"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        parsed = read_description(text)
        if not parsed:
            continue
        value, fm_lines, body_lines = parsed
        new = compress(value, name)
        before += len(value)
        after += len(new)
        if new != value:
            changed += 1
            if len(samples) < 8:
                samples.append((name, value, new))
            if not args.dry_run:
                path.write_text(
                    write_description(fm_lines, body_lines, new), encoding="utf-8"
                )

    print(f"skills procesadas : {len(names)}")
    print(f"descripciones acortadas: {changed}")
    print(f"caracteres antes  : {before}")
    print(f"caracteres despues: {after}")
    print(f"ahorro            : {before - after} chars (~{int((before-after)/3.7)} tokens por turno)")
    if samples:
        print("\n--- muestras ---")
        for name, old, new in samples:
            print(f"\n[{name}]\n  antes: {old}\n  ahora: {new}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
