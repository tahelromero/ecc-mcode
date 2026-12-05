#!/usr/bin/env python3
"""
yamlout.py — escritura segura de escalares YAML.

Un valor con comillas dobles dentro no puede meterse tal cual en un escalar
doblemente citado: hay que escaparlo. Y un escape mal hecho (por ejemplo
`\\'` dentro de comillas dobles) es directamente YAML invalido y hace que el
parser del runtime rechace el fichero entero.

Para evitar esa clase de problemas, aqui todo escalar se emite con comillas
SIMPLES y las comillas simples internas se duplican. Es la forma mas robusta
en YAML: no necesita escapes y admite cualquier texto de una linea.

Ademas, al leer, se usa un parser YAML de verdad (PyYAML) en lugar de recortar
el texto a mano, de modo que los escapes del original se interpretan bien y no
se arrastran al valor leido.
"""

from __future__ import annotations

import re

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_-][A-Za-z0-9_-]*)\s*:\s*(.*)$")
BLOCK_SCALARS = {"|", ">", "|-", ">-", "|+", ">+"}


def split_frontmatter(text: str):
    """Devuelve (lineas_frontmatter, lineas_cuerpo)."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return [], lines
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], lines[i + 1:]
    return [], lines


def parse_frontmatter(fm_lines) -> dict:
    """Interpreta el frontmatter con un parser YAML real (si esta disponible)."""
    if yaml is None:
        return {}
    raw = "\n".join(fm_lines)
    try:
        data = yaml.safe_load(raw)
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def scalar(value: str) -> str:
    """Emite un escalar YAML valido para `value`."""
    text = " ".join(str(value).split())
    if "\n" in str(value):
        # Bloque literal: el valor ya trae sus saltos de linea.
        body = "\n".join("  " + line for line in str(value).rstrip("\n").split("\n"))
        return "|\n" + body
    return "'" + text.replace("'", "''") + "'"


def key_of(line: str):
    m = TOP_LEVEL_KEY.match(line)
    return m.group(1) if m else None


def value_of(line: str) -> str:
    m = TOP_LEVEL_KEY.match(line)
    return m.group(2).strip() if m else ""


def is_block_scalar(value: str) -> bool:
    return value in BLOCK_SCALARS


def replace_key(lines, key: str, rendered: str):
    """Sustituye la clave `key` del frontmatter por el escalar `rendered`.

    Si la clave no existe, no hace nada. Si el valor original era un escalar de
    bloque, se consume el bloque entero para no dejar contenido huerfano.

    OJO: la linea original NO debe conservarse. Si se deja, el frontmatter
    acaba con la clave duplicada y en YAML gana la ultima, de modo que el
    valor recien escrito se pierde.
    """
    out = []
    i = 0
    replaced = False
    while i < len(lines):
        line = lines[i]
        if not replaced and key_of(line) == key:
            out.append(f"{key}: {rendered}")
            replaced = True
            if is_block_scalar(value_of(line)):
                j = i + 1
                while j < len(lines) and (
                    lines[j].startswith((" ", "\t")) or not lines[j].strip()
                ):
                    j += 1
                i = j
                continue
            i += 1
            continue
        out.append(line)
        i += 1
    return out
