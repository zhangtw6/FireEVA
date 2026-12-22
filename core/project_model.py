"""Project entities, shared samples, specimen ownership and observation links."""

from __future__ import annotations

import re
from contextlib import contextmanager

from .definitions import C_CODES, SAMPLE_COUNTS, SAMPLE_TYPES
from .utils import (
    full_identifier,
    method_display_name,
    method_key,
    natural_id,
    new_uid,
    order_identifier,
    short_identifier,
)

# The on-disk schema is intentionally independent of the desktop app version.
SCHEMA = "FireEVA/5.0"


def empty_project():
    return {
        "metadata": {
            "title": "",
            "site": "",
            "context": "",
            "notes": "",
            "schema_version": SCHEMA,
            "coverage": {},
            "c_support_notes": {m: "" for m in C_CODES},
            "diagram_order": {
                "records": {"mode": "automatic", "custom": []},
                "samples": {"mode": "automatic", "custom": []},
            },
        },
        "groups": [],
        "samples": [],
        "specimens": [],
        "observations": [],
    }


def members(group):
    return group.get("sample_ids", [])


def observations_of(p, sample_id=None, group_id=None, specimen_id=None):
    return [
        o
        for o in p["observations"]
        if (sample_id is None or o["sample_id"] == sample_id)
        and (group_id is None or o["group_id"] == group_id)
        and (specimen_id is None or o["specimen_id"] == specimen_id)
    ]


def feature_tags(s):
    return {v.strip().casefold() for v in re.split("[,，;；]", s.get("feature_id", "")) if v.strip()}


def method_abbreviation_for(project, method):
    """Existing shared abbreviation for a named Method; blank means full name."""
    key = method_key(method)
    for observation in project.get("observations", []):
        if method_key(observation.get("method")) == key:
            alias = str(observation.get("method_abbreviation", "") or "").strip()
            if alias:
                return alias
    return ""


def canonical_method_name(project, method):
    """Reuse the stored spelling of an existing method when names match case-insensitively."""
    text = str(method or "").strip()
    key = method_key(text)
    for observation in project.get("observations", []):
        existing = str(observation.get("method") or "").strip()
        if existing and method_key(existing) == key:
            return existing
    return text


def find_entity(p, kind, uid):
    return next(item for item in p[kind] if item["id"] == uid)


def link_sample(group, sid):
    sample_ids = group.setdefault("sample_ids", [])
    if sid not in sample_ids:
        sample_ids.append(sid)


def remove_observations(p, ids):
    """Delete only specified records. Check source links in validation before calling."""
    p["observations"][:] = [o for o in p["observations"] if o["id"] not in ids]


def unlink_sample(p, gid, sid):
    group = find_entity(p, "groups", gid)
    remove_observations(p, {o["id"] for o in observations_of(p, sid, gid)})
    group["sample_ids"] = [i for i in members(group) if i != sid]


def remove_group(p, gid):
    """Keep shared samples and all physical specimens."""
    remove_observations(p, {o["id"] for o in observations_of(p, group_id=gid)})
    p["groups"][:] = [g for g in p["groups"] if g["id"] != gid]


def register_specimen(p, sp):
    p["specimens"].append(sp)


@contextmanager
def observation_change(p, values, record=None):
    """Stage one confirmed observation and any new link. Roll back both on failed validation."""
    group = find_entity(p, "groups", values["group_id"])
    sid = values["sample_id"]
    linked = sid in members(group)
    original_members = group.get("sample_ids")
    adding = record is None
    if adding:
        number = 1 + max((int(o["key"][1:]) for o in p["observations"]), default=0)
        record = dict(values, id=new_uid(), key=f"O{number:03d}")
        p["observations"].append(record)
    else:
        original = record.copy()
        record.update(values)
    link_sample(group, sid)
    try:
        yield record
    except Exception:
        if adding:
            p["observations"].pop()
        else:
            record.clear()
            record.update(original)
        if not linked:
            if original_members is None:
                group.pop("sample_ids")
            else:
                original_members.remove(sid)
        raise
    sync_method_abbreviation(p, record.get("method", ""), record.get("method_abbreviation", ""))


def create_group(p):
    """Register a provisional group. The editor fills its metadata before linking samples."""
    gid = new_uid()
    group = {
        "id": gid,
        "full_id": "",
        "short_id": "",
        "title": "",
        "citation": "",
        "full_citation": "",
        "authors": "",
        "year": "",
        "reference": "",
        "notes": "",
        "sample_ids": [],
    }
    p["groups"].append(group)
    return group


def register_sample(p, sample, gid=None):
    """A new sample gets a whole-sample specimen until more portions are recorded."""
    group = find_entity(p, "groups", gid) if gid else None
    p["samples"].append(sample)
    if group is not None:
        link_sample(group, sample["id"])
    # The default whole-sample specimen inherits the parent Sample IDs.
    specimen_uid = new_uid()
    p["specimens"].append(
        {
            "id": specimen_uid,
            "sample_id": sample["id"],
            "full_id": full_identifier(sample),
            "short_id": short_identifier(sample),
            "description": "Whole sample (default)",
            "position": "",
            "notes": "",
            "is_default": True,
        }
    )


def update_sample(p, sid, updated):
    """Propagate a rename only to a default specimen that still inherits both IDs."""
    row = find_entity(p, "samples", sid)
    old_full, old_short = full_identifier(row), short_identifier(row)
    row.update(updated)
    for specimen in p["specimens"]:
        if (
            specimen.get("sample_id") == sid
            and specimen.get("is_default")
            and full_identifier(specimen) == old_full
            and short_identifier(specimen) == old_short
        ):
            specimen["full_id"] = full_identifier(row)
            specimen["short_id"] = short_identifier(row)


def sync_method_abbreviation(p, method, abbreviation):
    """Keep one display abbreviation per full Method across all Observations.
    Clearing the abbreviation restores full Method names globally. Existing
    project files lacking this field continue to display full names.
    """
    key = method_key(method)
    alias = str(abbreviation or "").strip()
    for observation in p["observations"]:
        if method_key(observation.get("method")) == key:
            observation["method_abbreviation"] = alias


class ProjectIndex:
    """Read-only lookup tables for one snapshot of a project. Rebuild after editing."""

    def __init__(self, p):
        self.p = p
        self.groups = {g["id"]: g for g in sorted(p["groups"], key=lambda g: natural_id(g.get("year") or "9999"))}
        self.samples = {s["id"]: s for s in p["samples"]}
        self.specimens = {s["id"]: s for s in p["specimens"]}
        self.records = {o["id"]: o for o in p["observations"]}
        self.methods = {}
        self.method_labels = {}
        self.by_method = {}
        self.by_sample = {}
        self.by_specimen = {}
        self.by_group = {}
        self.by_sample_group = {}
        self.memberships = {(sid, g["id"]) for g in p["groups"] for sid in g.get("sample_ids", [])}
        for rid, o in self.records.items():
            sid, spid, gid = o["sample_id"], o["specimen_id"], o["group_id"]
            mk = method_key(o.get("method"))
            self.methods.setdefault(mk, o.get("method") or "Unspecified")
            self.by_method.setdefault(mk, set()).add(rid)
            self.by_sample.setdefault(sid, set()).add(rid)
            self.by_specimen.setdefault(spid, set()).add(rid)
            self.by_group.setdefault(gid, set()).add(rid)
            self.by_sample_group.setdefault((sid, gid), set()).add(rid)
        self.record_order = sorted(
            self.records,
            key=lambda rid: (
                natural_id(self.groups[self.records[rid]["group_id"]].get("year") or "9999"),
                natural_id(order_identifier(self.groups[self.records[rid]["group_id"]])),
                natural_id(order_identifier(self.samples[self.records[rid]["sample_id"]])),
                natural_id(order_identifier(self.specimens[self.records[rid]["specimen_id"]])),
                str(self.records[rid].get("method", "")).casefold(),
                self.records[rid]["key"],
            ),
        )
        for mk, full_name in self.methods.items():
            self.method_labels[mk] = method_display_name(full_name, method_abbreviation_for(p, full_name))
        self.method_order = sorted(self.methods, key=lambda mk: (self.method_labels[mk].casefold(), mk))


def sample_columns(sample):
    """Type and subset/total. Legacy records without a scale stay unspecified."""
    kind = sample.get("record_type")
    total = sample.get("sample_count")
    n = "—" if total is None else str(total)
    if kind == "subset":
        part = sample.get("subset_count")
        n = f"{part if part is not None else '—'}/{n}"
    return kind.capitalize() if kind else "—", n


def sample_summary(sample):
    """Compact detail text shared by tooltips and the evidence browser."""
    kind = sample.get("record_type")
    if not kind:
        return "Record type unspecified"
    parts = [SAMPLE_TYPES[kind]]
    for key, title in SAMPLE_COUNTS.items():
        value = sample.get(key)
        if value is not None:
            label = "Confirmed burned" if key == "positive_count" else title.split()[0]
            parts.append(f"{label}: {value}")
    return " · ".join(parts)
