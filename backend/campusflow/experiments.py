from __future__ import annotations

import math
import random
from dataclasses import replace, asdict
from statistics import mean

from .campus import WORKFLOW, allowed, service_at, INCIDENTS
from .protocols import verify_protocols
from .qlearning import frozen, load_policy, policy_info
from .simulation import CampusModel, CLEARANCE_OFFICES, HORIZON, RunConfig

STRATEGIES = ("static", "greedy", "aco", "adaptive")
ALL_STRATEGIES = (*STRATEGIES, "shortest", "deadline", "qlearning")


def verify_tick(model: CampusModel, failures: set[str]) -> None:
    membership = {}
    for office in model.offices.values():
        if len(office.serving) > office.capacity and not model.config.temporary_counter:
            failures.add("counter occupancy exceeded installed capacity")
        for student, state in [(s, "queued") for s in office.queue] + [(s, "serving") for s, _ in office.serving]:
            if student.ident in membership:
                failures.add("duplicate desk membership")
            membership[student.ident] = state
            if student.state != state or student.destination != office.office_id:
                failures.add("desk membership disagrees with student state")
            if not allowed(office.office_id, student.approvals):
                failures.add("student entered a desk without prerequisites")
    for student in model.students:
        if student.state in {"queued", "serving"} and membership.get(student.ident) != student.state:
            failures.add("queued or serving student absent from desk")
        if len(student.approvals) != len(set(student.approvals)) or not set(student.approvals) <= set(WORKFLOW):
            failures.add("duplicate or unknown clearance approval")
        if "registrar" in student.approvals and set(student.approvals) != set(WORKFLOW):
            failures.add("registrar granted without prerequisites")
        if student.state == "complete" and set(student.approvals) != set(WORKFLOW):
            failures.add("completed student lacks all approvals")


def verify_events(model: CampusModel, failures: set[str]) -> None:
    approvals = {s.ident: [] for s in model.students}
    closure = INCIDENTS[model.config.incident]
    previous = -1
    for index, event in enumerate(model.events, 1):
        if event["id"] != index or event["t"] < previous:
            failures.add("event ordering")
        previous = event["t"]
        if event["kind"] not in {"serving", "approved"}:
            continue
        desk = event["office"]
        student = approvals[event["student"]]
        if not allowed(desk, student) or service_at(desk) in student:
            failures.add("invalid service or approval event")
        if desk == closure.get("office") and event["t"] >= closure["minute"] and (closure["reopen"] is None or event["t"] < closure["reopen"]):
            failures.add("service event during closure")
        if event["kind"] == "approved":
            student.append(service_at(desk))
    for student in model.students:
        if approvals[student.ident] != student.approvals:
            failures.add("event and final approval records disagree")


def measure(config: RunConfig, policy: dict | None = None, *, detailed: bool = False) -> dict:
    policy = (policy or load_policy()) if config.strategy == "qlearning" else None
    model = CampusModel(config, controller=frozen(policy) if policy else None)
    failures: set[str] = set()
    verify_tick(model, failures)
    desks = {desk: {"peak_queue": 0, "queued_minutes": 0, "open_counter_minutes": 0, "busy_counter_minutes": 0}
             for desk in CLEARANCE_OFFICES} if detailed else {}
    while model.steps < HORIZON and any(student.state not in {"complete", "blocked"} for student in model.students):
        model.step()
        verify_tick(model, failures)
        # Sample the real model after each tick, excluding closed ticks from
        # both numerator and denominator of open-counter occupancy.
        for desk, row in desks.items():
            office = model.offices[desk]
            row["peak_queue"] = max(row["peak_queue"], len(office.queue))
            row["queued_minutes"] += len(office.queue)
            if not office.is_closed:
                row["open_counter_minutes"] += max(office.capacity, len(office.serving))
                row["busy_counter_minutes"] += len(office.serving)
    model.finish_q_episode()
    verify_events(model, failures)
    if not verify_protocols(model.events)["passed"]:
        failures.add("agent protocol transition or envelope")
    metrics = model.snapshot()["metrics"]
    durations = sorted(student.completed_at - student.profile.arrival
                       for student in model.students if student.completed_at is not None)
    result = {
        "seed": config.seed, "strategy": config.strategy, "students": config.students,
        "completed": metrics["completed"], "on_time": metrics["on_time"], "blocked": metrics["blocked"],
        "unfinished": config.students - metrics["completed"] - metrics["blocked"],
        "mean_wait": round(mean(model.waits), 3) if model.waits else 0, "queue_samples": metrics["queue_samples"],
        "p90_minutes": durations[math.ceil(len(durations) * 0.9) - 1] if durations else None,
        "replanned": metrics["replanned"],
        "mean_walk": round(mean(student.walk_distance for student in model.students), 2),
        "verified": not failures, "violations": sorted(failures),
        "policy_id": policy["id"] if policy else None,
        "training_seed_overlap": bool(policy and policy["seed_start"] <= config.seed < policy["seed_start"] + policy["episodes"]),
        "q_decisions": model.controller.decisions if model.controller else 0,
        "learned_decisions": model.controller.learned_decisions if model.controller else 0,
        "mean_reward": round(model.controller.total_reward / config.students, 4) if model.controller else None,
    }
    if detailed:
        for desk, row in desks.items():
            visits = [e["wait"] for e in model.events if e["kind"] == "serving" and e["office"] == desk]
            row.update(admitted=len(visits), wait_sum=sum(visits), served=model.offices[desk].served)
        groups = {}
        for gate in ("west_gate", "east_gate"):
            students = [s for s in model.students if s.profile.gate == gate]
            groups[gate] = {"students": len(students), "on_time": sum(
                s.completed_at is not None and s.completed_at <= config.deadline for s in students)}
        # Treat non-completion as absence of clearance by the fixed
        # horizon, including blocked students; this is NOT time on campus.
        restricted = [((s.completed_at if s.completed_at is not None else HORIZON) - s.profile.arrival)
                      for s in model.students]
        result["telemetry"] = {"desks": desks, "gates": groups,
                               "restricted_sum": sum(restricted), "duration": model.steps}
    return result


def summarize(runs: list[dict], strategies: tuple[str, ...]) -> list[dict]:
    summary = []
    for strategy in strategies:
        group = [run for run in runs if run["strategy"] == strategy]
        n = sum(run["students"] for run in group)
        waits = sum(run["queue_samples"] for run in group)
        p90 = [run["p90_minutes"] for run in group if run["p90_minutes"] is not None]
        decisions = sum(run["q_decisions"] for run in group)
        summary.append({
            "strategy": strategy,
            "completed_pct": round(sum(run["completed"] for run in group) * 100 / n, 1),
            "on_time_pct": round(sum(run["on_time"] for run in group) * 100 / n, 1),
            "blocked_pct": round(sum(run["blocked"] for run in group) * 100 / n, 1),
            "unfinished_pct": round(sum(run["unfinished"] for run in group) * 100 / n, 1),
            "mean_wait": round(sum(run["mean_wait"] * run["queue_samples"] for run in group) / waits, 1) if waits else 0,
            "p90_minutes": round(mean(p90), 1) if p90 else None,
            "mean_replans": round(mean(run["replanned"] for run in group), 1),
            "mean_walk": round(mean(run["mean_walk"] for run in group), 1),
            "verified_runs": sum(run["verified"] for run in group),
            "learned_pct": round(sum(run["learned_decisions"] for run in group)*100/decisions, 1) if decisions else None,
            "mean_reward": round(mean(run["mean_reward"] for run in group), 3) if strategy == "qlearning" else None,
        })
    return summary


def paired_difference(runs: list[dict], strategies: tuple[str, ...]) -> list[dict]:
    """Paired seed-level differences; deterministic percentile bootstrap.
    A small-n interval is descriptive and not proof of general superiority.
    """
    baseline = "adaptive" if "adaptive" in strategies else strategies[0]
    by_seed = {run["seed"]: 100*run["on_time"]/run["students"] for run in runs if run["strategy"] == baseline}
    results = []
    for strategy in strategies:
        if strategy == baseline:
            continue
        differences = [100*r["on_time"]/r["students"]-by_seed[r["seed"]]
                       for r in runs if r["strategy"] == strategy and r["seed"] in by_seed]
        interval = None
        if len(differences) >= 2:
            rng = random.Random(20261221)
            replicates = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(1000))
            interval = [round(replicates[24], 2), round(replicates[974], 2)]
        results.append({"strategy": strategy, "baseline": baseline, "pairs": len(differences),
                        "delta_pp": round(mean(differences), 2), "interval": interval,
                        "differences": [round(d, 2) for d in differences]})
    return results


def compare(config: RunConfig, repeats: int, strategies: tuple[str, ...] = STRATEGIES, policy: dict | None = None) -> dict:
    seeds = [(config.seed + offset) % 1_000_000 for offset in range(repeats)]
    policy = (policy or load_policy()) if "qlearning" in strategies else None
    runs = [measure(replace(config, seed=seed, strategy=strategy), policy) for seed in seeds for strategy in strategies]
    return {"seeds": seeds, "summary": summarize(runs, strategies), "runs": runs,
            "paired": paired_difference(runs, strategies),
            "verification": {"passed": sum(r["verified"] for r in runs), "total": len(runs),
                             "violations": sorted({v for r in runs for v in r["violations"]})},
            "policy": {k:v for k,v in policy_info(policy).items() if k not in {"curve", "training_runs"}} if policy else None,
            "training_overlap": any(r["training_seed_overlap"] for r in runs)}


FACTORS = {
    "students": [8, 14, 24, 36],
    "service_scale": [0.75, 1.0, 1.25, 1.5],
    "pace_scale": [0.75, 0.9, 1.0, 1.25],
    "capacity_delta": [-1, 0, 1, 2],
    "deadline": [45, 65, 90, 120],
}


def sensitivity(config: RunConfig, factor: str, repeats: int, strategies: tuple[str, ...]) -> dict:
    levels = sorted(set(FACTORS[factor] + [getattr(config, factor)]))
    policy = load_policy() if "qlearning" in strategies else None
    rows = [{"value": level, **compare(replace(config, **{factor: level}), repeats, strategies, policy)} for level in levels]
    return {"factor": factor, "scenario": asdict(config), "baseline": getattr(config, factor),
            "levels": rows, "strategies": list(strategies), "total_runs": sum(len(r["runs"]) for r in rows)}


def calibrate(config: RunConfig, repeats: int, strategy: str, target_wait: float, target_on_time: float) -> dict:
    """Fit illustrative/user-entered targets; evaluate same targets on distinct seeds."""
    policy = load_policy() if strategy == "qlearning" else None
    rows = []
    def assess(result: dict) -> dict:
        row = result["summary"][0]
        loss = ((row["mean_wait"] - target_wait) / max(target_wait, 1))**2 + ((row["on_time_pct"]-target_on_time)/100)**2
        return {"loss": round(loss, 6), "mean_wait": row["mean_wait"], "on_time_pct": row["on_time_pct"], "verified": result["verification"]}
    for scale in (0.75, 1.0, 1.25, 1.5):
        for capacity in (-1, 0, 1):
            result = compare(replace(config, service_scale=scale, capacity_delta=capacity), repeats, (strategy,), policy)
            rows.append({"service_scale": scale, "capacity_delta": capacity, **assess(result), "runs": result["runs"]})
    rows.sort(key=lambda row: (row["loss"], abs(row["service_scale"]-1)+abs(row["capacity_delta"]), row["service_scale"], row["capacity_delta"]))
    best = rows[0]
    fitted = replace(config, service_scale=best["service_scale"], capacity_delta=best["capacity_delta"],
                     seed=(config.seed+10000)%1_000_000)
    heldout = compare(fitted, repeats, (strategy,), policy)
    baseline = compare(replace(config, seed=fitted.seed), repeats, (strategy,), policy)
    return {"scenario": asdict(config), "strategy": strategy, "targets": {"mean_wait": target_wait, "on_time_pct": target_on_time},
            "grid": rows, "calibration_seeds": [(config.seed+i)%1_000_000 for i in range(repeats)],
            "holdout_seeds": heldout["seeds"], "holdout": {**assess(heldout), "runs": heldout["runs"]},
            "baseline_holdout": {**assess(baseline), "runs": baseline["runs"]},
            "policy_id": policy["id"] if policy else None,
            "training_overlap": any(r["training_seed_overlap"] for row in rows for r in row["runs"]) or heldout["training_overlap"] or baseline["training_overlap"]}
