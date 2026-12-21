from __future__ import annotations

import threading
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from .campus import ROOT
from .service_catalog import SERVICES, DOCUMENTS, POLICIES, COURSES, read_data
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .evaluation import run_evaluation
from .experiments import STRATEGIES, compare, sensitivity, calibrate
from .qlearning import train, load_policy, policy_info, save_policy, policy_path
from .simulation import RunConfig

router = APIRouter(prefix="/api/lab", tags=["Evaluation lab"])
Strategy = Literal["adaptive", "static", "greedy", "aco", "shortest", "deadline", "qlearning"]
_lock = threading.Lock()


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: int = Field(default=42, ge=0, le=999999, strict=True)
    preset: Literal["standard", "peak"] = "peak"
    students: int = Field(default=24, ge=4, le=36, strict=True)
    incident: Literal["none", "finance_closure", "library_closure", "registrar_closure"] = "finance_closure"
    deadline: int = Field(default=90, ge=20, le=220, strict=True)
    service_scale: float = Field(default=1.0, ge=0.5, le=2.0)
    pace_scale: float = Field(default=1.0, ge=0.5, le=2.0)
    capacity_delta: int = Field(default=0, ge=-1, le=2, strict=True)


class SweepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Scenario = Field(default_factory=Scenario)
    factor: Literal["students", "service_scale", "pace_scale", "capacity_delta", "deadline"] = "students"
    repeats: int = Field(default=4, ge=1, le=8, strict=True)
    strategies: list[Strategy] = Field(default_factory=lambda: ["adaptive","qlearning"], min_length=1, max_length=3)

    @field_validator("strategies")
    @classmethod
    def unique(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("Select distinct strategies")
        return values


class CalibrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Scenario = Field(default_factory=Scenario)
    repeats: int = Field(default=3, ge=1, le=6, strict=True)
    strategy: Strategy = "adaptive"
    target_wait: float = Field(default=8, ge=0, le=150)
    target_on_time: float = Field(default=85, ge=0, le=100)


class TrainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    episodes: int = Field(default=180, ge=20, le=300, strict=True)
    seed_start: int = Field(default=700000, ge=700000, le=899700, strict=True)


@router.get("/policy")
def active_policy():
    return policy_info(load_policy())


@router.get("/policy/table")
def export_policy():
    return load_policy()


@router.post("/train")
def train_policy(request: TrainRequest):
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "Another policy update is running.")
    try:
        policy = train(request.episodes, request.seed_start)
        save_policy(policy)
        return policy_info(load_policy())
    finally:
        _lock.release()


@router.post("/policy/reset")
def reset_policy():
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "A policy update is running.")
    try:
        policy_path().unlink(missing_ok=True)
        return policy_info(load_policy())
    finally:
        _lock.release()


@router.get("/policy/heldout")
def heldout():
    policy = load_policy()
    scenarios = ("none", "finance_closure", "library_closure", "registrar_closure")
    groups = [{"incident": incident, **compare(RunConfig(seed=910000+index*100, preset="peak", students=24, incident=incident),
                                              4, ("static", "adaptive", "qlearning"), policy)}
              for index, incident in enumerate(scenarios)]
    return {"policy_id": policy["id"], "groups": groups, "total_runs": sum(len(g["runs"]) for g in groups)}


@router.post("/sensitivity")
def sweep(request: SweepRequest):
    return sensitivity(RunConfig(**request.scenario.model_dump()), request.factor, request.repeats, tuple(request.strategies))


@router.post("/calibration")
def fit(request: CalibrationRequest):
    return calibrate(RunConfig(**request.scenario.model_dump()), request.repeats, request.strategy, request.target_wait, request.target_on_time)


@router.get("/agents")
def benchmark():
    return run_evaluation()


@router.get("/datasets")
def datasets():
    fixtures=read_data("evaluation_cases.json")
    training=read_data("routing_examples.json")
    return {"services":len(SERVICES),"documents":len(DOCUMENTS),"passages":len(POLICIES),"courses":len(COURSES),
            "demo_cases":len(SERVICES)*16,"prototypes":len(training["examples"]),"routing":len(fixtures["routing"]),
            "retrieval":len(fixtures["retrieval"]),"plans":len(fixtures["plans"]),"retrieval_challenge":len(read_data("retrieval_challenge.json")["cases"]),"version":fixtures["version"]}


@router.get("/datasets/{name}")
def download_dataset(name: Literal["evaluation_cases", "routing_examples", "services", "semester_catalog", "retrieval_challenge"]):
    return FileResponse(ROOT/"data"/(name+".json"),filename=name+".json",media_type="application/json")


class AdvisorRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    scenario: Scenario=Field(default_factory=Scenario)
    strategies: list[Strategy]=Field(default_factory=lambda:list(STRATEGIES),min_length=2,max_length=7)
    samples: int=Field(default=6,ge=3,le=10,strict=True)
    objective: Literal["balanced","deadline","congestion","walking"]="balanced"
    risk: float=Field(default=.35,ge=0,le=1)
    mixed: bool=False

    @field_validator("strategies")
    @classmethod
    def distinct(cls,values):
        if len(set(values))!=len(values):
            raise ValueError("Select distinct strategies.")
        return values


@router.post("/advisor")
def strategy_advisor(request: AdvisorRequest):
    from .advisor import recommend
    return recommend(RunConfig(**request.scenario.model_dump()),tuple(request.strategies),request.samples,request.objective,request.risk,request.mixed)


@router.get("/retrieval")
def retrieval_benchmark(dataset: Literal["challenge","original"]="challenge"):
    from .retrieval_eval import benchmark
    return benchmark(dataset)


@router.get("/retrieval/index")
def vector_manifest():
    from .vector_index import index_info
    return index_info()


@router.get("/retrieval/index.sqlite3")
def download_vectors():
    from .vector_index import load_query_index
    _, path=load_query_index()
    return FileResponse(path,filename="campusflow-policy-vectors.sqlite3",media_type="application/vnd.sqlite3")
