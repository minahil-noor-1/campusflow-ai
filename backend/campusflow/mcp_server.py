from __future__ import annotations

from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import Settings as MCPSettings

from .case_store import database
from .knowledge import search_policy
from .planning import search_alternatives, plan_prerequisites
from .ontology import QueryKind, lookup_knowledge
from .reasoning import inspect
from .service_catalog import DESKS, SERVICES, PlanInput, suggest_service, validate_plan

# MCP 1.29 declares its Settings lifespan type before FastMCP is defined.
# Resolve the forward reference once the module import is complete.
MCPSettings.model_rebuild()
server = FastMCP("CampusFlow Campus Tools")


@server.tool()
def lookup_policy(question: str, method: Literal["local", "hybrid", "semantic"] = "local", service: str | None = None) -> dict:
    """Find evidence passages from the fictional campus policy library."""
    return search_policy(question[:500], method, service if service in SERVICES else None)


@server.tool()
def interpret_request(problem: str) -> dict:
    """Suggest a campus service from a short request summary."""
    return suggest_service(problem[:500])


@server.tool()
def check_semester_plan(plan: PlanInput) -> dict:
    """Verify prerequisites, timetable conflicts and credit caps without making changes."""
    return validate_plan(plan)


@server.tool()
def find_prerequisites(service: str) -> dict:
    """Return required desks in their workflow order for a known service."""
    item = SERVICES.get(service)
    if not item:
        return {"service": service, "route": []}
    return {"service": item["name"], "route": [DESKS[desk] for desk in item["route"]]}


@server.tool()
def get_office_status() -> dict:
    """Count pending cases by desk without exposing student records."""
    from .case_store import active_desk

    counts = {desk: 0 for desk in DESKS}
    with database() as conn:
        for row in conn.execute("SELECT route,step FROM campus_cases WHERE status='review'"):
            desk = active_desk(row)
            if desk:
                counts[desk] += 1
    return {"queues": counts}


@server.tool()
def query_campus_graph(kind: QueryKind, ident: str) -> dict:
    """Execute a predefined local SPARQL query on the campus knowledge graph."""
    return lookup_knowledge(kind, ident)


@server.tool()
def inspect_plan_prerequisites(plan: PlanInput) -> dict:
    """Query direct RDF prerequisites for all selected courses in one read-only call."""
    return plan_prerequisites(plan)


@server.tool()
def explore_semester_plans(plan: PlanInput) -> dict:
    """Search multiple constraint-valid timetable alternatives without changing a case."""
    return search_alternatives(plan)


@server.tool()
def service_evidence(service: str, intent: Literal["requirements", "process", "deadline", "exception", "submission", "outcome"]) -> dict:
    """Read exact, scoped policy passages by service and evidence category."""
    from .service_catalog import POLICIES
    return {"sources": [item for item in POLICIES.values() if item["service"] == service and item["intent"] == intent]}


@server.tool()
def infer_campus_facts(kind: Literal["course", "service", "desk"], ident: str) -> dict:
    """Materialize the defined OWL/RDFS rule subset and inspect inferred facts and consistency."""
    return inspect(kind, ident)


@server.tool()
def mine_case_process(scope: Literal["demo","live"]="demo") -> dict:
    """Aggregate event-log conformance, observed handoffs and elapsed times; no names, notes or IDs."""
    from .process_mining import report
    return report(scope)


if __name__ == "__main__":
    server.run(transport="stdio")
