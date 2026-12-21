"""Tabular Q-learning on actual simulator transitions.

The active policy is a versioned snapshot. Evaluation never updates its values.
Training randomness, student-profile randomness, and evaluation seeds are separate.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

from .campus import ROOT

POLICY_VERSION = 1
ALPHA = 0.22
GAMMA = 0.90
ACTIONS = {"finance", "library", "affairs", "registrar"}
BUNDLED = ROOT / "data" / "q_policy.json"


def policy_path() -> Path:
    return Path(os.environ.get("CAMPUSFLOW_RUNTIME", str(ROOT / "runtime"))) / "q-policy.json"


def digest(table: dict) -> str:
    return hashlib.sha256(json.dumps(table, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def validate_policy(raw: dict) -> dict:
    if raw["schema"] != POLICY_VERSION or not isinstance(raw["table"], dict):
        raise ValueError("Unsupported Q-table schema")
    table = raw["table"]
    if len(table) > 20000 or raw["id"] != digest(table):
        raise ValueError("Invalid policy fingerprint")
    for state, row in table.items():
        if not isinstance(state, str) or not isinstance(row, dict) or not set(row) <= ACTIONS:
            raise ValueError("Invalid policy state or action")
        for action, entry in row.items():
            if not isinstance(entry["q"], (float, int)) or not math.isfinite(entry["q"]) or not isinstance(entry["visits"], int) or entry["visits"] < 1:
                raise ValueError("Invalid learned value")
    if not (700000 <= raw["seed_start"] <= 899700 and 1 <= raw["episodes"] <= 300):
        raise ValueError("Invalid training provenance")
    return raw


def load_policy() -> dict:
    path = policy_path()
    if path.is_file():
        try:
            policy = validate_policy(json.loads(path.read_text(encoding="utf-8")))
            return {**policy, "origin": "locally trained"}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Never silently use an invalid table. Fall back to the known bundled one.
            bundled = validate_policy(json.loads(BUNDLED.read_text(encoding="utf-8")))
            return {**bundled, "origin": "bundled", "notice": "Local policy failed validation; bundled policy restored for inference."}
    return {**validate_policy(json.loads(BUNDLED.read_text(encoding="utf-8"))), "origin": "bundled"}


def policy_info(policy: dict) -> dict:
    return {key: value for key, value in policy.items() if key != "table"} | {
        "states": len(policy["table"]),
        "actions": sum(len(row) for row in policy["table"].values()),
        "updates": sum(entry["visits"] for row in policy["table"].values() for entry in row.values()),
    }


def save_policy(policy: dict) -> None:
    validate_policy(policy)
    path = policy_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        json.dump(policy, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass
class Controller:
    table: dict
    training: bool = False
    epsilon: float = 0.0
    rng: random.Random = field(default_factory=lambda: random.Random(0))
    identity: str = "training"
    total_reward: float = 0.0
    decisions: int = 0
    learned_decisions: int = 0

    def choose(self, state: str, actions: list[str], costs: dict[str, float]) -> tuple[str, dict]:
        row = self.table.get(state, {})
        known = {action: row[action] for action in actions if action in row}
        self.decisions += 1
        if self.training and self.rng.random() < self.epsilon:
            selected = self.rng.choice(sorted(actions))
            method = "exploration"
        elif self.training:
            selected = max(actions, key=lambda action: (row.get(action, {}).get("q", 0), -costs[action], action))
            method = "training value"
        elif known:
            selected = max(known, key=lambda action: (known[action]["q"], -costs[action], action))
            method = "learned value"
            self.learned_decisions += 1
        else:
            selected = min(actions, key=lambda action: (costs[action], action))
            method = "unseen state: greedy fallback"
        return selected, {"state": state, "selected": selected, "method": method, "policy_id": self.identity,
                          "actions": [{"office": a, "q": round(row[a]["q"], 3) if a in row else None,
                                       "visits": row.get(a, {}).get("visits", 0),
                                       "estimated_cost": round(costs[a], 1), "selected": a == selected}
                                      for a in sorted(actions)]}

    def transition(self, state: str, action: str, reward: float, next_state: str | None, actions: list[str]) -> None:
        self.total_reward += reward
        if not self.training:
            return
        entry = self.table.setdefault(state, {}).setdefault(action, {"q": 0.0, "visits": 0})
        next_row = self.table.get(next_state, {}) if next_state is not None else {}
        future = max((next_row.get(a, {}).get("q", 0.0) for a in actions), default=0.0)
        entry["q"] = round(entry["q"] + ALPHA * (reward + GAMMA * future - entry["q"]), 8)
        entry["visits"] += 1


def frozen(policy: dict) -> Controller:
    return Controller(policy["table"], identity=policy["id"])


def train(episodes: int = 180, seed_start: int = 700000) -> dict:
    from .simulation import CampusModel, HORIZON, RunConfig

    if not 1 <= episodes <= 300 or not 700000 <= seed_start <= 899700:
        raise ValueError("Training seed or episode count outside allowed range")
    learner = Controller({}, training=True, rng=random.Random(seed_start + 19_000_000))
    scenarios = ("none", "finance_closure", "library_closure", "registrar_closure")
    rows = []
    for i in range(episodes):
        learner.epsilon = 0.45 - 0.40 * i / max(1, episodes - 1)
        config = RunConfig(seed=seed_start+i, strategy="qlearning", students=(10, 18, 26, 34)[(i // 4) % 4],
                           preset=("standard", "peak")[(i // 16) % 2], incident=scenarios[i % 4],
                           deadline=(65, 90, 120)[(i // 8) % 3])
        prior_reward = learner.total_reward
        model = CampusModel(config, controller=learner)
        while model.steps < HORIZON and any(s.state not in {"complete", "blocked"} for s in model.students):
            model.step()
        model.finish_q_episode()
        m = model.snapshot()["metrics"]
        rows.append({"episode": i + 1, "seed": config.seed, "incident": config.incident, "students": config.students,
                     "epsilon": round(learner.epsilon, 4), "reward": round((learner.total_reward - prior_reward) / config.students, 4),
                     "on_time_pct": round(100*m["on_time"]/config.students, 2),
                     "completed_pct": round(100*m["completed"]/config.students, 2)})
    block = max(1, math.ceil(episodes/24))
    curve = [{"episode": rows[min(i+block, episodes)-1]["episode"],
              "reward": round(mean(r["reward"] for r in rows[i:i+block]), 3),
              "on_time_pct": round(mean(r["on_time_pct"] for r in rows[i:i+block]), 2),
              "epsilon": rows[min(i+block, episodes)-1]["epsilon"]}
             for i in range(0, episodes, block)]
    return {"schema": POLICY_VERSION, "id": digest(learner.table), "seed_start": seed_start, "episodes": episodes,
            "alpha": ALPHA, "gamma": GAMMA, "curve": curve, "training_runs": rows, "table": learner.table}
