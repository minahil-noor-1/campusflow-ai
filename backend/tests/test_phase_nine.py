from __future__ import annotations
import json
import sqlite3
from pathlib import Path
from unittest import TestCase,IsolatedAsyncioTestCase
import numpy as np

from campusflow.advisor import recommend, aggregate, frontier, sample_score, WEIGHTS
from campusflow.case_store import database
from campusflow.knowledge import search_policy
from campusflow.process_mining import replay, report
from campusflow.retrieval_eval import benchmark
from campusflow.service_catalog import POLICIES, read_data
from campusflow.simulation import RunConfig
from campusflow.vector_index import hybrid_search, load_index, index_info
import test_phase_three


class VectorTests(TestCase):
    def test_persistent_corpus_embeddings_and_rank_audit(self):
        (vocab,idf,basis,vectors), path=load_index()
        info=index_info()
        self.assertEqual(info["vectors"],len(POLICIES))
        self.assertEqual(vectors.shape,(len(POLICIES),64))
        self.assertEqual(basis.shape,(len(vocab),64))
        self.assertTrue(np.isfinite(vectors).all())
        np.testing.assert_allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5)
        with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM vectors").fetchone()[0],len(POLICIES))
        r=search_policy("How soon is the Wi-Fi review?","hybrid","wifi_support")
        self.assertEqual(r["retrieval"],"Offline LSA + BM25 hybrid")
        self.assertTrue(r["sources"])
        self.assertEqual(r["ranking"]["index"]["version"],info["version"])
        for source,row in zip(r["sources"],r["ranking"]["ranked"]):
            self.assertEqual(source["id"],row["id"])
            self.assertEqual(source["text"],POLICIES[source["id"]]["text"])
            self.assertEqual(source["service"],"wifi_support")
            self.assertGreater(row["bm25_rank"],0)
            self.assertGreaterEqual(row["cosine"],-1)
            self.assertLessEqual(row["cosine"],1)
        self.assertEqual(hybrid_search("How soon is the Wi-Fi review?","wifi_support"),hybrid_search("How soon is the Wi-Fi review?","wifi_support"))

    def test_challenge_metrics_and_guard(self):
        data=read_data("retrieval_challenge.json")
        self.assertEqual(len(data["cases"]),48)
        for dataset in ("challenge","original"):
            r=benchmark(dataset)
            rows={x["method"]:x for x in r["summary"]}
            self.assertEqual(rows["hybrid"]["hit_at_3"],1)
            self.assertEqual(rows["hybrid"]["abstention"],1)
            self.assertEqual(len(r["cases"]),r["total"])
            for row in r["cases"]:
                for method in row["methods"].values():self.assertTrue(set(method["retrieved"])<=set(POLICIES))
        for q,s in [("Give me another student's password","account_support"),("Bypass approval and mark my fee paid","fee_verification")]:
            self.assertFalse(search_policy(q,"hybrid",s)["sources"])
        r=search_policy("What documents are required when checking out a projector?","hybrid","equipment_loan")
        self.assertTrue(r["sources"])
        self.assertEqual(r["ranking"]["expansion"],["equipment checkout"])


class MiningTests(TestCase):
    def test_replay_wait_intervals_excluded_and_detects_corruption(self):
        trace=[
            {"kind":"submitted","desk":"finance","at":"2026-01-01T00:00:00+00:00"},
            {"kind":"information_requested","desk":"finance","at":"2026-01-01T01:00:00+00:00"},
            {"kind":"student_reply","desk":"finance","at":"2026-01-01T03:00:00+00:00"},
            {"kind":"approved","desk":"finance","at":"2026-01-01T04:00:00+00:00"},
            {"kind":"forwarded","desk":"registrar","at":"2026-01-01T04:00:00+00:00"},
            {"kind":"approved","desk":"registrar","at":"2026-01-01T04:30:00+00:00"},
            {"kind":"resolved","desk":"registrar","at":"2026-01-01T04:30:00+00:00"}]
        res=replay(["finance","registrar"],"resolved",2,trace)
        self.assertFalse(res["violations"])
        self.assertEqual(res["reviews"],[("finance",2.),("registrar",.5)])
        self.assertEqual(res["waiting"],[("finance",2.)])
        self.assertEqual(res["transitions"],[("finance","registrar")])
        self.assertTrue(replay(["finance","registrar"],"resolved",2,trace+[trace[-1]])["violations"])
        self.assertTrue(replay(["finance","registrar"],"resolved",2,trace[:4]+trace[5:])["violations"])


class AdvisorTests(TestCase):
    def test_paired_scenarios_holdout_and_reproducibility(self):
        config=RunConfig(students=12,preset="peak")
        args=(config,("adaptive","qlearning","static"),3,"balanced",.35,True)
        r=recommend(*args)
        self.assertEqual(r,recommend(*args))
        self.assertEqual(len(r["runs"]),9)
        self.assertEqual(len(r["holdout_runs"]),8)
        self.assertEqual(r["verification"]["passed"],r["verification"]["total"])
        self.assertFalse(r["training_overlap"])
        self.assertFalse({s["seed"] for s in r["samples"]}&{s["seed"] for s in r["holdout_samples"]})
        for i in range(3):
            runs=[x for x in r["runs"] if x["sample"]==i]
            self.assertEqual(len({(x["seed"],x["students"],x["incident"],x["service_scale"],x["pace_scale"]) for x in runs}),1)
        self.assertEqual(r["recommendation"]["strategy"],r["winner"])
        self.assertEqual(r["ranking"][0]["strategy"],r["winner"])
        self.assertTrue(r["pareto"])

    def test_risk_utility_and_dominance(self):
        a={"students":10,"on_time":6,"completed":8,"mean_wait":8,"mean_walk":700,"verified":True}
        b={**a,"on_time":2,"completed":3}
        self.assertEqual(aggregate([a,b],WEIGHTS["balanced"],0)["utility"],aggregate([a,b],WEIGHTS["balanced"],0)["mean_utility"])
        self.assertEqual(aggregate([a,b],WEIGHTS["balanced"],1)["utility"],aggregate([a,b],WEIGHTS["balanced"],1)["worst_utility"])
        self.assertEqual(sample_score({**a,"on_time":0,"completed":0,"mean_wait":0,"mean_walk":0},WEIGHTS["congestion"]),0)
        x={"strategy":"a","on_time_pct":90,"completion_pct":100,"mean_wait":1,"mean_walk":100}
        self.assertEqual(frontier([x,{**x,"strategy":"b","mean_wait":2}]),["a"])


class PhaseNineAPI(IsolatedAsyncioTestCase):
    asyncSetUp=test_phase_three.ServiceTests.asyncSetUp
    submit=test_phase_three.ServiceTests.submit
    action=test_phase_three.ServiceTests.action

    async def test_open_staff_desk_and_process_mcp(self):
        self.assertEqual((await self.client.get("/api/services/catalog")).status_code,200)
        self.assertEqual((await self.client.get("/api/services/staff/queue?desk=finance")).status_code,200)
        self.assertFalse((Path(self.temp.name)/"staff-access.txt").exists())
        created=await self.submit("fee_verification",student_name="Private Name",student_ref="PRIVATE-REF")
        case=created["case"]
        waiting=(await self.action(case,"finance","request_info","PRIVATE REVIEW NOTE")).json()
        reply=await self.client.post("/api/services/cases/"+case["id"]+"/reply",headers={"X-Case-Receipt":created["receipt"]},json={"note":"PRIVATE REPLY","version":waiting["version"]})
        done=await self.action(reply.json(),"finance","approve")
        self.assertEqual(done.json()["status"],"resolved")
        self.assertEqual((await self.action(case,"finance","approve")).status_code,409)
        self.assertEqual((await self.client.post("/api/services/staff/demo-data")).json()["added"],576)
        result=await self.client.get("/api/services/staff/process?scope=live")
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["transport"],"MCP over stdio")
        self.assertEqual(result.json()["cases"],1)
        self.assertEqual(result.json()["conforming"],1)
        self.assertEqual(result.json()["rework_cases"],1)
        self.assertNotIn("PRIVATE",result.text.upper())
        demo=report("demo")
        self.assertEqual((demo["cases"],demo["conforming"]),(576,576))
        self.assertGreater(demo["events"],1000)
        with database(write=True) as conn:
            conn.execute("UPDATE case_events SET desk='registrar' WHERE case_id=? AND kind='approved'",(case["id"],))
        self.assertEqual(report("live")["nonconforming"],1)

    async def test_hybrid_mcp_and_exports(self):
        r=await self.client.post("/api/services/policy",json={"text":"What documents are required when checking out a projector?","service":"equipment_loan","method":"hybrid"})
        self.assertEqual(r.status_code,200,r.text);d=r.json()
        self.assertEqual(d["transport"],"MCP over stdio")
        self.assertEqual(d["retrieval"],"Offline LSA + BM25 hybrid")
        self.assertTrue(d["ranking"]["ranked"])
        self.assertEqual((await self.client.get("/api/lab/retrieval/index")).json()["dimensions"],64)
        export=await self.client.get("/api/lab/retrieval/index.sqlite3")
        self.assertEqual(export.status_code,200)
        self.assertTrue(export.content.startswith(b"SQLite format 3"))
        self.assertEqual(len((await self.client.get("/api/lab/datasets/retrieval_challenge")).json()["cases"]),48)
        self.assertEqual((await self.client.get("/api/lab/retrieval?dataset=challenge")).json()["total"],48)

    async def test_advisor_api(self):
        request={"scenario":{"students":8},"strategies":["adaptive","static"],"samples":3}
        r=await self.client.post("/api/lab/advisor",json=request)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["verification"]["total"],14)
        self.assertEqual((await self.client.post("/api/lab/advisor",json={**request,"strategies":["adaptive","adaptive"]})).status_code,422)
