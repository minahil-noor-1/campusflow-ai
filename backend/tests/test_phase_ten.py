from __future__ import annotations

import csv
import io
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from campusflow.experiments import measure
from campusflow.operations import (CSV_FIELDS, DESKS, OBSERVATION_PATH, ObservationError,
    allocate, day_metrics, feasible_plans, inspect_observations, parse_observations, rank_key,
    score_days, validate_days)
from campusflow.simulation import CampusModel, RunConfig, simulate
import test_phase_three


def records(generator):
    return list(generator)


def report(generator):
    return records(generator)[-1]["report"]


def csv_text(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


class CounterPlanningTests(TestCase):
    def test_budget_enumeration_complete_and_unique(self):
        import itertools
        for budget in (1, 2, 3):
            plans = feasible_plans(budget, DESKS)
            feasible = [tuple(p.get(d,0) for d in DESKS) for p in plans]
            expected = [p for p in itertools.product(range(3), repeat=len(DESKS)) if sum(p)<=budget]
            self.assertEqual(set(feasible),set(expected))
            self.assertEqual(len(set(feasible)),len(feasible))
            self.assertEqual(plans[0], {})
        self.assertEqual(feasible_plans(2, ("finance",)), [{}, {"finance":1}, {"finance":2}])

    def test_targeted_capacity_affects_actual_agents(self):
        base = RunConfig(seed=42, students=24, preset="peak")
        changed=replace(base, capacity_delta=-1, extra_counters={"finance":2,"registrar":1})
        model=CampusModel(changed)
        self.assertEqual(model.offices["finance"].capacity,3)
        self.assertEqual(model.offices["registrar"].capacity,2)
        self.assertEqual(model.offices["library"].capacity,1)
        self.assertEqual(model.offices["identity"].capacity,1)
        trace = list(simulate(changed))
        self.assertEqual(trace[0]["config"]["extra_counters"],changed.extra_counters)
        for frame in trace[1:-1]:
            for office in frame["frame"]["offices"]:
                self.assertLessEqual(len(office["serving"]),office["capacity"])
                self.assertEqual(office["capacity"],model.offices[office["id"]].capacity)
        self.assertTrue(measure(changed)["verified"])

    def test_telemetry_conserves_visits_and_groups(self):
        config=RunConfig(seed=100,students=18,preset="peak",incident="finance_closure")
        result=measure(config,detailed=True)
        telemetry=result["telemetry"]
        self.assertTrue(result["verified"])
        self.assertEqual(sum(d["admitted"] for d in telemetry["desks"].values()),result["queue_samples"])
        self.assertEqual(sum(g["students"] for g in telemetry["gates"].values()),config.students)
        self.assertEqual(sum(g["on_time"] for g in telemetry["gates"].values()),result["on_time"])
        for desk in telemetry["desks"].values():
            self.assertLessEqual(desk["busy_counter_minutes"],desk["open_counter_minutes"])
        blocked=measure(replace(config,incident="registrar_closure"),detailed=True)
        self.assertGreater(blocked["blocked"],0)
        self.assertGreater(blocked["telemetry"]["restricted_sum"],180*(blocked["blocked"]))

    def test_allocation_real_runs_heldout_and_handoff(self):
        base=RunConfig(students=22,preset="peak",incident="none",deadline=65)
        events=records(allocate(base,2,DESKS,2,"deadline"))
        r=events[-1]["report"]
        self.assertEqual(r,report(allocate(base,2,DESKS,2,"deadline")))
        self.assertEqual(r["verification"]["passed"],r["verification"]["total"])
        self.assertTrue(set(r["selection_seeds"]).isdisjoint(r["holdout_seeds"]))
        self.assertEqual(len(r["ranking"]),len(feasible_plans(2,DESKS)))
        self.assertEqual(r["winner"],r["ranking"][0]["id"])
        self.assertEqual(r["ranking"],sorted(r["ranking"],key=lambda row:rank_key(row,"deadline")))
        self.assertEqual(r["recommendation"]["extra_counters"],r["ranking"][0]["plan"])
        self.assertEqual(r["recommendation"]["seed"],base.seed)
        self.assertEqual([e["done"] for e in events if e["kind"]=="progress"],list(range(1,len(r["runs"])+1)))
        self.assertTrue(all(sum(row["plan"].values())<=2 for row in r["ranking"]))

    def test_invalid_invariants_cannot_win(self):
        row = {"verified":True,"completion_pct":100,"on_time_pct":90,"worst_gate_pct":85,
               "restricted_minutes":40,"cost":1,"id":"good"}
        bad = {**row,"verified":False,"on_time_pct":100,"id":"invalid"}
        incomplete = {**row,"completion_pct":50,"restricted_minutes":1,"id":"incomplete"}
        for objective in ("deadline","equity","speed"):
            self.assertLess(rank_key(row,objective),rank_key(bad,objective))
            self.assertLess(rank_key(row,objective),rank_key(incomplete,objective))


class ObservationsTests(TestCase):
    def test_synthetic_dataset_and_csv_roundtrip(self):
        d=inspect_observations(None)
        self.assertEqual((d["fit_days"],d["holdout_days"]),(20,10))
        self.assertEqual(d["total_students"],715)
        self.assertEqual(d["observed_visits"],1997)
        self.assertIn("synthetic",d["source"])
        custom=inspect_observations(csv_text(list(reversed(d["days"]))))
        self.assertEqual(custom["dataset_id"],d["dataset_id"])
        self.assertIn("unverified",custom["source"])

    def test_strict_csv_rejections(self):
        data=inspect_observations(None)["days"]
        for key,value in (("observed_wait","NaN"),("observed_wait","inf"),("observed_on_time",999),
                          ("observed_visits",0),("observed_completed",-1),("students",1),
                          ("day_id","=SUM(1,2)"),("split","train"),("incident","invented"),
                          ("capacity_delta",9)):
            rows=deepcopy(data);rows[0][key]=value
            with self.subTest(field=key,value=value),self.assertRaises(ObservationError):
                parse_observations(csv_text(rows))
        duplicated=deepcopy(data);duplicated[0]["day_id"]=duplicated[-1]["day_id"]
        with self.assertRaises(ObservationError):parse_observations(csv_text(duplicated))
        with self.assertRaises(ObservationError):parse_observations("name,phone\nFake,123")
        with self.assertRaises(ObservationError):parse_observations(csv_text(data[:4]))
        with self.assertRaises(ObservationError):parse_observations(csv_text(data)+"extra,field\n")
        with self.assertRaises(ObservationError):parse_observations(csv_text(data)+','*11+'\n')

    def test_loss_math_and_missing_visit_guard(self):
        day=inspect_observations(None)["days"][0]
        base={"students":day["students"],"queue_samples":day["observed_visits"],
              "mean_wait":day["observed_wait"]+3,"on_time":day["observed_on_time"],
              "completed":day["observed_completed"],"seed":123,"verified":True}
        result=day_metrics(day,[base])
        self.assertAlmostEqual(result["loss"],.01)
        self.assertAlmostEqual(score_days([result])["metrics"]["wait"]["mae"],3)
        missing=day_metrics(day,[{**base,"queue_samples":0}])
        self.assertIsNone(missing["loss"])
        self.assertFalse(score_days([missing])["verified"])

    def test_fit_selection_ignores_holdout_outcomes_and_ids(self):
        dataset=inspect_observations(None)
        # 3+3 days are sufficient to exercise every grid combination in a
        # fast regression. Change all holdout outcomes AND their day IDs.
        sample=[*dataset["days"][:3],*dataset["days"][-3:]]
        subset=inspect_observations(csv_text(sample))
        r=report(validate_days(subset,1))
        changed=deepcopy(sample)
        for row in changed:
            if row["split"]=="holdout":
                row.update(day_id="A-"+row["day_id"],observed_wait=240.,observed_on_time=0,observed_completed=0)
        other=report(validate_days(inspect_observations(csv_text(changed)),1))
        self.assertEqual(r["selected"],other["selected"])
        self.assertEqual(r["grid"],other["grid"])
        self.assertNotEqual(r["holdout_fitted"]["loss"],other["holdout_fitted"]["loss"])
        ids={d["day_id"] for d in subset["days"] if d["split"]=="fit"}
        fit_seeds={s for key,values in r["seeds"].items() if key in ids for s in values}
        holdout_seeds={s for key,values in r["seeds"].items() if key not in ids for s in values}
        self.assertTrue(fit_seeds.isdisjoint(holdout_seeds))
        self.assertEqual(r["total_runs"],42)

    def test_full_demo_validation_reproducible_and_honestly_labeled(self):
        d=inspect_observations(None)
        r=report(validate_days(d,1))
        self.assertEqual(r["total_runs"],260)
        self.assertEqual(len(r["grid"]),12)
        self.assertTrue(r["holdout_fitted"]["verified"])
        self.assertEqual(r["selected"],{k:r["grid"][0][k] for k in ("service_scale","pace_scale")})
        self.assertLess(r["holdout_fitted"]["loss"],r["holdout_baseline"]["loss"])
        self.assertEqual(r["dataset"]["source"],"synthetic demonstration")
        self.assertEqual({d["split"] for d in r["holdout_baseline"]["days"]},{"holdout"})
        self.assertEqual({d["split"] for d in r["grid"][0]["days"]},{"fit"})


class PhaseTenAPI(IsolatedAsyncioTestCase):
    asyncSetUp=test_phase_three.ServiceTests.asyncSetUp

    async def test_allocation_stream_and_map_replay(self):
        response=await self.client.post("/api/operations/allocate",json={"scenario":{"students":12,"incident":"none"},"budget":1,
            "eligible":["finance"],"repeats":2})
        self.assertEqual(response.status_code,200,response.text)
        events=[json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[0]["kind"],"start")
        self.assertEqual(events[-1]["kind"],"result")
        r=events[-1]["report"]
        self.assertEqual(len(r["ranking"]),2)
        replay=await self.client.post("/api/runs",json=r["recommendation"])
        self.assertEqual(replay.status_code,200,replay.text[:500])
        trace=[json.loads(line) for line in replay.text.splitlines()]
        self.assertEqual(trace[0]["config"]["extra_counters"],r["recommendation"]["extra_counters"])
        self.assertEqual(trace[-1]["kind"],"end")
        for invalid in ({"finance":3},{"identity":1},{"finance":2,"library":2},{"finance":True}):
            res=await self.client.post("/api/runs",json={"extra_counters":invalid})
            self.assertEqual(res.status_code,422,res.text)
        for invalid in ({"eligible":["finance","finance"]},{"budget":4},{"repeats":1},{"eligible":["helpdesk"]}):
            res=await self.client.post("/api/operations/allocate",json=invalid)
            self.assertEqual(res.status_code,422,res.text)

    async def test_import_file_preview_conflict_and_validation(self):
        response=await self.client.get("/api/operations/observations.csv")
        self.assertEqual(response.status_code,200)
        rows=parse_observations(response.text)
        raw=csv_text([*rows[:3],*rows[-3:]])
        preview=await self.client.post("/api/operations/observations/inspect",json={"csv":raw})
        self.assertEqual(preview.status_code,200)
        d=preview.json()
        self.assertEqual((d["fit_days"],d["holdout_days"]),(3,3))
        invalid=await self.client.post("/api/operations/observations/inspect",json={"csv":"bad"})
        self.assertEqual(invalid.status_code,422)
        conflict=await self.client.post("/api/operations/validate",json={"csv":raw,"dataset_id":"0"*64})
        self.assertEqual(conflict.status_code,409)
        valid=await self.client.post("/api/operations/validate",json={"csv":raw,"dataset_id":d["dataset_id"],"repeats":2})
        self.assertEqual(valid.status_code,200)
        report=json.loads(valid.text.splitlines()[-1])["report"]
        self.assertEqual(report["total_runs"],84)
        self.assertEqual(report["dataset"]["dataset_id"],d["dataset_id"])
        self.assertEqual(len(report["holdout_fitted"]["days"]),3)
        self.assertFalse((Path(self.temp.name)/"operations_observations.csv").exists())

    async def test_health_and_offline_mcp_hotfix_retained(self):
        self.assertEqual((await self.client.get("/api/health")).json()["phase"],10)
        result=await self.client.post("/api/services/policy",json={"text":"What documents are required when checking out a projector?",
            "service":"equipment_loan","method":"hybrid"})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["transport"],"MCP over stdio")
        self.assertEqual(result.json()["retrieval"],"Offline LSA + BM25 hybrid")
