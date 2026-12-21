"""Request-local evidence memory and de-identified persistent feedback episodes."""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from .service_catalog import POLICIES, SERVICES, PlanInput
from .case_store import database, receipt_hash, timestamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS assistant_episodes (
    token_hash TEXT PRIMARY KEY, role TEXT NOT NULL, service TEXT NOT NULL,
    created_at TEXT NOT NULL, rating TEXT CHECK(rating IN ('helpful','unclear'))
);
CREATE INDEX IF NOT EXISTS assistant_memory_lookup ON assistant_episodes(role,service,rating);
"""


def feedback_summary(role: str, service: str) -> dict:
    with database() as conn:
        conn.executescript(SCHEMA)
        counts = {"helpful": 0, "unclear": 0}
        for row in conn.execute(
            "SELECT rating, COUNT(*) AS total FROM assistant_episodes WHERE role=? AND service=? AND rating IS NOT NULL GROUP BY rating",
            (role, service),
        ):
            counts[row["rating"]] = row["total"]
        return counts


def new_episode(role: str, service: str) -> str:
    token = secrets.token_urlsafe(24)
    with database() as conn:
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO assistant_episodes(token_hash,role,service,created_at) VALUES(?,?,?,?)",
                     (receipt_hash(token), role, service, timestamp()))
    return token


def record_feedback(token: str, rating: str) -> bool:
    with database() as conn:
        conn.executescript(SCHEMA)
        result = conn.execute(
            "UPDATE assistant_episodes SET rating=? WHERE token_hash=? AND rating IS NULL",
            (rating, receipt_hash(token)),
        )
        return bool(result.rowcount)


def review_history(service: str, desk: str, is_demo: bool, excluded: str) -> dict:
    """Count prior episodes at this desk without returning notes, IDs or identities."""
    with database() as conn:
        rows = conn.execute(
            """SELECT e.kind, COUNT(DISTINCT c.id) AS total
            FROM campus_cases c JOIN case_events e ON c.id=e.case_id
            LEFT JOIN demo_cases d ON d.case_id=c.id
            WHERE c.service=? AND c.id<>? AND e.desk=?
            AND (d.case_id IS NOT NULL)=?
            AND e.kind IN ('approved','information_requested','declined')
            GROUP BY e.kind""", (service, excluded, desk, int(is_demo))
        )
        counts = {kind: 0 for kind in ("approved", "information_requested", "declined")}
        for row in rows:
            counts[row["kind"]] = row["total"]
        total = conn.execute(
            """SELECT COUNT(DISTINCT c.id) FROM campus_cases c JOIN case_events e ON c.id=e.case_id
            LEFT JOIN demo_cases d ON d.case_id=c.id WHERE c.service=? AND c.id<>? AND e.desk=?
            AND (d.case_id IS NOT NULL)=? AND e.kind IN ('approved','information_requested','declined')""",
            (service, excluded, desk, int(is_demo)),
        ).fetchone()[0]
        return {**counts, "cases": total, "scope": "Demo records" if is_demo else "Submitted records"}


@dataclass
class WorkingMemory:
    """A bounded scratchpad for ONE analysis, never written to SQLite.

    Only known canonical passage IDs may enter scoped evidence. A planner's
    completed-history fingerprint is used to reject changed plan scope but is
    never returned or persisted. Snapshot contains only public IDs and checks.
    """
    role: str
    service: str | None
    _passages: dict[str, dict] = field(default_factory=dict, repr=False)
    _checks: dict[str, int | bool] = field(default_factory=dict, repr=False)
    _plan_scope: tuple | None = field(default=None, repr=False)

    @property
    def sources(self) -> list[dict]:
        return list(self._passages.values())

    def remember_sources(self, items: list[dict]) -> list[dict]:
        additions = []
        for item in items:
            ident = item.get("id")
            if not isinstance(ident, str) or ident not in POLICIES:
                continue
            canonical = POLICIES[ident]
            if canonical["service"] == self.service and ident not in self._passages:
                self._passages[ident] = canonical
                additions.append(canonical)
        return additions

    def missing(self, intents) -> list[str]:
        have = {p["intent"] for p in self._passages.values()}
        return [intent for intent in intents if intent not in have]

    def observe(self, key: str, value: int | bool) -> None:
        # The controller calls this with fixed, non-identifying check names.
        if type(value) not in (int, bool):
            raise TypeError("Only non-identifying counts and flags may be observed.")
        self._checks[key] = value

    def pin_plan(self, plan: PlanInput) -> None:
        self._plan_scope = (plan.program, plan.semester, tuple(plan.completed))
        self.observe("completed_course_count", len(plan.completed))

    def same_plan_scope(self, proposed: PlanInput) -> bool:
        return self._plan_scope == (proposed.program, proposed.semester, tuple(proposed.completed))

    def snapshot(self) -> dict:
        return {"scope": self.service, "role": self.role, "stored": False,
                "evidence_ids": list(self._passages),
                "evidence_intents": sorted({p["intent"] for p in self._passages.values()}),
                "checks": dict(self._checks)}


def memory_inventory() -> dict:
    """Read-only anonymous counters; never expose feedback tokens or raw cases."""
    with database() as conn:
        conn.executescript(SCHEMA)
        rows = []
        for row in conn.execute("""
            SELECT role, service, COUNT(*) AS episodes,
                   SUM(CASE WHEN rating='helpful' THEN 1 ELSE 0 END) AS helpful,
                   SUM(CASE WHEN rating='unclear' THEN 1 ELSE 0 END) AS unclear
            FROM assistant_episodes GROUP BY role,service ORDER BY role,service
        """):
            if row["role"] not in {"intake", "staff", "planner"} or row["service"] not in SERVICES:
                continue
            record = dict(row)
            record["unrated"] = record["episodes"] - record["helpful"] - record["unclear"]
            record["extended_audit"] = (record["role"] in {"intake", "staff"}
                and record["unclear"] >= 2 and record["unclear"] > record["helpful"])
            rows.append(record)
        totals = {key: sum(r[key] for r in rows) for key in ("episodes", "helpful", "unclear", "unrated")}
        return {"storage": "SQLite", "scope": "Anonymous local feedback", "totals": totals, "groups": rows}
