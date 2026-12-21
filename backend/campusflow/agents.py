"""Bounded, tool-using campus assistants with streamed observable actions.

The local controller makes auditable decisions, not hidden chain-of-thought.
Every analysis is advisory; the existing human-confirmed case endpoints own writes.
"""
from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Literal

import anyio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .agent_llm import exact_evidence, llm_ready, select_public_evidence, consensus_public_evidence
from .agent_memory import WorkingMemory, memory_inventory, feedback_summary, new_episode, record_feedback, review_history
from .case_store import active_desk, database, read_row, view_case
from .intelligence import call_mcp
from .knowledge import search_policy
from .ontology import lookup_knowledge
from .planning import search_alternatives, plan_prerequisites
from .service_catalog import DESKS, POLICIES, SERVICES, PlanInput, suggest_service, validate_plan

router = APIRouter(prefix="/api/services/agents", tags=["Agent assistant"])


class IntakeInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    problem: str = Field(min_length=4, max_length=1200)
    service: str | None = Field(default=None, max_length=40)
    method: Literal["local", "hybrid", "semantic"] = "local"
    use_llm: bool = False
    use_consensus: bool = False


class StaffInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    desk: str = Field(max_length=20)
    version: int = Field(ge=1, strict=True)
    use_llm: bool = False
    use_consensus: bool = False


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=20, max_length=80)
    rating: Literal["helpful", "unclear"]


def stage(name: str, state: str, detail: str, tool: str = "", transport: str = "") -> dict:
    return {"type": "step", "stage": name, "state": state, "detail": detail, "tool": tool, "transport": transport}


def ranked_services(problem: str) -> list[dict]:
    from .routing import ranking
    return ranking(problem)


def resolve_intake(problem: str, service: str | None = None, suggested: str | None = None) -> tuple[str | None, list[dict]]:
    from .routing import route
    result = route(problem)
    # An explicit human selection sets the advisory scope; never override an abstention with a stale suggestion.
    return service or result["service"], result["candidates"]


def verified_sources(items: list[dict], service: str) -> list[dict]:
    """Reconstruct every source from the authoritative local library."""
    known = {}
    for item in items:
        ident = item.get("id")
        if ident in POLICIES and POLICIES[ident]["service"] == service:
            known[ident] = POLICIES[ident]
    return list(known.values())


async def service_analysis(
    role: Literal["intake", "staff"], service: str, question: str, method: str,
    use_llm: bool, result: dict, case: dict | None = None, use_consensus: bool = False,
) -> AsyncIterator[dict]:
    item = SERVICES[service]
    memory = WorkingMemory(role, service)
    yield stage("evidence", "working", "Retrieving passages scoped to " + item["name"] + ".", "lookup_policy")
    retrieved, transport = await call_mcp("lookup_policy", {"question": question[:500], "method": method, "service": service},
                                          lambda: search_policy(question[:500], method, service))
    memory.remember_sources(retrieved["sources"])
    sources = memory.sources
    memory.observe("initial_passages", len(sources))
    yield stage("evidence", "done", f"{len(sources)} verified passages · {retrieved['retrieval']}.",
                "lookup_policy", transport)
    yield stage("plan", "working", "Checking ordered desk responsibilities in the RDF graph.", "query_campus_graph")
    graph, transport = await call_mcp("query_campus_graph", {"kind": "workflow", "ident": service},
                                     lambda: lookup_knowledge("workflow", service))
    graph_route = [row["id"] for row in graph["rows"]]
    route_verified = graph_route == item["route"]
    memory.observe("route_verified", route_verified)
    yield stage("plan", "done", " → ".join(DESKS[d] for d in graph_route) if route_verified
                else "Graph differs from the authoritative service catalog; use manual review.", "query_campus_graph", transport)

    yield stage("reflect", "working", "Auditing evidence coverage and consulting scoped memory.")
    initial_count = len(sources)
    recovered = []
    feedback = await anyio.to_thread.run_sync(lambda: feedback_summary(role, service))
    memory_warning = feedback["unclear"] >= 2 and feedback["unclear"] > feedback["helpful"]
    intents = ("requirements", "process", "exception", "outcome") if memory_warning else ("requirements", "process")
    if memory_warning:
        yield stage("reflect", "working", "Prior unclear feedback triggered broader exception and outcome evidence checks.")
    for intent in intents:
        if memory.missing([intent]):
            yield stage("reflect", "working", f"Missing {intent} evidence. Requesting an exact scoped passage.", "service_evidence")
            supplemental, channel = await call_mcp("service_evidence", {"service": service, "intent": intent},
                                                    lambda intent=intent: exact_evidence(service, intent))
            additions = memory.remember_sources(supplemental["sources"])
            sources = memory.sources
            recovered.extend(p["id"] for p in additions)
            yield stage("reflect", "working", f"Recovered {len(additions)} {intent} passages.", "service_evidence", channel)
    result.update(service=service, service_name=item["name"], route=item["route"], checklist=item["checklist"],
                  sources=sources, target_hours=item["target_hours"], feedback=feedback,
                  memory_warning=memory_warning, route_verified=route_verified,
                  reflection={"initial": initial_count, "recovered": recovered, "final": len(sources),
                              "missing": memory.missing(("requirements", "process"))},
                  llm=None)
    if case:
        history = await anyio.to_thread.run_sync(lambda: review_history(service, case["desk"], case["is_demo"], case["id"]))
        result["history"] = history
        result["case_version"] = case["version"]
        result["current_desk"] = case["desk"]
        result["next_desk"] = item["route"][case["step"] + 1] if case["step"] + 1 < len(item["route"]) else None
        result["plan_check"] = None
        if case["plan"]:
            plan = PlanInput.model_validate(case["plan"]["input"])
            yield stage("reflect", "working", "Revalidating the submitted semester plan.", "check_semester_plan")
            report, channel = await call_mcp("check_semester_plan", {"plan": plan.model_dump()}, lambda: validate_plan(plan))
            result["plan_check"] = report
            yield stage("reflect", "working", "Submitted plan passes constraints." if report["valid"] else "Plan needs correction.", "check_semester_plan", channel)
        result["draft"] = "Please confirm the following before we continue: " + "; ".join(item["checklist"]) + "."
        if result["plan_check"] and not result["plan_check"]["valid"]:
            result["draft"] = "Please correct the semester plan: " + " ".join(result["plan_check"]["issues"])
        result["draft"] = result["draft"][:1200]
    if use_llm:
        if llm_ready():
            yield stage("reflect", "working", "Sampling three independent, public-only evidence selections." if use_consensus else "Asking the configured free LLM to select public policy evidence.", "OpenRouter")
            try:
                with anyio.fail_after(48):
                    llm = await (consensus_public_evidence(service, role) if use_consensus else select_public_evidence(service, role))
                result["llm"] = {"status": "verified", **llm}
                if result["llm"]["status"] == "verified":
                    memory.remember_sources(llm["sources"])
                    result["sources"] = memory.sources
                    yield stage("reflect", "working", "LLM tool calls and selected passage IDs verified.",
                                llm["tool"], llm["transport"])
            except Exception:
                result["llm"] = {"status": "fallback", "notice": "The provider could not complete a valid tool round-trip. Local verified evidence is retained."}
        else:
            result["llm"] = {"status": "fallback", "notice": "No free-model configuration found. Local verified evidence is retained."}
    yield stage("reflect", "done", f"Evidence checked. {len(recovered)} supplemental passages; "
                f"{feedback['helpful']} helpful and {feedback['unclear']} unclear prior feedback episodes.")
    yield stage("handoff", "working", "Preparing an advisory handoff; no request or decision will be submitted.")
    memory.observe("supplemental_passages", len(recovered))
    memory.observe("extended_evidence_audit", memory_warning)
    memory.observe("final_passages", len(memory.sources))
    if result.get("plan_check") is not None:
        memory.observe("submitted_plan_valid", result["plan_check"]["valid"])
    result["working_memory"] = memory.snapshot()
    result["token"] = await anyio.to_thread.run_sync(lambda: new_episode(role, service))
    yield stage("handoff", "done", "Ready for human confirmation.")
    yield {"type": "result", "result": result}


async def intake_flow(request: IntakeInput) -> AsyncIterator[dict]:
    yield stage("orient", "working", "Matching the problem to the campus service catalog.", "interpret_request")
    suggestion, channel = await call_mcp("interpret_request", {"problem": request.problem[:500]},
                                          lambda: suggest_service(request.problem[:500]))
    from .routing import route
    full = route(request.problem)
    chosen, candidates = request.service or full["service"], full["candidates"]
    reason = full["reason"]
    if request.service and full["service"] != request.service:
        reason = "Using your explicit service selection. The offline classifier did not independently confirm that scope; review the checklist before submitting."
    yield stage("orient", "done", f"{len(candidates)} matching service candidates." if not chosen
                else f"Analysis scope: {SERVICES[chosen]['name']}.", "interpret_request", channel)
    result = {"role": "intake", "candidates": candidates, "service": chosen,
              "routing_reason": reason, "routing_method": full["method"],
              "explicit_scope": bool(request.service)}
    if not chosen:
        memory = WorkingMemory("intake", None)
        memory.observe("routing_candidates", len(candidates))
        result["working_memory"] = memory.snapshot()
        yield stage("handoff", "done", "Select a service to resolve an ambiguous or unmatched request.")
        yield {"type": "result", "result": result}
        return
    async for event in service_analysis("intake", chosen, request.problem, request.method, request.use_llm, result, use_consensus=request.use_consensus):
        yield event


async def planner_flow(plan: PlanInput) -> AsyncIterator[dict]:
    memory = WorkingMemory("planner", "semester_plan")
    memory.pin_plan(plan)
    yield stage("orient", "working", "Validating the current course selection.", "check_semester_plan")
    initial, transport = await call_mcp("check_semester_plan", {"plan": plan.model_dump()}, lambda: validate_plan(plan))
    memory.observe("original_valid", initial["valid"])
    yield stage("orient", "done", "Current plan is valid." if initial["valid"] else f"{len(initial['issues'])} constraints need attention.",
                "check_semester_plan", transport)
    yield stage("evidence", "working", "Checking prerequisite chains for the selected courses.", "query_campus_graph")
    graph, channel = await call_mcp("inspect_plan_prerequisites", {"plan": plan.model_dump()}, lambda: plan_prerequisites(plan))
    prerequisites = [{"code": row["code"], "missing": sorted(set(row["required"]) - set(plan.completed))}
                     for row in graph["courses"] if set(row["required"]) - set(plan.completed)]
    memory.observe("prerequisite_gaps", len(prerequisites))
    yield stage("evidence", "done", f"{len(prerequisites)} selected courses have unmet prerequisites.",
                "inspect_plan_prerequisites", channel)
    yield stage("plan", "working", "Exploring preserve-selection, compact-timetable and credit-load branches.", "explore_semester_plans")
    search, channel = await call_mcp("explore_semester_plans", {"plan": plan.model_dump()}, lambda: search_alternatives(plan))
    yield stage("plan", "done", f"{search['expanded']} section extensions evaluated; {len(search['alternatives'])} distinct candidates.",
                "explore_semester_plans", channel)
    yield stage("reflect", "working", "Revalidating each candidate against the original completed-course history.")
    accepted = []
    for candidate in search["alternatives"]:
        proposed = PlanInput.model_validate(candidate["plan"])
        checks = validate_plan(proposed)
        if checks["valid"] and memory.same_plan_scope(proposed):
            accepted.append({**candidate, "report": checks})
    memory.observe("candidate_plans", len(search["alternatives"]))
    memory.observe("verified_alternatives", len(accepted))
    memory.observe("section_extensions", search["expanded"])
    feedback = await anyio.to_thread.run_sync(lambda: feedback_summary("planner", "semester_plan"))
    yield stage("reflect", "done", f"{len(accepted)} valid alternatives. Completed history was not changed.")
    token = await anyio.to_thread.run_sync(lambda: new_episode("planner", "semester_plan"))
    yield stage("handoff", "done", "Select a verified alternative or revise your course history." if accepted else
                "No valid alternative found. Correct your course history or select another term.")
    yield {"type": "result", "result": {"role": "planner", "initial": initial, "prerequisites": prerequisites,
           "alternatives": accepted, "expanded": search["expanded"], "eligible": search["eligible"],
           "beam_width": search["beam_width"], "working_memory": memory.snapshot(), "feedback": feedback,
           "memory_warning": feedback["unclear"] >= 2 and feedback["unclear"] > feedback["helpful"], "token": token}}


async def staff_flow(case: dict, request: StaffInput) -> AsyncIterator[dict]:
    yield stage("orient", "done", f"Verified case version {case['version']} at {DESKS[case['desk']]}.")
    # Do not infer document verification from natural language or historical outcomes.
    result = {"role": "staff", "is_demo": case["is_demo"]}
    async for event in service_analysis("staff", case["service"], "What are the review requirements?", "local",
                                        request.use_llm, result, case, use_consensus=request.use_consensus):
        yield event


def stream(flow: AsyncIterator[dict]) -> StreamingResponse:
    async def records():
        try:
            async for event in flow:
                yield json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n"
        except Exception:
            # Provider errors, internal paths, and personal data must not leak into event streams.
            yield json.dumps({"type": "error", "message": "Agent analysis could not finish. Retry, or continue with manual review."}) + "\n"
    return StreamingResponse(records(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/intake")
async def analyze_intake(request: IntakeInput):
    if request.service and request.service not in SERVICES:
        raise HTTPException(422, "Choose a known service.")
    return stream(intake_flow(request))


@router.post("/planner")
async def analyze_plan(request: PlanInput):
    return stream(planner_flow(request))


@router.post("/staff/{case_id}")
async def analyze_staff(case_id: str, request: StaffInput):
    def load():
        with database() as conn:
            row = read_row(conn, case_id)
            if row["version"] != request.version or row["status"] != "review" or active_desk(row) != request.desk:
                raise HTTPException(409, "The case has changed. Refresh the review queue.")
            return view_case(conn, row, include_events=False)
    case = await anyio.to_thread.run_sync(load)
    return stream(staff_flow(case, request))


@router.post("/feedback")
def feedback(request: FeedbackInput):
    if not record_feedback(request.token, request.rating):
        raise HTTPException(409, "Feedback has already been recorded or the session is unavailable.")
    return {"saved": True}


@router.get("/memory")
def inspect_memory():
    return memory_inventory()
