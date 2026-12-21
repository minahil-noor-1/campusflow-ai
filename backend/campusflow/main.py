from __future__ import annotations

import json
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .campus import CAMPUS, ROOT
from .experiments import STRATEGIES, compare
from .simulation import CounterDecision, RunConfig, simulate
from .service_api import router as service_router
from .agents import router as agent_router
from .lab_api import router as lab_router
from .qlearning import load_policy
from .operations_api import router as operations_router, CounterPlan, check_counter_budget

DIST = ROOT / "frontend" / "dist"

app = FastAPI(title="CampusFlow AI", version="0.10.2")
app.include_router(service_router)
app.include_router(agent_router)
app.include_router(lab_router)
app.include_router(operations_router)


class CounterChoice(BaseModel):
    id: str = Field(pattern=r"^counter-\d{1,3}-[a-z]+$", max_length=40)
    action: Literal["approve", "decline"]


class Scenario(BaseModel):
    seed: int = Field(default=42, ge=0, le=999_999, strict=True)
    preset: Literal["standard", "peak"] = "standard"
    students: int = Field(default=14, ge=4, le=36, strict=True)
    incident: Literal["none", "finance_closure", "library_closure", "registrar_closure"] = "none"
    deadline: int = Field(default=90, ge=20, le=220, strict=True)
    service_scale: float = Field(default=1.0, ge=0.5, le=2.0)
    pace_scale: float = Field(default=1.0, ge=0.5, le=2.0)
    capacity_delta: int = Field(default=0, ge=-1, le=2, strict=True)


Strategy = Literal["adaptive", "static", "greedy", "aco", "shortest", "deadline", "qlearning"]


class RunRequest(Scenario):
    strategy: Strategy = "adaptive"
    extra_counters: CounterPlan = Field(default_factory=dict)

    @field_validator("extra_counters")
    @classmethod
    def within_budget(cls, value):
        return check_counter_budget(value)

    temporary_counter: bool = Field(default=False, strict=True)
    counter_decision: CounterChoice | None = None
    policy_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{16}$")


class ExperimentRequest(Scenario):
    repeats: int = Field(default=4, ge=1, le=8, strict=True)
    strategies: list[Strategy] = Field(default_factory=lambda: list(STRATEGIES), min_length=1, max_length=7)

    @field_validator("strategies")
    @classmethod
    def unique_strategies(cls, values: list[Strategy]) -> list[Strategy]:
        if len(set(values)) != len(values):
            raise ValueError("Select each strategy once.")
        return values


@app.post("/api/experiments")
def experiments(request: ExperimentRequest) -> dict:
    scenario = request.model_dump(exclude={"repeats", "strategies"})
    return {"scenario": scenario, **compare(RunConfig(**scenario), request.repeats, tuple(request.strategies))}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "phase": 10, "release": "10.2", "frontend_built": (DIST / "index.html").is_file()}


@app.get("/api/campus")
def campus() -> dict:
    return CAMPUS


@app.post("/api/runs")
def run(request: RunRequest) -> StreamingResponse:
    policy = load_policy() if request.strategy == "qlearning" else None
    if policy and request.policy_id and policy["id"] != request.policy_id:
        raise HTTPException(409, "The Q-policy changed. Prepare a new run before continuing.")
    def stream():
        config = RunConfig(**request.model_dump(exclude={"counter_decision", "policy_id"}))
        decision = CounterDecision(**request.counter_decision.model_dump()) if request.counter_decision else None
        for record in simulate(config, decision, policy):
            yield json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(ROOT / "frontend" / "public" / "favicon.svg", media_type="image/svg+xml")


@app.get("/", include_in_schema=False)
def index():
    if not (DIST / "index.html").is_file():
        return JSONResponse({"detail": "Frontend is missing. Run setup_windows.bat."}, status_code=503)
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
