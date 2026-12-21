from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .lab_api import Scenario, Strategy
from .operations import (DESKS, BUDGET_MAX, OBSERVATION_PATH, ObservationError, allocate,
                         inspect_observations, validate_days)
from .simulation import RunConfig

router = APIRouter(prefix="/api/operations", tags=["Operations and validation"])
Desk = Literal["finance", "library", "affairs", "registrar"]
CounterPlan = dict[Desk, Annotated[int, Field(ge=0, le=2, strict=True)]]


def check_counter_budget(value):
    if sum(value.values()) > BUDGET_MAX:
        raise ValueError("At most three additional targeted counters")
    return {desk: count for desk, count in value.items() if count}


class AllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Scenario = Field(default_factory=Scenario)
    strategy: Strategy = "adaptive"
    budget: int = Field(default=2, ge=1, le=BUDGET_MAX, strict=True)
    eligible: list[Desk] = Field(default_factory=lambda: list(DESKS), min_length=1, max_length=4)
    repeats: int = Field(default=3, ge=2, le=4, strict=True)
    objective: Literal["deadline", "equity", "speed"] = "deadline"

    @field_validator("eligible")
    @classmethod
    def distinct(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Duplicate eligible desk")
        return value


class ObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str | None = Field(default=None, max_length=20000)


class ValidationInput(ObservationInput):
    repeats: int = Field(default=1, ge=1, le=2, strict=True)
    dataset_id: str = Field(pattern=r"^[0-9a-f]{64}$")


def get_dataset(csv):
    try:
        return inspect_observations(csv)
    except ObservationError as exc:
        raise HTTPException(422, str(exc)) from exc


def stream(records):
    def lines():
        try:
            for record in records:
                yield json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n"
        finally:
            records.close()
    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/allocate")
def allocate_api(request: AllocationRequest):
    config = RunConfig(**request.scenario.model_dump(), strategy=request.strategy)
    return stream(allocate(config, request.budget, tuple(request.eligible), request.repeats, request.objective))


@router.get("/observations.csv")
def sample_file():
    return FileResponse(OBSERVATION_PATH, media_type="text/csv", filename="campusflow-synthetic-observations.csv")


@router.post("/observations/inspect")
def inspect_api(request: ObservationInput):
    return get_dataset(request.csv)


@router.post("/validate")
def validate_api(request: ValidationInput):
    dataset = get_dataset(request.csv)
    if request.dataset_id != dataset["dataset_id"]:
        raise HTTPException(409, "Observations changed. Inspect the dataset again before fitting.")
    return stream(validate_days(dataset, request.repeats))
