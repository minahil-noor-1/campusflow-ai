"""Mine observed case event logs, not simulated counts or invented durations."""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median
from .case_store import database, active_desk, due_at
from .service_catalog import DESKS, SERVICES


def time_value(value):
    return datetime.fromisoformat(value)


def hours(start,end):
    return max(0.0,(end-start).total_seconds()/3600)


def replay(route, state, step, events):
    """Replay approval and reply semantics, including expected forwarding and resolution.
    Returns violations by kind and observed elapsed time between stage events.
    """
    violations=set()
    pos=0; status="new"; expected=None; previous=None; stage_start=None
    wait_start=None; stage_review=0.; reviews=[]; waiting=[]; approvals=[]
    transitions=[]; info=0
    for e in events:
        kind,desk=e["kind"],e["desk"]
        at=time_value(e["at"])
        if previous and at<previous: violations.add("Non-monotonic event time")
        previous=at
        if kind=="submitted":
            if status!="new" or not route or desk!=route[0]: violations.add("Invalid submission")
            status="review"; stage_start=at; stage_review=0.
            continue
        was_expected=expected is not None
        if expected:
            expected_kind,expected_desk=expected
            if kind!=expected_kind or desk!=expected_desk:
                violations.add("Missing or incorrect handoff")
            expected=None
        if kind=="forwarded":
            if not was_expected: violations.add("Unexpected forward")
            if status!="review" or pos>=len(route) or desk!=route[pos]:
                violations.add("Invalid forward")
            stage_start=at; stage_review=0.
            continue
        if kind=="resolved":
            if not was_expected: violations.add("Unexpected resolution")
            if status!="resolved" or not route or desk!=route[-1]: violations.add("Invalid resolution")
            continue
        if pos>=len(route) or desk!=route[pos]:
            violations.add("Action at wrong desk")
            continue
        if kind=="information_requested" and status=="review":
            if stage_start: stage_review+=hours(stage_start,at)
            wait_start=at;status="waiting";info+=1
        elif kind=="student_reply" and status=="waiting":
            if wait_start: waiting.append((desk,hours(wait_start,at)))
            wait_start=None; stage_start=at; status="review"
        elif kind in {"approved","declined"} and status=="review":
            if stage_start: stage_review+=hours(stage_start,at)
            reviews.append((desk,stage_review));stage_start=None;stage_review=0.
            if kind=="approved":
                approvals.append(desk);pos+=1
                if pos==len(route):
                    status="resolved";expected=("resolved",desk)
                else:
                    status="review";expected=("forwarded",route[pos])
                    transitions.append((desk,route[pos]))
            else:
                status="declined"
        else:
            violations.add("Invalid lifecycle transition")
    if expected:violations.add("Missing terminal or forwarding event")
    if (status,pos)!=(state,step): violations.add("Stored state differs from replay")
    return {"violations":sorted(violations),"reviews":reviews,"waiting":waiting,"approvals":approvals,"transitions":transitions,"information_requests":info}


def report(scope="demo"):
    now=datetime.now(timezone.utc)
    desks={d:{"id":d,"name":n,"review":0,"waiting":0,"overdue":0,"completed_reviews":0,"requests_for_info":0,
              "review_samples":[],"reply_samples":[]} for d,n in DESKS.items()}
    variants=Counter(); flows=Counter(); violations=Counter(); states=Counter(); closure=[]; resolved_total=0; on_time=0
    services=defaultdict(lambda:{"cases":0,"resolved":0,"active":0,"overdue":0,"rework":0})
    with database() as conn:
        # The two reads share a consistent SQLite snapshot.
        conn.execute("BEGIN")
        scope_clause = "d.case_id IS NOT NULL" if scope=="demo" else "d.case_id IS NULL"
        cases=conn.execute(f"""SELECT c.id,c.service,c.route,c.step,c.status,c.opened_at,c.updated_at
          FROM campus_cases c LEFT JOIN demo_cases d ON d.case_id=c.id WHERE {scope_clause} ORDER BY c.id""").fetchall()
        events=defaultdict(list)
        for e in conn.execute(f"""SELECT e.case_id,e.kind,e.desk,e.at FROM case_events e
          JOIN campus_cases c ON c.id=e.case_id LEFT JOIN demo_cases d ON d.case_id=c.id
          WHERE {scope_clause} ORDER BY e.seq"""):
            events[e["case_id"]].append(e)
        bad=0; event_count=0; info_cases=0
        for row in cases:
            route=json.loads(row["route"]); state=row["status"]; states[state]+=1
            service=services[row["service"]];service["cases"]+=1
            due=due_at(row)
            active=state in {"review","waiting"}
            if active:
                desk=active_desk(row);overdue=now>due
                desks[desk][state]+=1;desks[desk]["overdue"]+=int(overdue)
                service["active"]+=1;service["overdue"]+=int(overdue)
            elif state=="resolved":
                resolved_total+=1;service["resolved"]+=1
                elapsed=hours(time_value(row["opened_at"]),time_value(row["updated_at"]))
                closure.append(elapsed);on_time+=int(time_value(row["updated_at"])<=due)
            trace=events[row["id"]];event_count+=len(trace)
            replayed=replay(route,state,row["step"],trace)
            if route!=SERVICES[row["service"]]["route"]:
                replayed["violations"].append("Stored route differs from current catalog")
            if replayed["violations"]:
                bad+=1;violations.update(set(replayed["violations"]))
                continue
            for desk,duration in replayed["reviews"]:
                desks[desk]["completed_reviews"]+=1; desks[desk]["review_samples"].append(duration)
            for desk,duration in replayed["waiting"]: desks[desk]["reply_samples"].append(duration)
            for e in trace:
                if e["kind"]=="information_requested":desks[e["desk"]]["requests_for_info"]+=1
            if replayed["information_requests"]:
                info_cases+=1;service["rework"]+=1
            flows.update(replayed["transitions"])
            variants[(row["service"],tuple(replayed["approvals"]),state)]+=1
    for desk in desks.values():
        sample=desk.pop("review_samples");replies=desk.pop("reply_samples")
        desk["review_samples"]=len(sample);desk["reply_samples"]=len(replies)
        desk["median_review_hours"]=round(median(sample),3) if sample else None
        desk["median_reply_hours"]=round(median(replies),3) if replies else None
    n=len(cases)
    return {"scope":scope,"cases":n,"events":event_count,"states":dict(states),
            "conforming":n-bad,"nonconforming":bad,"violations":[{"reason":k,"count":v} for k,v in violations.most_common()],
            "rework_cases":info_cases,"resolved_on_time":on_time,"resolved_total":resolved_total,
            "median_resolution_hours":round(median(closure),3) if closure else None,
            "desks":sorted(desks.values(),key=lambda x:(-x["overdue"],-x["review"], x["name"])),
            "flows":[{"from":a,"to":b,"count":count} for (a,b),count in flows.most_common()],
            "variants":[{"service":s,"approvals":list(route),"status":state,"count":count} for (s,route,state),count in variants.most_common()],
            "services":[{"id":s,"name":SERVICES[s]["name"],**row} for s,row in sorted(services.items(),key=lambda x:(-x[1]["overdue"],x[0]))],
            "note":"Elapsed review time excludes intervals awaiting a student reply; it is not active staff labour. Invalid traces are excluded from timing, handoff and variant statistics. Demo and submitted records are separate."}
