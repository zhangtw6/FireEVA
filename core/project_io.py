"""Read and atomically save FireEVA JSON. V5.1 reads and writes the FireEVA/5.0 schema."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .project_model import SCHEMA
from .validation import validate_project


def decode_project(data):
    """Resolve the persisted version before validating the in-memory model.

    Integrate future migrations here. Never relabel an unknown file as the current schema.
    """
    metadata = data.get("metadata") if isinstance(data, dict) else None
    version = metadata.get("schema_version") if isinstance(metadata, dict) else None
    if version != SCHEMA:
        raise ValueError(f"Unsupported FireEVA project version {version!r}. Expected {SCHEMA}.")
    validate_project(data)
    return data


def read_project(path):
    with open(path, encoding="utf-8-sig") as f:
        return decode_project(json.load(f))


def write_project(p, path):
    """Never truncate a valid project if serialization fails."""
    validate_project(p)
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
