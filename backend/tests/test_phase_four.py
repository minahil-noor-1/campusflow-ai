from __future__ import annotations

import asyncio
from unittest import IsolatedAsyncioTestCase, TestCase

from campusflow.experiments import compare
from campusflow.knowledge import search_policy
from campusflow.service_catalog import CATALOG, COURSES, DOCUMENTS, POLICIES, SERVICES, PlanInput, Selection, validate_plan
from campusflow.simulation import RunConfig
import test_phase_three


class CatalogAndExperimentsTests(TestCase):
    def test_policy_distinguishes_submission_deadline_from_review_target(self):
        short = search_policy("What is the exam review submission deadline?")
        long = search_policy("How long does an exam review take?")
        self.assertIn("seven calendar days", short["answer"])
        self.assertIn("72 calendar hours", long["answer"])
        for response in [short, long]:
            self.assertEqual("exam_review", response["sources"][0]["document"])
        self.assertEqual(search_policy("Where can I buy a campus bicycle?")["sources"], [])

    def test_catalog_references_and_late_semesters(self):
        self.assertEqual((len(SERVICES), len(DOCUMENTS), len(POLICIES), len(COURSES)), (36, 61, 256, 120))
        for course in COURSES.values():
            for code in course["prerequisites"]:
                self.assertLess(min(COURSES[code]["semesters"]), min(course["semesters"]))
                self.assertLessEqual(set(course["programs"]), set(COURSES[code]["programs"]))
        for program in CATALOG["programs"]:
            for semester in CATALOG["semesters"]:
                self.assertTrue(any(program in course["programs"] and semester in course["semesters"]
                                    for course in COURSES.values()))
        late_plan = PlanInput(program="BSDS", semester=8, completed=["DS302"],
                              selections=[Selection(code="DS412", section="A")])
        self.assertTrue(validate_plan(late_plan)["valid"])

    def test_matched_seeds_are_deterministic(self):
        config = RunConfig(preset="peak", incident="finance_closure", students=24, seed=999_999)
        results = compare(config, 2)
        self.assertEqual(results["seeds"], [999_999, 0])
        self.assertEqual(results, compare(config, 2))
        self.assertEqual(len(results["runs"]), 8)
        for seed in results["seeds"]:
            same_seed = [run for run in results["runs"] if run["seed"] == seed]
            self.assertEqual({run["strategy"] for run in same_seed}, {"static", "greedy", "aco", "adaptive"})
        self.assertGreater(sum(run["replanned"] for run in results["runs"] if run["strategy"] == "adaptive"), 0)


class PhaseFourServiceTests(IsolatedAsyncioTestCase):
    asyncSetUp = test_phase_three.ServiceTests.asyncSetUp
    submit = test_phase_three.ServiceTests.submit
    action = test_phase_three.ServiceTests.action

    async def test_demo_seed_idempotent_filtered_and_isolated_from_submissions(self):
        original = await self.submit("fee_verification")
        seed_url = "/api/services/staff/demo-data"

        async def seed():
            result = await self.client.post(seed_url, headers=self.staff, json={})
            self.assertEqual(result.status_code, 200)
            return result.json()

        a, b = await asyncio.gather(seed(), seed())
        self.assertEqual({a["added"], b["added"]}, {0, 576})
        self.assertEqual(a["total"], b["total"])
        queue = "/api/services/staff/queue?desk=finance"
        demo = (await self.client.get(queue + "&scope=demo&status=overdue", headers=self.staff)).json()
        self.assertGreater(demo["summary"]["overdue"], 0)
        self.assertTrue(demo["cases"])
        self.assertTrue(all(case["is_demo"] and case["overdue"] for case in demo["cases"]))
        live = (await self.client.get(queue + "&scope=live", headers=self.staff)).json()
        self.assertEqual([case["id"] for case in live["cases"]], [original["case"]["id"]])
        self.assertFalse(live["cases"][0]["is_demo"])

    async def test_document_download_and_new_service_route(self):
        doc = await self.client.get("/api/services/documents/exam_review")
        self.assertEqual(doc.status_code, 200)
        self.assertIn("seven calendar days", doc.text)
        self.assertEqual((await self.client.get("/api/services/documents/unknown")).status_code, 404)
        request = await self.submit("internship_letter")
        self.assertEqual(request["case"]["route"], ["careers", "registrar"])
        forwarded = (await self.action(request["case"], "careers", "approve")).json()
        self.assertEqual(forwarded["desk"], "registrar")
        done = (await self.action(forwarded, "registrar", "approve")).json()
        self.assertEqual(done["status"], "resolved")
