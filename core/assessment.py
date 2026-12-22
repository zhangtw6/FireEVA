"""FireEVA formation inference, from observations through T/D/H and F to context hypotheses C."""

from __future__ import annotations

from .definitions import (
    C_CODES,
    COVERAGE,
    F_CODES,
    FIXED,
    LIMITED,
    NA,
    OPEN,
    REVIEW,
    ROLES,
    STATES,
    UNASSESSED,
    WAIT,
)
from .project_model import ProjectIndex, observations_of


def active_record(o):
    return bool(
        o.get("use_in_inference", True)
        and o.get("role", "original") in ("original", "negative")
        and not o.get("source_observation_id")
    )


def included(sample, o):
    return bool(sample.get("included_in_context", True) and active_record(o))


def inclusion_reason(sample, o):
    reasons = []
    if not sample.get("included_in_context", True):
        reasons.append("Sample outside context synthesis")
    if not active_record(o):
        reasons.append(o.get("exclusion_reason") or ROLES.get(o.get("role"), "Excluded"))
    return " | ".join(reasons)


def choices_for(o, dim):
    entry = o.get("assessments", {}).get(dim)
    if not entry:
        return set(STATES[dim])
    if entry.get("status") == "selected":
        return {entry["value"]}
    return set(entry.get("compatible", STATES[dim]))


def _formation_candidates(allowed):
    candidates = set()
    if "T_N" in allowed["T"]:
        candidates.add("F_N")
    if "T_C" in allowed["T"]:
        if "D_E" in allowed["D"]:
            candidates.add("F_E")
        if set(("D_R", "D_P")).intersection(allowed["D"]):
            if "H_N" in allowed["H"]:
                candidates.add("F_L")
            if "H_H" in allowed["H"]:
                candidates.add("F_H")
    return [k for k in F_CODES if k in candidates]


def _combine_observations(rows):
    """Intersect active entries for a single unit. Apply only conditional, forward constraints."""
    active = [o for o in rows if active_record(o)]
    raw = {}
    labels = {}
    conflicts = []
    pending = {}
    effective = {d: list(values) for d, values in STATES.items()}
    for d, codes in STATES.items():
        assessed = [o for o in active if d in o.get("assessments", {})]
        common = set(codes).intersection(*(choices_for(o, d) for o in assessed))
        raw[d] = [v for v in codes if v in common]
        if (d != "T" and effective["T"] == ["T_N"]) or (d == "H" and effective["D"] == ["D_E"]):
            labels[d] = NA
        elif not assessed:
            labels[d] = UNASSESSED
        elif (d != "T" and effective["T"] != ["T_C"]) or (d == "H" and "D_E" in effective["D"]):
            labels[d] = WAIT
            pending[d] = "Requires T_C" if d == "D" else "Requires T_C and a local source"
        elif not common:
            conflicts.append(d)
            labels[d] = REVIEW
            raw[d] = [v for v in codes if any(v in choices_for(o, d) for o in assessed)]
        else:
            labels[d] = FIXED if len(common) == 1 else OPEN if len(common) == len(codes) else LIMITED
            effective[d] = raw[d]
    f = _formation_candidates(effective)
    return dict(
        raw=raw,
        states=effective,
        status=labels,
        pending=pending,
        conflicts=conflicts,
        active_record_count=len(active),
        review_required=bool(conflicts),
        informative=not conflicts and len(f) < len(F_CODES),
        f=f,
        not_assessed=not any(o.get("assessments") for o in active),
    )


def specimen_assessment(p, specimen_id, group_id=None):
    spec = next(sp for sp in p["specimens"] if sp["id"] == specimen_id)
    r = _combine_observations(observations_of(p, group_id=group_id, specimen_id=specimen_id))
    r.update(specimen_id=specimen_id, sample_id=spec["sample_id"])
    return r


def sample_assessment(p, sample_id, group_id=None):
    rows = observations_of(p, sample_id, group_id)
    by_spec = {}
    for o in rows:
        by_spec.setdefault(o["specimen_id"], []).append(o)
    spr = {}
    for sp in p["specimens"]:
        if sp["sample_id"] != sample_id or (group_id and sp["id"] not in by_spec):
            continue
        sid = sp["id"]
        spr[sid] = dict(_combine_observations(by_spec.get(sid, [])), specimen_id=sid, sample_id=sample_id)
    # Intersections commute across specimens. Re-evaluate prerequisites on the
    # combined evidence, keeping within-specimen contradictions distinct.
    r = _combine_observations(rows)
    within = {k: v for k, v in spr.items() if v["conflicts"]}
    within_dims = sorted({d for v in within.values() for d in v["conflicts"]})
    between = [d for d in r["conflicts"] if d not in within_dims]
    r.update(
        sample_id=sample_id,
        specimens=spr,
        conflicts=within_dims,
        heterogeneity=between,
        review_required=bool(within or between),
        record_count=len(rows),
    )
    if r["review_required"]:
        r["informative"] = False
    return r


def context_assessment(p, results=None):
    """Section 4.5. Each context is defined by its highest required component.
    An unobserved component remains possible unless its absence can be evaluated.
    A secure event ID constrains H jointly only for independently local samples.
    """
    samples = {s["id"]: s for s in p["samples"]}
    eligible = {sid for sid, s in samples.items() if s["included_in_context"]}
    active = [o for o in p["observations"] if included(samples[o["sample_id"]], o)]
    observed = {o["sample_id"] for o in active}
    if results is None:
        results = {sid: sample_assessment(p, sid) for sid in samples}
    selected = {sid: r for sid, r in results.items() if sid in observed}
    events = {}
    event_issues = {}
    for sid, r in selected.items():
        event = samples[sid].get("event_id", "").strip()
        if not event:
            continue
        if r["review_required"] or not set(r["f"]) <= {"F_L", "F_H"}:
            event_issues[sid] = "Event " + event + " requires independently established local combustion."
        else:
            events.setdefault(event, []).append(sid)
    joint = {sid: r["f"] for sid, r in selected.items() if r["informative"]}
    for event, ids in events.items():
        allowed = set.intersection(*(set(joint[i]) for i in ids))
        for sid in ids:
            if not allowed:
                event_issues[sid] = "Incompatible H judgments for the same fire: " + event
            else:
                joint[sid] = [f for f in F_CODES if f in allowed]
    review = [sid for sid, r in selected.items() if r["review_required"] or sid in event_issues]
    info = {sid: fs for sid, fs in joint.items() if sid not in event_issues}

    # A reviewed but unresolved dimension is complete. A missing applicable
    # judgment leaves a gap for absence-based exclusions.
    def has_gap(sid):
        if sid not in selected or sid in review:
            return True
        r = selected[sid]
        if r["status"]["T"] == UNASSESSED:
            return True
        if r["states"]["T"] != ["T_C"]:
            return False
        if r["status"]["D"] == UNASSESSED:
            return True
        return "D_E" not in r["states"]["D"] and r["status"]["H"] == UNASSESSED

    gaps = [sid for sid in samples if sid in eligible and has_gap(sid)]
    complete = bool(eligible) and not gaps
    # Explicitly unresolved T allows all F, including under complete coverage.
    unconstrained = [sid for sid, r in selected.items() if sid not in review and r["status"]["T"] == OPEN]
    evaluated = bool(info or unconstrained)
    scope = {c: bool(p["metadata"].get("coverage", {}).get(c, "").strip()) for c in COVERAGE}
    definite = {fs[0] for fs in info.values() if len(fs) == 1}
    compatible = {}
    established = {}
    reasons = {}
    relevant = {}
    status = {}
    for rank, m in enumerate(C_CODES):
        code = F_CODES[rank]
        blockers = [sid for sid, fs in info.items() if not set(fs).intersection(F_CODES[: rank + 1])]
        anchors = [sid for sid, fs in info.items() if code in fs]
        forced = [sid for sid in anchors if info[sid] == [code]]
        ruled_out = complete and scope.get(code, False) and not anchors and not unconstrained
        compatible[m] = bool(evaluated and not blockers and not ruled_out)
        relevant[m] = blockers or forced or anchors or list(info)
        if not evaluated:
            reasons[m] = "No usable thermal assessment."
        elif not info:
            reasons[m] = "Thermal assessment leaves both origins open. All four hypotheses remain possible."
        elif blockers:
            reasons[m] = (
                f"{len(blockers)} sample(s) require "
                + ["combustion.", "local combustion.", "hominin involvement."][rank]
            )
        elif ruled_out:
            reasons[m] = f"No sample permits {code} under the documented coverage and complete assessments."
        elif not anchors and unconstrained:
            reasons[m] = f"Unresolved thermal assessments still allow {code}."
        elif not anchors:
            reasons[m] = f"An unobserved {code} remains possible because of gaps in coverage or assessment."
        elif forced:
            reasons[m] = f"{len(forced)} sample(s) require {code}."
        else:
            reasons[m] = f"{len(anchors)} sample(s) permit {code} but none requires it."
    for rank, m in enumerate(C_CODES):
        established[m] = bool(compatible[m] and sum(compatible.values()) == 1 and F_CODES[rank] in definite)
        status[m] = (
            "Insufficient assessment"
            if not evaluated
            else "Established"
            if established[m]
            else "Compatible"
            if compatible[m]
            else "Excluded"
        )
    stats = {
        "Total observations": len(p["observations"]),
        "Enabled observations": sum(active_record(o) for o in p["observations"]),
        "Included observations": len(active),
        "Excluded observations": len(p["observations"]) - len(active),
        "Total samples": len(samples),
        "Eligible samples": len(eligible),
        "Samples with included records": len(selected),
        "Assessed samples": sum(not r["not_assessed"] for r in selected.values()),
        "Unassessed samples": sum(r["not_assessed"] for r in selected.values()),
        "Eligible without records": len(eligible - observed),
        "Informative samples": len(info),
        "Pending prerequisites": sum(bool(r["pending"]) for r in selected.values()),
        "Samples requiring review": len(review),
    }
    return dict(
        compatible=compatible,
        established=established,
        status=status,
        reasons=reasons,
        relevant=relevant,
        stats=stats,
        conflicts=len(review),
        conflicted_sample_ids=review,
        scope=scope,
        complete=complete,
        gaps=gaps,
        event_issues=event_issues,
        joint=info,
        informative_ids=list(info),
        insufficient=not evaluated,
    )


def describe_sample_conflict(r):
    if r.get("event_issue"):
        return r["event_issue"]
    desc = []
    if r["conflicts"]:
        desc.append("Within specimen: " + ", ".join(r["conflicts"]))
    if r.get("heterogeneity"):
        desc.append("Between specimens: " + ", ".join(r["heterogeneity"]))
    return " | ".join(desc)


def raw_label(o, dim):
    if dim not in o.get("assessments", {}):
        return UNASSESSED
    opts = choices_for(o, dim)
    vals = ", ".join(x for x in STATES[dim] if x in opts)
    if len(opts) == 1:
        return vals
    return (LIMITED if len(opts) < len(STATES[dim]) else OPEN) + " · " + vals


def status_text(r, dim):
    state = r["status"][dim]
    if state == FIXED:
        return r["states"][dim][0]
    if state in (LIMITED, WAIT, REVIEW) and r["raw"][dim]:
        return state + " · " + ", ".join(r["raw"][dim])
    return state


def formation_text(r):
    if r["review_required"]:
        return REVIEW
    if r["not_assessed"]:
        return UNASSESSED
    if r["status"]["T"] == OPEN:
        return ", ".join(r["f"])
    if not r["informative"] and r["pending"]:
        return WAIT
    return ", ".join(r["f"]) if r["informative"] else OPEN


class AssessmentIndex(ProjectIndex):
    """Compute the joint result and per-record state links for a project snapshot."""

    def __init__(self, p):
        super().__init__(p)
        self.by_sample_state = {}
        self.record_states = {}
        self.results = {sid: sample_assessment(p, sid) for sid in self.samples}
        self.ctx = context_assessment(p, self.results)
        for sid, message in self.ctx["event_issues"].items():
            self.results[sid].update(review_required=True, informative=False, event_issue=message)
        for rid, o in self.records.items():
            sid = o["sample_id"]
            selected = {}
            if included(self.samples[sid], o):
                for dim, codes in STATES.items():
                    a = o.get("assessments", {}).get(dim)
                    if self.results[sid]["status"][dim] in (NA, WAIT):
                        continue
                    if not a:
                        continue
                    if a["status"] == "selected":
                        selected[a["value"]] = "selected"
                    elif a["status"] == "unresolved":
                        options = a.get("compatible", list(codes))
                        if len(options) < len(codes):
                            for code in options:
                                selected.setdefault(code, "unresolved")
            self.record_states[rid] = selected
        for sid, s in self.samples.items():
            r = self.results[sid]
            flags = {}
            if s.get("included_in_context", True):
                for dim, status in r["status"].items():
                    if status not in (FIXED, LIMITED, REVIEW):
                        continue
                    for code in r["raw"][dim]:
                        flags[code] = (
                            "review" if r["review_required"] else ("selected" if status == FIXED else "unresolved")
                        )
            self.by_sample_state[sid] = flags
