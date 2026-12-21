from __future__ import annotations

import json
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .campus import ROOT


def read_data(name: str) -> dict:
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


DATA = read_data("services.json")
DESKS = DATA["desks"]
SERVICES = {item["id"]: item for item in DATA["services"]}
POLICIES = {item["id"]: item for item in DATA["policies"]}
DOCUMENTS = {item["id"]: item for item in DATA["documents"]}
CATALOG = read_data("semester_catalog.json")
COURSES = {item["code"]: item for item in CATALOG["courses"]}

def suggest_service(text: str) -> dict:
    from .routing import route
    result = route(text)
    chosen = result["service"]
    message = f"Suggested: {SERVICES[chosen]['name']}. Confirm before submitting." if chosen else result["reason"]
    return {**result, "message": message}


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[A-Z]{2}[0-9]{3}$")
    section: str = Field(pattern=r"^[A-Z]$")


class PlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program: str = Field(default="BSCS", max_length=8)
    semester: int = Field(default=3, ge=1, le=max(CATALOG["semesters"]), strict=True)
    completed: list[Annotated[str, Field(pattern=r"^[A-Z]{2}[0-9]{3}$")]] = Field(default_factory=list, max_length=len(COURSES))
    selections: list[Selection] = Field(default_factory=list, max_length=12)


    @field_validator("program")
    @classmethod
    def known_program(cls, value: str) -> str:
        if value not in CATALOG["programs"]:
            raise ValueError("Choose a program in the campus catalog.")
        return value


def eligible(courses: list[dict], program: str, semester: int) -> list[dict]:
    return [course for course in courses if program in course["programs"] and semester in course["semesters"]]


def overlap(a: dict, b: dict) -> bool:
    return a["day"] == b["day"] and a["start"] < b["end"] and b["start"] < a["end"]


def validate_plan(plan: PlanInput) -> dict:
    issues = []
    completed = set(plan.completed)
    invalid_completed = sorted(code for code in completed if code not in COURSES or plan.program not in COURSES[code]["programs"])
    if invalid_completed:
        issues.append("Completed courses outside this program: " + ", ".join(invalid_completed) + ".")
    available = {course["code"] for course in eligible(CATALOG["courses"], plan.program, plan.semester)}
    seen = set()
    classes = []
    credits = 0
    for selection in plan.selections:
        course = COURSES.get(selection.code)
        code = selection.code
        if code in seen:
            issues.append(f"Choose only one section for {code}.")
            continue
        seen.add(code)
        if code not in available or course is None:
            issues.append(f"{code} is unavailable in the selected program and semester.")
            continue
        if code in completed:
            issues.append(f"{code} is already completed.")
        missing = [item for item in course["prerequisites"] if item not in completed]
        if missing:
            issues.append(f"{code} requires completed {', '.join(missing)}.")
        section = next((item for item in course["sections"] if item["id"] == selection.section), None)
        if not section:
            issues.append(f"{code} section {selection.section} is unavailable.")
            continue
        credits += course["credits"]
        item = {"code": code, "name": course["name"], "credits": course["credits"], "section": section}
        for previous in classes:
            if overlap(section, previous["section"]):
                issues.append(f"{previous['code']} and {code} overlap on {section['day']}.")
        classes.append(item)
    if credits > CATALOG["max_credits"]:
        issues.append(f"Credit load exceeds {CATALOG['max_credits']} credits.")
    if not plan.selections:
        issues.append("Select at least one course.")
    return {"valid": not issues, "issues": issues, "credits": credits, "classes": classes, "limit": CATALOG["max_credits"]}


def suggest_plan(plan: PlanInput) -> PlanInput:
    completed = set(plan.completed)
    courses = eligible(CATALOG["courses"], plan.program, plan.semester)
    courses = [course for course in courses if course["code"] not in completed and set(course["prerequisites"]) <= completed]
    # Prefer courses designed for the target term, then use compatible retakes.
    courses.sort(key=lambda course: (-min(course["semesters"]), course["code"]))
    chosen: list[tuple[dict, dict]] = []
    credits = 0
    for course in courses:
        if credits + course["credits"] > CATALOG["max_credits"]:
            continue
        section = next((section for section in course["sections"] if not any(overlap(section, prior) for _, prior in chosen)), None)
        if section:
            chosen.append((course, section))
            credits += course["credits"]
    selections = [Selection(code=course["code"], section=section["id"]) for course, section in chosen]
    return plan.model_copy(update={"selections": selections})
