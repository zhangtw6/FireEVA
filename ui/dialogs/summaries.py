"""HTML for study-level and integrated summaries. All interpretation is delegated to assessment."""

from __future__ import annotations

from core.assessment import (
    context_assessment,
    describe_sample_conflict,
    formation_text,
    inclusion_reason,
    raw_label,
    sample_assessment,
    status_text,
)
from core.definitions import ROLES, STATES
from core.project_model import feature_tags, members, observations_of
from core.utils import display_identifier, full_identifier, pretty, record_name, study_name


def html_table(headers, rows):
    head = "".join('<th bgcolor="#e4ecf7">' + pretty(v) + "</th>" for v in headers)
    return (
        '<table cellspacing="1" cellpadding="6" width="100%"><tr>'
        + head
        + "</tr>"
        + "".join(
            "<tr>"
            + "".join(
                '<td bgcolor="' + ("#f3f6fb" if i % 2 == 0 else "#fcfcfc") + '">' + pretty(v) + "</td>" for v in row
            )
            + "</tr>"
            for i, row in enumerate(rows)
        )
        + "</table>"
    )


def summary_row(title, r):
    return [
        title,
        *[status_text(r, d) for d in STATES],
        formation_text(r),
        describe_sample_conflict(r) or " · ".join(r["pending"].values()) or "—",
    ]


def comparisons(p, sid, group_id=None):
    s = next(s for s in p["samples"] if s["id"] == sid)
    groups = {g["id"]: g for g in p["groups"]}
    r = sample_assessment(p, sid)
    out = "<h3>" + pretty(full_identifier(s)) + "</h3>"
    if not s.get("included_in_context", True):
        out += "<p>Outside context synthesis.</p>"
    rows = []
    for gid, g in groups.items():
        if sid not in members(g) or (group_id and gid != group_id):
            continue
        local = sample_assessment(p, sid, gid)
        label = ("This study · " if group_id else "") + study_name(g)
        rows.append(summary_row(label + f" ({local['active_record_count']}/{local['record_count']} enabled)", local))
    rows.append(summary_row("Integrated · all studies", r))
    out += html_table(["Assessment", "T", "D", "H", "F", "Review / prerequisite"], rows)
    if group_id:
        return out
    if r["review_required"]:
        out += (
            '<p style="color:#ab3030"><b>'
            + pretty(describe_sample_conflict(r))
            + "</b> · No formation claim enters the context until reviewed.</p>"
        )
    if s.get("event_id"):
        ctx = context_assessment(p)
        out += (
            "<p>Secure local fire "
            + pretty(s["event_id"])
            + " · "
            + pretty(ctx["event_issues"].get(sid, ", ".join(ctx["joint"].get(sid, [])) or "Outside synthesis"))
            + "</p>"
        )
    out += "<h3>Evidence and published interpretations</h3>"
    out += "<p>Study rows use enabled observations only. Raw entries below include deferred and reference-only records.</p>"
    refs = {o["id"]: o for o in p["observations"]}
    specs = {t["id"]: t for t in p["specimens"]}
    evidence = []
    for o in observations_of(p, sample_id=sid):
        src = refs.get(o.get("source_observation_id"))
        status = inclusion_reason(s, o) or "Included"
        desc = (
            study_name(groups[o["group_id"]])
            + "\n"
            + display_identifier(specs[o["specimen_id"]])
            + "\n"
            + o.get("method", "")
        )
        evidence.append(
            [
                desc + "\n" + status,
                o.get("result", "") + "\n" + o.get("reference", ""),
                o.get("published_interpretation", "") or "—",
                "\n".join(d + " · " + raw_label(o, d) for d in STATES),
                o.get("justification", "") + ("\nSource: " + record_name(p, src) if src else ""),
            ]
        )
    out += html_table(
        ["Study / specimen", "Observation", "Published interpretation", "Recorded states", "Assessment basis"],
        evidence,
    )
    similar = []
    for t in p["samples"]:
        if t["id"] == sid or not feature_tags(t) & feature_tags(s):
            continue
        for g in groups.values():
            if t["id"] in members(g):
                local = sample_assessment(p, t["id"], g["id"])
                similar.append([full_identifier(t), t["feature_id"], *summary_row(study_name(g), local)])
    if similar:
        out += "<h3>Shared feature · separate assessments</h3>" + html_table(
            ["Sample", "Feature", "Study", "T", "D", "H", "F", "Review / prerequisite"], similar
        )
    citations = [
        [record_name(p, refs[o["source_observation_id"]]), record_name(p, o), ROLES[o["role"]]]
        for o in p["observations"]
        if o.get("source_observation_id") and refs[o["source_observation_id"]]["sample_id"] == sid
    ]
    if citations:
        out += "<h3>Later use of observations</h3>" + html_table(["Source", "Citing record", "Role"], citations)
    return out
