from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

from .campus import ROOT
from .service_catalog import DESKS, SERVICES, PlanInput, suggest_plan, validate_plan

SCHEMA = """
CREATE TABLE IF NOT EXISTS campus_cases (
    id TEXT PRIMARY KEY, receipt_hash TEXT NOT NULL,
    student_name TEXT NOT NULL, student_ref TEXT NOT NULL,
    service TEXT NOT NULL, details TEXT NOT NULL, plan TEXT,
    route TEXT NOT NULL, step INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'review', version INTEGER NOT NULL DEFAULT 1,
    opened_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL,
    kind TEXT NOT NULL, desk TEXT, note TEXT NOT NULL, at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES campus_cases(id)
);
CREATE TABLE IF NOT EXISTS demo_cases (
    case_id TEXT PRIMARY KEY REFERENCES campus_cases(id)
);
CREATE INDEX IF NOT EXISTS case_events_by_case ON case_events(case_id, seq);
"""


def runtime_dir() -> Path:
    return Path(os.environ.get("CAMPUSFLOW_RUNTIME", str(ROOT / "runtime"))).resolve()


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def receipt_hash(receipt: str) -> str:
    return hashlib.sha256(receipt.encode("utf-8")).hexdigest()


@contextmanager
def database(*, write: bool = False):
    folder = runtime_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "campus-cases.sqlite3", timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn


def record_event(conn: sqlite3.Connection, case_id: str, kind: str, desk: str | None, note: str, at: str) -> None:
    conn.execute(
        "INSERT INTO case_events(case_id,kind,desk,note,at) VALUES(?,?,?,?,?)",
        (case_id, kind, desk, note, at),
    )


def read_row(conn: sqlite3.Connection, case_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM campus_cases WHERE id=?", (case_id.upper(),)).fetchone()
    if row is None:
        raise HTTPException(404, "Case or receipt was not found.")
    return row


def active_desk(row: sqlite3.Row) -> str | None:
    route = json.loads(row["route"])
    return route[row["step"]] if row["step"] < len(route) else None


def due_at(row: sqlite3.Row) -> datetime:
    return datetime.fromisoformat(row["opened_at"]) + timedelta(hours=SERVICES[row["service"]]["target_hours"])


def view_case(conn: sqlite3.Connection, row: sqlite3.Row, *, include_events: bool = True) -> dict:
    result = {key: row[key] for key in (
        "id", "student_name", "student_ref", "service", "details", "step",
        "status", "version", "opened_at", "updated_at",
    )}
    target = due_at(row)
    active = row["status"] in {"review", "waiting"}
    result.update(
        due_at=target.isoformat(), overdue=active and datetime.now(timezone.utc) > target,
        is_demo=conn.execute("SELECT 1 FROM demo_cases WHERE case_id=?", (row["id"],)).fetchone() is not None,
        route=json.loads(row["route"]), desk=active_desk(row) if row["status"] in {"review", "waiting"} else None,
        plan=json.loads(row["plan"]) if row["plan"] else None,
    )
    if include_events:
        result["events"] = [
            dict(event) for event in conn.execute(
                "SELECT seq,kind,desk,note,at FROM case_events WHERE case_id=? ORDER BY seq", (row["id"],)
            )
        ]
    return result


def create_case(name: str, reference: str, service: str, details: str, plan: dict | None) -> dict:
    case_id = "CF-" + uuid.uuid4().hex[:12].upper()
    receipt = secrets.token_urlsafe(24)
    opened = timestamp()
    route = SERVICES[service]["route"]
    with database(write=True) as conn:
        conn.execute(
            """INSERT INTO campus_cases
            (id,receipt_hash,student_name,student_ref,service,details,plan,route,opened_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (case_id, receipt_hash(receipt), name, reference, service, details,
             json.dumps(plan) if plan else None, json.dumps(route), opened, opened),
        )
        record_event(conn, case_id, "submitted", route[0], f"Routed to {DESKS[route[0]]}.", opened)
        return {"case": view_case(conn, read_row(conn, case_id)), "receipt": receipt}


def verify_receipt(row: sqlite3.Row, receipt: str | None) -> None:
    if not receipt or not secrets.compare_digest(receipt_hash(receipt), row["receipt_hash"]):
        raise HTTPException(404, "Case or receipt was not found.")


def track_case(case_id: str, receipt: str | None) -> dict:
    with database() as conn:
        row = read_row(conn, case_id)
        verify_receipt(row, receipt)
        return view_case(conn, row)


def list_desk(desk: str, status: str, scope: str, search: str, page: int = 1, limit: int = 30) -> dict:
    search = search.strip().casefold()
    now = datetime.now(timezone.utc)
    counts = dict(review=0, waiting=0, resolved=0, declined=0, overdue=0)
    matches = []
    with database() as conn:
        for row in conn.execute(
            """SELECT c.*, demo.case_id IS NOT NULL AS is_demo
            FROM campus_cases c LEFT JOIN demo_cases demo ON c.id=demo.case_id""",
        ):
            if scope != "all" and bool(row["is_demo"]) != (scope == "demo"):
                continue
            state = row["status"]
            route = json.loads(row["route"])
            assigned = route[-1] if state == "resolved" else route[row["step"]]
            if assigned != desk:
                continue
            service_name = SERVICES[row["service"]]["name"]
            if search not in " ".join((row["id"], row["student_name"], row["student_ref"], service_name)).casefold():
                continue
            due = due_at(row)
            active = state in {"review", "waiting"}
            overdue = active and now > due
            counts[state] += 1
            counts["overdue"] += overdue
            if status == "all" or (status == "active" and active) or (status == "overdue" and overdue) or status == state:
                matches.append((not overdue, due, row["id"], row))
        matches.sort()
        pages = max(1, (len(matches)+limit-1)//limit)
        page = min(page, pages)
        offset = (page-1)*limit
        return {"cases": [view_case(conn, row) for _, _, _, row in matches[offset:offset+limit]],
                "summary": counts, "total": len(matches), "page": page, "pages": pages, "limit": limit}


def seed_demo_cases() -> dict:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    sample_plan = suggest_plan(PlanInput())
    plan = json.dumps({"input": sample_plan.model_dump(), "report": validate_plan(sample_plan)})
    added = 0
    with database(write=True) as conn:
        for index, service in enumerate(SERVICES.values(), 1):
            route = service["route"]
            checklist = ", ".join(service["checklist"])
            samples = [
                ("review", 0, 3), ("review", 0, service["target_hours"] + 12),
                ("review", len(route) - 1, 18), ("waiting", 0, 21),
                ("waiting", len(route) - 1, service["target_hours"] + 4),
                ("resolved", len(route), 50), ("resolved", len(route), 110),
                ("declined", len(route) - 1, 58),
                ("review", 0, 1), ("review", len(route) - 1, service["target_hours"] + 30),
                ("waiting", 0, 6), ("waiting", len(route) - 1, 120),
                ("resolved", len(route), 12), ("resolved", len(route), 36),
                ("declined", 0, 25), ("review", min(1, len(route)-1), 8),
            ]
            for number, (status, step, age) in enumerate(samples, 1):
                ident = f"CF-DE40{index:04X}{number:04X}"
                opened = now - timedelta(hours=age)
                updated = opened + timedelta(minutes=step * 22 + (25 if status != "review" else 0))
                activity = conn.execute(
                    """INSERT OR IGNORE INTO campus_cases
                    (id,receipt_hash,student_name,student_ref,service,details,plan,route,step,status,version,opened_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (ident, receipt_hash(secrets.token_urlsafe(24)), f"Demo Student {index:02d}-{number}",
                     f"DEMO-{index:02d}{number:02d}", service["id"],
                     f"Synthetic {service['name'].lower()} case for the demo term. "
                     f"Scenario {number}: " + {
                         "review": "Awaiting review at assigned desk.",
                         "waiting": "Additional information requested by reviewer.",
                         "resolved": "All assigned reviews completed.",
                         "declined": "Review declined with recorded reason.",
                     }[status] + f" Review checklist: {checklist}.",
                     plan if service["id"] == "semester_plan" else None, json.dumps(route), step, status,
                     1 + step + int(status in {"waiting", "declined"}), opened.isoformat(), updated.isoformat()),
                )
                if not activity.rowcount:
                    continue
                conn.execute("INSERT INTO demo_cases(case_id) VALUES(?)", (ident,))
                added += 1
                record_event(conn, ident, "submitted", route[0], f"Demo case routed to {DESKS[route[0]]}.", opened.isoformat())
                for stage, desk in enumerate(route[:step]):
                    at = (opened + timedelta(minutes=(stage + 1) * 22)).isoformat()
                    record_event(conn, ident, "approved", desk, "Demo reviewer verified this stage.", at)
                    if stage + 1 < len(route):
                        record_event(conn, ident, "forwarded", route[stage + 1], "Forwarded to the next desk.", at)
                if status == "resolved":
                    record_event(conn, ident, "resolved", route[-1], "All demo reviews completed.", updated.isoformat())
                elif status == "waiting":
                    record_event(conn, ident, "information_requested", route[step],
                                 f"Please confirm the following: {checklist}.", updated.isoformat())
                elif status == "declined":
                    record_event(conn, ident, "declined", route[step], "The demo case is missing required evidence.", updated.isoformat())
        total = conn.execute("SELECT COUNT(*) FROM demo_cases").fetchone()[0]
    return {"added": added, "total": total}


def review_case(case_id: str, desk: str, action: str, note: str, version: int) -> dict:
    with database(write=True) as conn:
        row = read_row(conn, case_id)
        if row["version"] != version or row["status"] != "review" or desk != active_desk(row):
            raise HTTPException(409, "The case has moved or changed. Refresh the queue.")
        step = row["step"]
        route = json.loads(row["route"])
        when = timestamp()
        if action == "request_info":
            status, kind = "waiting", "information_requested"
        elif action == "decline":
            status, kind = "declined", "declined"
        else:
            step += 1
            status, kind = ("resolved" if step == len(route) else "review"), "approved"
        conn.execute(
            "UPDATE campus_cases SET status=?,step=?,version=version+1,updated_at=? WHERE id=?",
            (status, step, when, row["id"]),
        )
        record_event(conn, row["id"], kind, desk, note, when)
        if action == "approve" and status == "review":
            record_event(conn, row["id"], "forwarded", route[step], f"Forwarded to {DESKS[route[step]]}.", when)
        if status == "resolved":
            record_event(conn, row["id"], "resolved", desk, "All assigned reviews completed.", when)
        return view_case(conn, read_row(conn, row["id"]))


def reply_to_case(case_id: str, receipt: str | None, note: str, version: int) -> dict:
    with database(write=True) as conn:
        row = read_row(conn, case_id)
        verify_receipt(row, receipt)
        if row["version"] != version or row["status"] != "waiting":
            raise HTTPException(409, "The case has changed. Refresh your case before replying.")
        when = timestamp()
        conn.execute(
            "UPDATE campus_cases SET status='review',version=version+1,updated_at=? WHERE id=?",
            (when, row["id"]),
        )
        record_event(conn, row["id"], "student_reply", active_desk(row), note, when)
        return view_case(conn, read_row(conn, row["id"]))
