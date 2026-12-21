from __future__ import annotations

import hashlib
import json
import os
import random
import tempfile
from dataclasses import replace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch

from campusflow.campus import WORKFLOW, allowed, service_at
from campusflow.evaluation import DATA, LABELS, run_evaluation
from campusflow.experiments import compare, measure, sensitivity, calibrate, paired_difference, verify_tick
from campusflow.qlearning import ALPHA, GAMMA, Controller, digest, load_policy, train, validate_policy, policy_path
from campusflow.simulation import CampusModel, RunConfig, simulate
import test_phase_three


class QLearningTests(TestCase):
    def test_update_equation_and_terminal(self):
        controller = Controller({"next":{"library":{"q":3.0,"visits":2}}}, training=True)
        controller.transition("start","finance",-1,"next",["library"])
        self.assertAlmostEqual(controller.table["start"]["finance"]["q"], ALPHA*(-1+GAMMA*3))
        controller.transition("end","registrar",10,None,[])
        self.assertAlmostEqual(controller.table["end"]["registrar"]["q"], ALPHA*10)
        self.assertEqual(controller.table["end"]["registrar"]["visits"],1)

    def test_training_reproducible_and_values_change(self):
        first=train(12,710000)
        second=train(12,710000)
        self.assertEqual(first,second)
        self.assertEqual(first["id"],digest(first["table"]))
        self.assertTrue(any(entry["q"]!=0 for row in first["table"].values() for entry in row.values()))
        self.assertTrue(any(entry["visits"]>1 for row in first["table"].values() for entry in row.values()))
        self.assertEqual(len(first["training_runs"]),12)

    def test_bundled_policy_safe_frozen_and_trace_is_real(self):
        policy=validate_policy(load_policy())
        before=json.dumps(policy["table"],sort_keys=True)
        for incident in ("none","finance_closure","library_closure","registrar_closure"):
            config=RunConfig(strategy="qlearning",incident=incident,students=24,seed=910000,preset="peak")
            trace=list(simulate(config,policy=policy))
            self.assertEqual(trace[0]["policy_id"],policy["id"])
            approvals={s["id"]:[] for s in trace[0]["profiles"]}
            for row in trace[1:-1]:
                for event in row["events"]:
                    if event["kind"]=="approved":
                        self.assertTrue(allowed(event["office"],approvals[event["student"]]))
                        approvals[event["student"]].append(service_at(event["office"]))
                    if event.get("q_trace"):
                        q=event["q_trace"]
                        options=q["actions"]
                        self.assertEqual(sum(a["selected"] for a in options),1)
                        selected=next(a for a in options if a["selected"])
                        self.assertEqual(selected["office"],q["selected"])
                        self.assertTrue(allowed(selected["office"],approvals[event["student"]]))
                        if q["method"]=="learned value":
                            self.assertEqual(selected["q"],max(a["q"] for a in options if a["q"] is not None))
            result=measure(config,policy)
            self.assertTrue(result["verified"],result["violations"])
            self.assertEqual(result["students"],result["completed"]+result["blocked"]+result["unfinished"])
            self.assertGreater(result["learned_decisions"],0)
        self.assertEqual(before,json.dumps(policy["table"],sort_keys=True))

    def test_unseen_state_has_explicit_fallback(self):
        controller=Controller({},identity="test")
        action,trace=controller.choose("unseen",["finance","library"],{"finance":8,"library":4})
        self.assertEqual(action,"library")
        self.assertIn("fallback",trace["method"])
        self.assertFalse(controller.table)

    def test_training_seed_overlap_is_disclosed(self):
        policy=load_policy()
        result=compare(RunConfig(seed=policy["seed_start"],students=4),1,("adaptive","qlearning"),policy)
        self.assertTrue(result["training_overlap"])
        self.assertIsNone(result["paired"][0]["interval"])


class ModelEvaluationTests(TestCase):
    def test_parameter_sweep_matches_baseline(self):
        config=RunConfig(seed=77,students=14,incident="none",strategy="adaptive")
        data=sensitivity(config,"service_scale",2,("static","adaptive"))
        self.assertEqual(data["total_runs"],16)
        baseline=next(level for level in data["levels"] if level["value"]==1)
        self.assertEqual(baseline["runs"],compare(config,2,("static","adaptive"))["runs"])
        self.assertTrue(all(level["seeds"]==[77,78] for level in data["levels"]))
        # A multiplier changes actual durations, not just report labels.
        slow=CampusModel(replace(config,service_scale=1.5))
        normal=CampusModel(config)
        self.assertEqual([s.profile.arrival for s in slow.students],[s.profile.arrival for s in normal.students])
        self.assertGreater(slow.students[0].profile.durations["finance"],normal.students[0].profile.durations["finance"])
        self.assertGreater(CampusModel(replace(config,capacity_delta=1)).offices["finance"].capacity,normal.offices["finance"].capacity)

    def test_invariant_checker_detects_bad_state(self):
        model=CampusModel(RunConfig(students=4))
        model.students[0].approvals=["registrar"]
        failures=set()
        verify_tick(model,failures)
        self.assertIn("registrar granted without prerequisites",failures)

    def test_paired_statistic(self):
        rows=[{"seed":1,"strategy":"adaptive","on_time":5,"students":10},
              {"seed":2,"strategy":"adaptive","on_time":4,"students":10},
              {"seed":1,"strategy":"qlearning","on_time":7,"students":10},
              {"seed":2,"strategy":"qlearning","on_time":6,"students":10}]
        result=paired_difference(rows,("adaptive","qlearning"))[0]
        self.assertEqual(result["delta_pp"],20)
        self.assertEqual(result["interval"],[20,20])
        self.assertEqual(result["pairs"],2)

    def test_calibration_uses_separate_seeds_and_ranks_grid(self):
        result=calibrate(RunConfig(seed=100,students=8),2,"adaptive",4,80)
        self.assertEqual(len(result["grid"]),12)
        self.assertEqual(result["calibration_seeds"],[100,101])
        self.assertEqual(result["holdout_seeds"],[10100,10101])
        self.assertEqual(result["grid"][0]["loss"],min(r["loss"] for r in result["grid"]))
        self.assertTrue(all(r["verified"] for r in result["holdout"]["runs"]))

    def test_benchmark_metrics_and_fixtures(self):
        result=run_evaluation()
        route=result["routing"]
        self.assertEqual(len(route["labels"]),37)
        self.assertEqual(sum(sum(row) for row in route["matrix"]),len(DATA["routing"]))
        self.assertAlmostEqual(route["accuracy"],sum(r["correct"] for r in route["cases"])/len(route["cases"]),places=4)
        self.assertLess(route["accuracy"],1.0) # honest benchmark includes difficult paraphrases
        self.assertEqual(result["retrieval"]["answerable"],96)
        self.assertTrue(all(c["canonical"] for c in result["retrieval"]["cases"]))
        self.assertEqual(result["planning"]["accuracy"],1.0)
        self.assertEqual(result["planning"]["verified_alternatives"],result["planning"]["alternatives"])


class PhaseSevenApiTests(IsolatedAsyncioTestCase):
    asyncSetUp=test_phase_three.ServiceTests.asyncSetUp

    async def test_lab_routes_and_policy_activation(self):
        bundled=(await self.client.get("/api/lab/policy")).json()
        response=await self.client.post("/api/lab/train",json={"episodes":20,"seed_start":711000})
        self.assertEqual(response.status_code,200,response.text)
        trained=response.json()
        self.assertEqual(trained["origin"],"locally trained")
        self.assertNotEqual(bundled["id"],trained["id"])
        self.assertTrue(policy_path().is_file())
        table=(await self.client.get("/api/lab/policy/table")).json()
        self.assertEqual(trained["id"],digest(table["table"]))
        response=await self.client.post("/api/runs",json={"strategy":"qlearning","policy_id":bundled["id"]})
        self.assertEqual(response.status_code,409)
        response=await self.client.post("/api/runs",json={"strategy":"qlearning","students":4,"policy_id":trained["id"]})
        self.assertEqual(response.status_code,200)
        self.assertEqual(json.loads(response.text.splitlines()[0])["policy_id"],trained["id"])
        reset=(await self.client.post("/api/lab/policy/reset",json={})).json()
        self.assertEqual(reset["id"],bundled["id"])
        self.assertFalse(policy_path().is_file())

    async def test_sweep_calibration_and_benchmark_api(self):
        for path,payload in [
            ("/api/lab/sensitivity",{"factor":"capacity_delta","repeats":1,"strategies":["adaptive","qlearning"]}),
            ("/api/lab/calibration",{"repeats":1,"target_wait":5,"target_on_time":80})]:
            response=await self.client.post(path,json=payload)
            self.assertEqual(response.status_code,200,response.text)
        response=await self.client.get("/api/lab/agents")
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()["routing"]["matrix"]),37)
        response=await self.client.get("/api/lab/policy/heldout")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()["total_runs"],48)
        self.assertTrue(all(not g["training_overlap"] for g in response.json()["groups"]))

    async def test_invalid_experiment_inputs_are_rejected(self):
        for path,payload in [
            ("/api/lab/train",{"episodes":301}),
            ("/api/lab/train",{"episodes":20,"seed_start":42}),
            ("/api/lab/sensitivity",{"strategies":["adaptive","adaptive"]}),
            ("/api/lab/calibration",{"target_on_time":101}),
            ("/api/experiments",{"capacity_delta":-2}),
            ("/api/runs",{"service_scale":0})]:
            self.assertEqual((await self.client.post(path,json=payload)).status_code,422)
