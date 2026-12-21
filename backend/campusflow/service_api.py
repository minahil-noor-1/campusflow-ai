from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .case_store import (
    create_case, list_desk, reply_to_case, review_case, seed_demo_cases, track_case,
)

from .campus import ROOT
from .intelligence import call_mcp
from .agent_llm import llm_ready
from .knowledge import ready_marker, search_policy
from .reasoning import inspect, inferred_turtle
from .ontology import QueryKind, graph_summary, known_selection, lookup_knowledge, turtle
from .service_catalog import (
    CATALOG, COURSES, DESKS, DOCUMENTS, POLICIES, SERVICES, PlanInput, suggest_plan, suggest_service, validate_plan,
)

router = APIRouter(prefix="/api/services", tags=["Campus service desk"])


class TextInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    text: str = Field(min_length=4, max_length=500)


class PolicyInput(TextInput):
    method: Literal["local", "hybrid", "semantic"] = "local"
    use_llm: bool = False
    service: str | None = Field(default=None, max_length=40)


class CaseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    student_name: str = Field(min_length=2, max_length=80)
    student_ref: str = Field(min_length=3, max_length=40)
    service: str = Field(max_length=40)
    details: str = Field(min_length=8, max_length=1200)
    plan: PlanInput | None = None


class ReplyInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    note: str = Field(min_length=3, max_length=1200)
    version: int = Field(ge=1, strict=True)


class ReviewInput(ReplyInput):
    desk: str = Field(max_length=20)
    action: Literal["approve", "request_info", "decline"]


@router.get("/catalog")
def catalog() -> dict:
    return {
        "services": list(SERVICES.values()), "desks": DESKS, "semester": CATALOG,
        "semantic_ready": ready_marker().is_file(),
        "documents": list(DOCUMENTS.values()), "passages": len(POLICIES),
        "llm_ready": llm_ready(),
    }


@router.post("/intake")
async def intake(request: TextInput) -> dict:
    result, transport = await call_mcp(
        "interpret_request", {"problem": request.text}, lambda: suggest_service(request.text),
    )
    return {**result, "transport": transport, "tool": "interpret_request"}


@router.post("/policy")
async def policy(request: PolicyInput) -> dict:
    if request.service and request.service not in SERVICES:
        raise HTTPException(422, "Choose a service in the campus catalog.")
    result, transport = await call_mcp(
        "lookup_policy", {"question": request.text, "method": request.method, "service": request.service},
        lambda: search_policy(request.text, request.method, request.service),
    )
    return {**result, "transport": transport, "generation": "Local evidence synthesis", "tool": "lookup_policy"}


class GraphInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: QueryKind
    ident: str = Field(min_length=1, max_length=40)


@router.get("/knowledge/summary")
def knowledge_summary() -> dict:
    return graph_summary()


@router.post("/knowledge/query")
async def knowledge_query(request: GraphInput) -> dict:
    if not known_selection(request.kind, request.ident):
        raise HTTPException(422, "Choose a matching resource in the campus catalog.")
    result, transport = await call_mcp(
        "query_campus_graph", request.model_dump(), lambda: lookup_knowledge(request.kind, request.ident),
    )
    return {**result, "transport": transport, "tool": "query_campus_graph"}


class ReasoningInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["course", "service", "desk"]
    ident: str = Field(min_length=1, max_length=40)


@router.post("/knowledge/reasoning")
async def reasoning(request: ReasoningInput) -> dict:
    if request.ident not in {"course": COURSES, "service": SERVICES, "desk": DESKS}[request.kind]:
        raise HTTPException(422, "Choose a catalog resource.")
    result, transport = await call_mcp("infer_campus_facts", request.model_dump(), lambda: inspect(request.kind, request.ident))
    return {**result, "transport": transport, "tool": "infer_campus_facts"}


@router.get("/knowledge/inferred.ttl")
def download_inferred() -> Response:
    return Response(inferred_turtle(), media_type="text/turtle; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="campusflow_inferred.ttl"'})


@router.get("/knowledge/ontology.ttl")
def download_ontology() -> Response:
    return Response(turtle(), media_type="text/turtle; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="campus_ontology.ttl"'})


@router.get("/documents/{document_id}")
def policy_document(document_id: str) -> FileResponse:
    if document_id not in DOCUMENTS:
        raise HTTPException(404, "Policy document was not found.")
    return FileResponse(ROOT / "data" / "policies" / f"{document_id}.md",
                        filename=f"{document_id}.md", media_type="text/markdown; charset=utf-8")


@router.post("/planner/validate")
async def validate(request: PlanInput) -> dict:
    result, transport = await call_mcp(
        "check_semester_plan", {"plan": request.model_dump()}, lambda: validate_plan(request),
    )
    return {**result, "transport": transport, "tool": "check_semester_plan"}


@router.post("/planner/suggest")
def suggest(request: PlanInput) -> dict:
    plan = suggest_plan(request)
    return {"plan": plan.model_dump(), "report": validate_plan(plan)}


@router.post("/cases", status_code=201)
def submit_case(request: CaseInput, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if request.service not in SERVICES:
        raise HTTPException(422, "Choose a service in the campus catalog.")
    if (request.service == "semester_plan") != (request.plan is not None):
        raise HTTPException(422, "Semester plan review requires a course plan.")
    plan = None
    if request.plan:
        checks = validate_plan(request.plan)
        if not checks["valid"]:
            raise HTTPException(422, "The plan cannot be submitted. " + " ".join(checks["issues"]))
        plan = {"input": request.plan.model_dump(), "report": checks}
    return create_case(request.student_name, request.student_ref, request.service, request.details, plan)


@router.get("/cases/{case_id}")
def get_case(case_id: str, response: Response, x_case_receipt: str | None = Header(default=None)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return track_case(case_id, x_case_receipt)


@router.post("/cases/{case_id}/reply")
def reply(case_id: str, request: ReplyInput, response: Response, x_case_receipt: str | None = Header(default=None)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return reply_to_case(case_id, x_case_receipt, request.note, request.version)


@router.get("/staff/queue")
def staff_queue(
    response: Response, desk: str = Query(max_length=20),
    status: Literal["all", "active", "review", "waiting", "resolved", "declined", "overdue"] = "active",
    scope: Literal["all", "demo", "live"] = "all", search: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1, le=100000), limit: int = Query(default=30, ge=10, le=100),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if desk not in DESKS:
        raise HTTPException(404, "Desk was not found.")
    return list_desk(desk, status, scope, search, page, limit)


@router.post("/staff/demo-data")
def load_demo_data(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return seed_demo_cases()


@router.post("/staff/cases/{case_id}/review")
def review(case_id: str, request: ReviewInput, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if request.desk not in DESKS:
        raise HTTPException(404, "Desk was not found.")
    return review_case(case_id, request.desk, request.action, request.note, request.version)


@router.get("/staff/process")
async def process_metrics(response: Response, scope: Literal["demo","live"]="demo"):
    from .process_mining import report
    response.headers["Cache-Control"]="no-store"
    result, transport=await call_mcp("mine_case_process",{"scope":scope},lambda:report(scope))
    return {**result,"transport":transport,"tool":"mine_case_process"}
