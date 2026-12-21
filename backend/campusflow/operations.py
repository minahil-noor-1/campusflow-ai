"""Offline counter allocation and aggregate observation-based model validation.

Both use the established Mesa simulator and invariant checker. The bundled
observations are synthetic, with independent generator seeds, not field data.
"""
from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
import math
import random
import re
from dataclasses import asdict, replace
from statistics import mean

from .campus import INCIDENTS, ROOT
from .experiments import measure
from .qlearning import load_policy
from .simulation import CLEARANCE_OFFICES, RunConfig

DESKS = CLEARANCE_OFFICES
BUDGET_MAX = 3
PER_DESK_MAX = 2
OBSERVATION_PATH = ROOT / "data" / "operations_observations.csv"
CSV_FIELDS = ("day_id", "split", "preset", "students", "incident", "deadline",
              "capacity_delta", "observed_wait", "observed_visits", "observed_completed", "observed_on_time")
SERVICE_LEVELS = (.75, 1., 1.25, 1.5)
PACE_LEVELS = (.85, 1., 1.15)


def feasible_plans(budget: int, eligible: tuple[str, ...]) -> list[dict[str, int]]:
    """Exhaustive integer allocation under an at-most (not must-use) budget."""
    if not 1 <= budget <= BUDGET_MAX or not eligible or len(set(eligible)) != len(eligible) or not set(eligible) <= set(DESKS):
        raise ValueError("Invalid budget or eligible desks")
    plans = [dict((desk, count) for desk, count in zip(eligible, counts) if count)
             for counts in itertools.product(range(PER_DESK_MAX + 1), repeat=len(eligible))
             if sum(counts) <= budget]
    return sorted(plans, key=lambda plan: (sum(plan.values()), tuple(plan.get(d, 0) for d in DESKS)))


def plan_id(plan):
    return "base" if not plan else "-".join(f"{desk}:{plan[desk]}" for desk in DESKS if desk in plan)


def allocation_summary(plan: dict, runs: list[dict]) -> dict:
    total = sum(r["students"] for r in runs)
    groups = {}
    for gate in ("west_gate", "east_gate"):
        n = sum(r["telemetry"]["gates"][gate]["students"] for r in runs)
        timely = sum(r["telemetry"]["gates"][gate]["on_time"] for r in runs)
        groups[gate] = {"students": n, "on_time": timely, "on_time_pct": 100 * timely / n if n else None}
    gate_rates = [r["on_time_pct"] for r in groups.values() if r["on_time_pct"] is not None]
    desks = {}
    for desk in DESKS:
        stats = [r["telemetry"]["desks"][desk] for r in runs]
        counts = {k: sum(s[k] for s in stats) for k in ("queued_minutes", "open_counter_minutes",
                  "busy_counter_minutes", "admitted", "wait_sum", "served")}
        counts["peak_queue"] = max(s["peak_queue"] for s in stats)
        counts["mean_wait"] = counts["wait_sum"] / counts["admitted"] if counts["admitted"] else None
        counts["occupancy_pct"] = 100 * counts["busy_counter_minutes"] / counts["open_counter_minutes"] if counts["open_counter_minutes"] else None
        desks[desk] = counts
    visits = sum(r["queue_samples"] for r in runs)
    return {"id": plan_id(plan), "plan": plan, "cost": sum(plan.values()), "runs": len(runs),
            "students": total, "completion_pct": 100 * sum(r["completed"] for r in runs) / total,
            "on_time_pct": 100 * sum(r["on_time"] for r in runs) / total,
            "worst_gate_pct": min(gate_rates), "gate_gap_pp": max(gate_rates) - min(gate_rates),
            "restricted_minutes": sum(r["telemetry"]["restricted_sum"] for r in runs) / total,
            "mean_wait": sum(s["wait_sum"] for s in desks.values()) / visits if visits else None,
            "groups": groups, "desks": desks, "verified": all(r["verified"] for r in runs),
            "training_overlap": any(r["training_seed_overlap"] for r in runs)}


def rank_key(row, objective):
    # Completion is always first. Noncompletion cannot improve a plan simply
    # by shortening the average of observed successful visits.
    common = (-row["completion_pct"],)
    if objective == "deadline":
        priorities = (-row["on_time_pct"], -row["worst_gate_pct"], row["restricted_minutes"])
    elif objective == "equity":
        priorities = (-row["worst_gate_pct"], -row["on_time_pct"], row["restricted_minutes"])
    else:
        priorities = (row["restricted_minutes"], -row["on_time_pct"], -row["worst_gate_pct"])
    return (not row["verified"], *common, *priorities, row["cost"], row["id"])


def allocate(base: RunConfig, budget: int, eligible: tuple[str, ...], repeats: int, objective: str):
    plans = feasible_plans(budget, eligible)
    policy = load_policy() if base.strategy == "qlearning" else None
    # Distinct seed bands; same profile and service draws for every allocation
    # within a split. The nominal seed remains part of the final map handoff.
    start = 540000 + (base.seed % 60000)
    selection_seeds = list(range(start, start + repeats))
    holdout_seeds = list(range(start + 70000, start + 70003))
    total = len(plans) * repeats + 2 * len(holdout_seeds)
    done = 0
    rows, all_runs = [], []
    yield {"kind": "start", "total": total, "candidates": len(plans), "label": "Enumerating feasible counter plans"}
    for plan in plans:
        runs = []
        for seed in selection_seeds:
            config = replace(base, seed=seed, extra_counters=plan, temporary_counter=False)
            run = measure(config, policy, detailed=True)
            runs.append(run)
            all_runs.append({"split": "selection", "plan_id": plan_id(plan), **run})
            done += 1
            yield {"kind": "progress", "done": done, "total": total, "label": f"Testing {plan_id(plan)}"}
        row = allocation_summary(plan, runs)
        rows.append(row)
        yield {"kind": "candidate", "row": row}
    rows.sort(key=lambda r: rank_key(r, objective))
    winner = next((r for r in rows if r["verified"]), None)
    baseline = next(r for r in rows if not r["plan"])
    # If selection finds no valid candidate, still verify baseline holdout,
    # but never present an invalid plan as a recommendation.
    candidates = [("baseline", {}), ("selected", winner["plan"])] if winner and winner["plan"] else [("baseline", {})]
    total = done + len(candidates) * len(holdout_seeds)
    confirmations = {}
    for role, plan in candidates:
        runs = []
        for seed in holdout_seeds:
            run = measure(replace(base, seed=seed, extra_counters=plan, temporary_counter=False), policy, detailed=True)
            runs.append(run)
            all_runs.append({"split": "holdout", "plan_id": plan_id(plan), "role": role, **run})
            done += 1
            yield {"kind": "progress", "done": done, "total": total, "label": f"Held-out {role} · seed {seed}"}
        confirmations[role] = allocation_summary(plan, runs)
    if winner and not winner["plan"]:
        confirmations["selected"] = confirmations["baseline"]
    verified = bool(winner and baseline["verified"] and confirmations.get("selected", {}).get("verified")
                    and confirmations["baseline"]["verified"])
    # Rank on selection only. A failed or worse confirmation is reported;
    # do not choose a new winner using held-out observations.
    confirmation = None
    if verified:
        # Exclude ID and budget from the comparison of measured performance.
        original, selected = confirmations["baseline"], confirmations["selected"]
        confirmation = "equal_or_better" if rank_key(selected, objective)[1:-2] <= rank_key(original, objective)[1:-2] else "worse"
    report = {"scenario": asdict(base), "objective": objective, "budget": budget, "eligible": list(eligible),
              "selection_seeds": selection_seeds, "holdout_seeds": holdout_seeds,
              "ranking": rows, "winner": winner["id"] if winner else None, "baseline": baseline["id"],
              "confirmation": confirmations, "confirmation_status": confirmation,
              "recommendation": asdict(replace(base, extra_counters=winner["plan"], temporary_counter=False)) if verified else None,
              "policy_id": policy["id"] if policy else None,
              "verification": {"passed": sum(r["verified"] for r in all_runs), "total": len(all_runs)},
              "training_overlap": any(r["training_seed_overlap"] for r in all_runs),
              "runs": all_runs}
    yield {"kind": "result", "report": report}


class ObservationError(ValueError):
    pass


def parse_observations(source: str):
    if len(source) > 20000:
        raise ObservationError("CSV exceeds the 20,000-character limit.")
    try:
        reader = csv.DictReader(io.StringIO(source.lstrip("\ufeff")), strict=True)
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise ObservationError("Use the exact columns in the provided CSV template (including order).")
        rows, seen = [], set()
        for line in reader:
            lineno = reader.line_num
            def reject(message):
                raise ObservationError(f"CSV line {lineno}: {message}")
            if len(rows) >= 36:
                reject("Use at most 36 days.")
            if None in line or any(value is None for value in line.values()):
                reject("Missing or extra column.")
            ident = line["day_id"]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", ident):
                reject("day_id must be an anonymous code (letters, digits, hyphen, underscore).")
            if ident in seen:
                reject("Duplicate day_id; fit and holdout days must be distinct.")
            seen.add(ident)
            if line["split"] not in ("fit", "holdout"):
                reject("split must be fit or holdout.")
            if line["preset"] not in ("standard", "peak") or line["incident"] not in INCIDENTS:
                reject("Unknown arrival pattern or disruption.")
            def integer(name, low, high):
                value = line[name]
                if not re.fullmatch(r"-?\d{1,4}", value):
                    reject(f"{name} must be an integer.")
                result = int(value)
                if not low <= result <= high:
                    reject(f"{name} must be between {low} and {high}.")
                return result
            n = integer("students", 4, 36)
            complete = integer("observed_completed", 0, n)
            try:
                wait = float(line["observed_wait"])
            except ValueError:
                reject("observed_wait must be a number.")
            if not math.isfinite(wait) or not 0 <= wait <= 240:
                reject("observed_wait must be finite and between 0 and 240 minutes.")
            rows.append({"day_id": ident, "split": line["split"], "preset": line["preset"], "incident": line["incident"],
                         "students": n, "deadline": integer("deadline", 20, 220),
                         "capacity_delta": integer("capacity_delta", -1, 2),
                         "observed_wait": wait, "observed_visits": integer("observed_visits", max(1, 3 * complete), 3 * n),
                         "observed_completed": complete, "observed_on_time": integer("observed_on_time", 0, complete)})
    except csv.Error as exc:
        raise ObservationError("Malformed CSV quoting.") from exc
    if min(sum(row["split"] == split for row in rows) for split in ("fit", "holdout")) < 3:
        raise ObservationError("Provide at least three fit days and three distinct holdout days.")
    # Ordering is deterministic and changing row order cannot change model seeds.
    return sorted(rows, key=lambda row: row["day_id"])


def inspect_observations(source: str | None):
    rows = parse_observations(OBSERVATION_PATH.read_text(encoding="utf-8") if source is None else source)
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"source": "synthetic demonstration" if source is None else "user-supplied observations (unverified)",
            "dataset_id": digest, "days": rows, "fit_days": sum(r["split"] == "fit" for r in rows),
            "holdout_days": sum(r["split"] == "holdout" for r in rows),
            "total_students": sum(r["students"] for r in rows), "observed_visits": sum(r["observed_visits"] for r in rows)}


def day_metrics(day, runs):
    n = sum(r["students"] for r in runs)
    visits = sum(r["queue_samples"] for r in runs)
    # No admitted visits is not comparable with an observed mean wait.
    wait = sum(r["mean_wait"] * r["queue_samples"] for r in runs) / visits if visits else None
    actual = {"wait": day["observed_wait"], "on_time": 100 * day["observed_on_time"] / day["students"],
              "completion": 100 * day["observed_completed"] / day["students"]}
    predicted = {"wait": wait, "on_time": 100 * sum(r["on_time"] for r in runs) / n,
                 "completion": 100 * sum(r["completed"] for r in runs) / n}
    error = {k: predicted[k] - actual[k] if predicted[k] is not None else None for k in actual}
    loss = ((error["wait"]/30)**2 + (error["on_time"]/100)**2 + (error["completion"]/100)**2) if wait is not None else None
    return {"day_id": day["day_id"], "split": day["split"], "observed": actual,
            "predicted": predicted, "error": error, "loss": loss,
            "verified": all(r["verified"] for r in runs), "seeds": [r["seed"] for r in runs],
            "predicted_visits": visits / len(runs), "replications": runs}


def score_days(rows):
    valid = all(r["verified"] and r["loss"] is not None for r in rows)
    metrics = {}
    for k in ("wait", "on_time", "completion"):
        vals = [r["error"][k] for r in rows if r["error"][k] is not None]
        metrics[k] = {"mae": mean(abs(x) for x in vals) if vals else None,
                      "rmse": math.sqrt(mean(x*x for x in vals)) if vals else None,
                      "bias": mean(vals) if vals else None, "days": len(vals)}
    return {"loss": mean(r["loss"] for r in rows) if valid else None,
            "verified": valid, "metrics": metrics, "days": rows}


def validate_days(dataset, repeats: int):
    days = dataset["days"]
    fit = [d for d in days if d["split"] == "fit"]
    holdout = [d for d in days if d["split"] == "holdout"]
    # Simulate future replications with seeds independent of the synthetic
    # generator and disjoint across days/splits. The same seeds are used
    # for every parameter candidate and the default comparator.
    seeds = {day["day_id"]: [band + i*10 + j for j in range(repeats)]
             for band, group in ((950000, fit), (960000, holdout))
             for i, day in enumerate(group)}
    grid = list(itertools.product(SERVICE_LEVELS, PACE_LEVELS))
    total = len(grid)*len(fit)*repeats + 2*len(holdout)*repeats
    done = 0
    yield {"kind": "start", "total": total, "candidates": len(grid), "label": "Fitting only calibration days"}

    def evaluate(group, service, pace, label):
        nonlocal done
        results = []
        for day in group:
            runs = []
            for seed in seeds[day["day_id"]]:
                config = RunConfig(seed=seed, students=day["students"], preset=day["preset"],
                    incident=day["incident"], deadline=day["deadline"], capacity_delta=day["capacity_delta"],
                    service_scale=service, pace_scale=pace, strategy="adaptive")
                runs.append(measure(config))
                done += 1
                yield {"kind": "progress", "done": done, "total": total, "label": f"{label} · {day['day_id']}"}
            results.append(day_metrics(day, runs))
        return score_days(results)

    candidates = []
    for service, pace in grid:
        score = yield from evaluate(fit, service, pace, f"Fit {service:g} / {pace:g}")
        row = {"service_scale": service, "pace_scale": pace, **score}
        candidates.append(row)
        yield {"kind": "candidate", "row": {k: v for k, v in row.items() if k != "days"}}
    candidates.sort(key=lambda row: (row["loss"] is None, row["loss"] if row["loss"] is not None else math.inf,
                                     abs(row["service_scale"]-1)+abs(row["pace_scale"]-1),
                                     row["service_scale"], row["pace_scale"]))
    chosen = next((r for r in candidates if r["verified"]), None)
    baseline = yield from evaluate(holdout, 1., 1., "Holdout baseline")
    fitted = (yield from evaluate(holdout, chosen["service_scale"], chosen["pace_scale"], "Holdout fitted")) if chosen else None
    yield {"kind": "result", "report": {"dataset": dataset, "repeats": repeats, "seeds": seeds,
           "grid": candidates, "selected": {"service_scale": chosen["service_scale"], "pace_scale": chosen["pace_scale"]} if chosen else None,
           "holdout_baseline": baseline, "holdout_fitted": fitted,
           "total_runs": done, "loss_definition": "Equal-weight daily squared errors: (wait error / 30 min)^2 + (on-time error / 100 pp)^2 + (completion error / 100 pp)^2. Fit split only."}}


def generate_observations():
    """Reproduce the 30 bundled synthetic observation days, never field data."""
    rng = random.Random(10102026)
    with OBSERVATION_PATH.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for index in range(30):
            config = RunConfig(seed=620000+index, students=rng.randint(12, 34), preset=rng.choice(("standard", "peak")),
                incident=rng.choice(("none", "none", "finance_closure", "library_closure")),
                deadline=rng.choice((55, 70, 85, 100)), capacity_delta=rng.choice((0, 0, 1)),
                service_scale=round(rng.uniform(1.17, 1.33), 2), pace_scale=round(rng.uniform(.80, .90), 2))
            # Include permanent-closure days in both splits so validation
            # exercises incomplete/blocked outcomes as well as queue delays.
            if index in (3, 10, 17, 23, 28):
                config = replace(config, incident="registrar_closure")
            row = measure(config)
            if not row["verified"]:
                raise RuntimeError("Synthetic generator failed verification")
            writer.writerow({"day_id": f"DEMO-{index+1:02}", "split": "fit" if index < 20 else "holdout",
                "preset": config.preset, "students": config.students, "incident": config.incident,
                "deadline": config.deadline, "capacity_delta": config.capacity_delta,
                "observed_wait": row["mean_wait"], "observed_visits": row["queue_samples"],
                "observed_completed": row["completed"], "observed_on_time": row["on_time"]})


if __name__ == "__main__":
    generate_observations()
