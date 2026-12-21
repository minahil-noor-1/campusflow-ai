"""Constraint-aware, bounded alternative plan search (no learned policy required)."""
from __future__ import annotations

from .service_catalog import CATALOG, COURSES, PlanInput, eligible, overlap, validate_plan

BEAM_WIDTH = 72
OBJECTIVES = (
    ("preserve", "Preserve selections"),
    ("compact", "Compact timetable"),
    ("credits", "Maximum credit load"),
)


def metrics(state: tuple, selected: set[str]) -> dict:
    codes = {code for code, _ in state}
    days = {}
    for code, section_id in state:
        section = next(s for s in COURSES[code]["sections"] if s["id"] == section_id)
        days.setdefault(section["day"], []).append(section)
    gaps = sum(max(0, b["start"] - a["end"]) for sections in days.values()
               for a, b in zip(sorted(sections, key=lambda s: s["start"]),
                               sorted(sections, key=lambda s: s["start"])[1:]))
    return {"credits": sum(COURSES[code]["credits"] for code in codes),
            "kept": len(codes & selected), "days": len(days), "gap_minutes": gaps}


def rank(state: tuple, selected: set[str], objective: str) -> tuple:
    m = metrics(state, selected)
    if objective == "compact":
        # Avoid the empty-plan optimum: prioritize viable load (up to 12 credits), then fewer days.
        return (-min(m["credits"], 12), m["days"], m["gap_minutes"], -m["credits"], -m["kept"], state)
    if objective == "credits":
        return (-m["credits"], -m["kept"], m["days"], m["gap_minutes"], state)
    return (-m["kept"], -m["credits"], m["days"], m["gap_minutes"], state)


def search_alternatives(plan: PlanInput) -> dict:
    selected = {s.code for s in plan.selections}
    completed = set(plan.completed)
    courses = sorted(
        (c for c in eligible(CATALOG["courses"], plan.program, plan.semester)
         if c["code"] not in completed and set(c["prerequisites"]) <= completed),
        key=lambda c: (c["code"] not in selected, c["code"]),
    )
    # Invalid completed history must never be silently discarded.
    initial = validate_plan(plan)
    if any(issue.startswith("Completed courses outside") for issue in initial["issues"]):
        return {"alternatives": [], "eligible": len(courses), "expanded": 0, "beam_width": BEAM_WIDTH}
    candidates = []
    seen = set()
    expanded = 0
    for objective, label in OBJECTIVES:
        states = [()]
        for course in courses:
            next_states = set(states)
            for state in states:
                if metrics(state, selected)["credits"] + course["credits"] > CATALOG["max_credits"] or len(state) >= 12:
                    continue
                prior = [next(s for s in COURSES[code]["sections"] if s["id"] == section) for code, section in state]
                for section in course["sections"]:
                    expanded += 1
                    if not any(overlap(section, other) for other in prior):
                        next_states.add((*state, (course["code"], section["id"])))
            states = sorted(next_states, key=lambda state: rank(state, selected, objective))[:BEAM_WIDTH]
        for state in states:
            if not state:
                continue
            signature = tuple(sorted(state))
            if signature in seen:
                continue
            candidate = PlanInput.model_validate({**plan.model_dump(),
                "selections": [{"code": code, "section": section} for code, section in state]})
            report = validate_plan(candidate)
            if not report["valid"]:
                continue
            seen.add(signature)
            candidates.append({"objective": objective, "label": label, "plan": candidate.model_dump(),
                               "report": report, **metrics(state, selected),
                               "omitted": sorted(selected - {code for code, _ in state})})
            break
    return {"alternatives": candidates, "eligible": len(courses), "expanded": expanded, "beam_width": BEAM_WIDTH}


def plan_prerequisites(plan: PlanInput) -> dict:
    from .ontology import lookup_knowledge
    return {"courses": [{"code": code, "required": [row["id"] for row in lookup_knowledge("prerequisites", code)["rows"]]}
                        for code in dict.fromkeys(s.code for s in plan.selections) if code in COURSES]}


