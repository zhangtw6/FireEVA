"""Identifier, string, HTML and lookup helpers. No Qt dependency."""

from __future__ import annotations

import html
import re
import uuid

from .definitions import C_NAMES, F_NAMES, STATE_NAMES


def new_uid():
    """Create a stable internal UUID for a project entity."""
    return str(uuid.uuid4())


def natural_id(value):
    return tuple(int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", str(value)))


def esc(s):
    return html.escape(str(s)).replace("\n", "<br>")


def format_code(code):
    if code in STATE_NAMES or code in F_NAMES or code in C_NAMES:
        a, b = code.split("_", 1)
        return f"{a}<sub><b>{b}</b></sub>"
    return html.escape(str(code))


def method_key(method):
    return (method or "Unspecified").strip().casefold() or "unspecified"


def method_display_name(method, abbreviation=""):
    """Display an explicitly entered abbreviation, otherwise the full method name.
    No implicit acronym dictionary and no arbitrary text truncation are used.
    Method identity always comes from the full name (method_key), never the alias.
    """
    return str(abbreviation or "").strip() or str(method or "").strip() or "Unspecified"


def full_identifier(row):
    return str(row.get("full_id") or "").strip()


def short_identifier(row):
    return str(row.get("short_id") or "").strip()


def display_identifier(row, missing="Untitled"):
    return row.get("citation") or full_identifier(row) or missing


def order_identifier(row):
    # Preserve the original sort order independently of the compact UI labels.
    short, full = short_identifier(row), full_identifier(row)
    return f"{short} | {full}" if short and full and full != short else full or short


_SYMBOLS = re.compile(r"(?<!\w)(?:" + "|".join([*STATE_NAMES, *F_NAMES, *C_NAMES]) + r")(?!\w)")


def rich_codes(escaped):
    """Format only standalone state symbols in already escaped display text."""
    return _SYMBOLS.sub(lambda m: format_code(m.group()), escaped)


def pretty(text):
    return rich_codes(esc(text))


def tooltip(text):
    return "<qt>" + pretty(text) + "</qt>"


def specimen_name(sp, sample):
    name = full_identifier(sp)
    parent = full_identifier(sample)
    if parent and name.startswith(parent + " · "):
        suffix = name[len(parent) + 3 :].strip()
        return suffix.capitalize() if suffix in ("analytical unit", "record") else suffix
    if sp.get("is_default") and name == parent:
        return "Whole sample"
    return name


def study_name(g):
    return g.get("citation") or display_identifier(g)


def search_text(*parts):
    return " ".join(str(p or "") for p in parts).casefold()


def entity_search(row):
    return search_text(*(v for k, v in row.items() if isinstance(v, str) and k not in ("id", "sample_id")))


def record_name(p, o, *, export=False):
    g = next(g for g in p["groups"] if g["id"] == o["group_id"])
    sample = next(s for s in p["samples"] if s["id"] == o["sample_id"])
    sp = next(t for t in p["specimens"] if t["id"] == o["specimen_id"])
    if export:
        fields = [
            o["key"],
            study_name(g),
            short_identifier(sample) or full_identifier(sample),
            short_identifier(sp) or full_identifier(sp),
        ]
    else:
        fields = [study_name(g), full_identifier(sample), specimen_name(sp, sample)]
    return " · ".join([*fields, o.get("method", ""), o.get("result", "")[:95]])


def counted(n, unit):
    return f"{n} {unit}" + ("" if n == 1 else "s")
