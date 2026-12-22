"""Structural checks, logical restrictions, cross-references and project diagnostics."""

from __future__ import annotations

import re
import uuid

from .assessment import (
    active_record,
    context_assessment,
    describe_sample_conflict,
    sample_assessment,
)
from .definitions import SAMPLE_TYPES, SAMPLE_COUNTS, C_CODES, COVERAGE, PROVENIENCE, ROLES, STATES
from .project_model import SCHEMA
from .utils import display_identifier, full_identifier, method_key, study_name


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def source_check(p):
    records = {o["id"]: o for o in p["observations"]}
    for o in records.values():
        role = o.get("role", "original")
        src = o.get("source_observation_id")
        if role not in ROLES or "role" not in o:
            raise ValueError("Invalid observation role.")
        if role in ("original", "negative") and src:
            raise ValueError("An independent observation cannot reuse another record.")
        if role not in ("original", "negative") and o.get("use_in_inference", True):
            raise ValueError("Reuse and reinterpretation records are reference-only.")
        if role == "missing" and (src or o.get("assessments")):
            raise ValueError("Missing evidence cannot carry assessments or source links.")
        if role == "reuse" and not src:
            raise ValueError("Select the original measurement for a reused observation.")
        if src and (src not in records or records[src].get("role", "original") not in ("original", "negative")):
            raise ValueError("A source link must point to an existing independent observation.")


def validate_sample_counts(sample):
    """Allow missing values, while comparing each pair of known bounds."""
    kind = sample.get("record_type")
    if kind is not None and (not isinstance(kind, str) or kind not in SAMPLE_TYPES):
        raise ValueError("Unknown sample record type.")
    if kind != "subset" and sample.get("subset_count") is not None:
        raise ValueError("Subset count requires a sample subset.")
    previous = None
    for key, label in SAMPLE_COUNTS.items():
        value = sample.get(key)
        if value is None:
            continue
        if not kind:
            raise ValueError("Select a record type before entering counts.")
        if type(value) is not int or value < 0:
            raise ValueError(f"{label} must be a non-negative integer or blank.")
        if kind == "individual" and (value > 1 or key == "sample_count" and value != 1):
            raise ValueError("An individual sample represents one item.")
        if previous and value > previous[1]:
            raise ValueError(f"{label} cannot exceed {previous[0].lower()}.")
        previous = label, value


def validate_project(p):
    if (
        not isinstance(p, dict)
        or not isinstance(p.get("metadata"), dict)
        or p["metadata"].get("schema_version") != SCHEMA
    ):
        raise ValueError("Select a FireEVA 5.x JSON project. Earlier formats are not supported.")
    md = p["metadata"]

    def check_text(obj, keys):
        for k in keys:
            if not isinstance(obj.get(k, ""), str):
                raise ValueError(f"Expected text for {k}.")

    check_text(md, ["site", "title", "context", "notes"])
    for name, codes in [("coverage", COVERAGE), ("c_support_notes", C_CODES)]:
        fields = md.get(name, {})
        if not isinstance(fields, dict) or set(fields) - set(codes):
            raise ValueError("Invalid " + name)
        check_text(fields, codes)
    known = {}
    seen = set()
    for kind in ("groups", "samples", "specimens", "observations"):
        items = p.get(kind)
        if not isinstance(items, list):
            raise ValueError(f"{kind} must be a list.")
        ids = [x.get("id") if isinstance(x, dict) else None for x in items]
        if (
            any(not isinstance(i, str) or not _is_uuid(i) for i in ids)
            or len(set(ids)) != len(ids)
            or seen.intersection(ids)
        ):
            raise ValueError(f"Invalid or duplicate internal ID in {kind}.")
        known[kind] = set(ids)
        seen.update(ids)
        for item in items:
            check_text(
                item,
                [
                    "notes",
                    "reference",
                    "title",
                    "year",
                    "authors",
                    "citation",
                    "full_citation",
                    "description",
                    "position",
                    "layer",
                    "material",
                    "site",
                    "method",
                    "result",
                    "justification",
                    "published_interpretation",
                    "exclusion_reason",
                    "source_observation_id",
                    *PROVENIENCE,
                ],
            )
        if kind in ("groups", "samples", "specimens"):
            for row in items:
                full = row.get("full_id", "")
                short = row.get("short_id", "")
                if not isinstance(full, str) or not isinstance(short, str):
                    raise ValueError(f"Full ID and Short ID must be text in {kind}.")
                if not full.strip():
                    raise ValueError(f"Full ID is required in {kind}.")
    for sample in p["samples"]:
        try:
            validate_sample_counts(sample)
        except ValueError as exc:
            raise ValueError(f"{full_identifier(sample)}: {exc}") from exc
        if not isinstance(sample.get("included_in_context"), bool):
            raise ValueError("Missing sample inclusion flag.")
    for g in p["groups"]:
        ids = g.get("sample_ids")
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or len(ids) != len(set(ids)):
            raise ValueError("Each group needs a list of unique sample links.")
    for sp in p["specimens"]:
        if sp.get("sample_id") not in known["samples"]:
            raise ValueError("A specimen references a sample that does not exist.")
    membership = {g["id"]: set(g.get("sample_ids", [])) for g in p["groups"]}
    for gid, ids in membership.items():
        if not ids <= known["samples"]:
            raise ValueError("A study group references a sample that does not exist.")
    specimens = {sp["id"]: sp for sp in p["specimens"]}
    tags = set()
    for o in p["observations"]:
        sid = o.get("sample_id")
        gid = o.get("group_id")
        spid = o.get("specimen_id")
        if gid not in membership or sid not in membership[gid]:
            raise ValueError("An observation has an invalid study-group / sample association.")
        if spid not in specimens or specimens[spid]["sample_id"] != sid:
            raise ValueError("An observation has an invalid specimen / sample association.")
        tag = o.get("key")
        if not isinstance(tag, str) or not re.fullmatch(r"O[0-9]{3,}", tag) or tag in tags:
            raise ValueError("Each observation needs a unique key, e.g. O001.")
        tags.add(tag)
        if not isinstance(o.get("method_abbreviation", ""), str):
            raise ValueError("An observation has an invalid method abbreviation.")
        if not o.get("result", "").strip():
            raise ValueError("Observation text is required.")
        if not isinstance(o.get("use_in_inference"), bool):
            raise ValueError("An observation has an invalid inclusion flag.")
        if not o.get("use_in_inference", True) and not str(o.get("exclusion_reason", "")).strip():
            raise ValueError("An excluded observation requires an exclusion reason.")
        a = o.get("assessments", {})
        if not isinstance(a, dict):
            raise ValueError("An observation has an invalid assessment record.")
        for dim, item in a.items():
            if dim not in STATES or not isinstance(item, dict):
                raise ValueError("An observation contains an invalid formation dimension.")
            if item.get("status") == "selected":
                if item.get("value") not in STATES[dim]:
                    raise ValueError(f"An observation contains an invalid selected {dim} state.")
            elif item.get("status") == "unresolved":
                choices = item.get("compatible", list(STATES[dim]))
                if (
                    not isinstance(choices, list)
                    or not all(isinstance(v, str) for v in choices)
                    or len(set(choices)) < 2
                    or not set(choices) <= set(STATES[dim])
                ):
                    raise ValueError(f"An observation contains invalid {dim} alternatives.")
            else:
                raise ValueError("An observation contains an invalid assessment status.")
        if a.get("T", {}).get("value") == "T_N" and ("D" in a or "H" in a):
            raise ValueError(f"{tag}: D and H are inapplicable under T_N.")
        if a.get("D", {}).get("value") == "D_E" and "H" in a:
            raise ValueError(f"{tag}: H is inapplicable under D_E.")
    source_check(p)
    ordering = p["metadata"].get("diagram_order", {})
    if not isinstance(ordering, dict):
        raise ValueError("Invalid diagram ordering.")
    for kind in ("records", "samples"):
        val = ordering.get(kind, {})
        if not isinstance(val, dict) or val.get("mode", "automatic") not in (
            "automatic",
            "by_id",
            "by_group",
            "custom",
        ):
            raise ValueError(f"Invalid node ordering {kind}.")
        custom = val.get("custom", [])
        if (
            not isinstance(custom, list)
            or any(not isinstance(x, str) for x in custom)
            or len(set(custom)) != len(custom)
        ):
            raise ValueError(f"Invalid custom ordering {kind}.")
    return True


def project_diagnostics(p):
    issues = []

    def add(level, name, detail, key=""):
        issues.append((level, name, detail, key))

    try:
        validate_project(p)
    except (KeyError, ValueError, TypeError) as e:
        add("Error", "Project structure", str(e))
        return issues
    samples = {s["id"]: s for s in p["samples"]}
    groups = {g["id"]: g for g in p["groups"]}
    for sid, msg in context_assessment(p)["event_issues"].items():
        add("Error", full_identifier(samples[sid]), msg, "sample::" + sid)
    for kind in ("groups", "samples", "specimens"):
        seen = set()
        for obj in p[kind]:
            name = full_identifier(obj)
            key = name.strip().casefold()
            if key in seen:
                add("Warning", name, "Repeated Full ID in " + kind)
            seen.add(key)

    def layers(txt):
        return set(re.findall(r"(?i)\blayer\s*(\d+)", txt)) | set(re.findall(r"第\s*(\d+)\s*层", txt))

    target = layers(p["metadata"].get("context", ""))
    for sid, s in samples.items():
        r = sample_assessment(p, sid)
        key = "sample::" + sid
        name = full_identifier(s)
        if s.get("included_in_context", True):
            if not r["active_record_count"]:
                add("Warning", name, "Eligible sample without enabled observations.", key)
            actual = layers(s.get("layer", ""))
            if actual and target and not actual.intersection(target):
                add("Warning", name, "Check layer against project context: " + s["layer"], key)
        if r["review_required"]:
            add("Error", name, describe_sample_conflict(r) + ". Withheld from context inference.", key)
        for d, why in r["pending"].items():
            add("Information", name, d + ": " + why, key)
    seen = set()
    for o in p["observations"]:
        g = groups[o["group_id"]]
        s = samples[o["sample_id"]]
        name = study_name(g) + " / " + display_identifier(s)
        key = "observation::" + o["id"]
        if not o.get("reference") and not g.get("reference") and not g.get("full_citation"):
            add("Warning", name, "Missing source.", key)
        if not active_record(o):
            if o.get("source_observation_id"):
                add("Information", name, "Source linked. Reference only.", key)
            continue
        if not s.get("included_in_context", True):
            add("Information", name, "Enabled record outside context.", key)
        if not o.get("assessments"):
            add("Information", name, "No T/D/H assessment.", key)
        elif not o.get("justification", "").strip():
            add("Warning", name, "Missing assessment justification.", key)
        signature = (o["sample_id"], method_key(o.get("method")), o.get("result", "").strip().casefold())
        if signature in seen:
            add("Warning", name, "Possible repeated result. Check original source.", key)
        seen.add(signature)
    return issues


def removal_blocked(p, removing):
    """A source is still in use if any surviving record refers to it."""
    return any(o.get("source_observation_id") in removing and o["id"] not in removing for o in p["observations"])
