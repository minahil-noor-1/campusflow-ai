from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

from campusflow.knowledge import lexical_search
from campusflow.main import app
from campusflow.service_catalog import PlanInput, Selection, suggest_plan, validate_plan


class PlannerTests(unittest.TestCase):
    def test_overlap_prerequisite_and_completion(self):
        plan = PlanInput(
            selections=[Selection(code="CS201", section="A"), Selection(code="CS202", section="A")],
        )
        report = validate_plan(plan)
        self.assertFalse(report["valid"])
        self.assertTrue(any("requires completed" in issue for issue in report["issues"]))
        self.assertTrue(any("overlap on Mon" in issue for issue in report["issues"]))
        good = plan.model_copy(update={
            "completed": ["CS101", "CS111"],
            "selections": [Selection(code="CS201", section="A"), Selection(code="CS202", section="B")],
        })
        self.assertTrue(validate_plan(good)["valid"])
        self.assertEqual(validate_plan(good)["credits"], 6)
        self.assertTrue(validate_plan(suggest_plan(good))["valid"])

    def test_same_semester_prerequisite_does_not_count_as_completed(self):
        report = validate_plan(PlanInput(
            selections=[Selection(code="CS101", section="B"), Selection(code="CS202", section="B")],
        ))
        self.assertIn("CS202 requires completed CS101.", report["issues"])

    def test_retrieval_returns_grounded_passage_and_rejects_unrelated_question(self):
        self.assertEqual(lexical_search("What should I provide for fee verification?")[0]["id"], "CF-FEE-01")
        self.assertEqual(lexical_search("Where can I buy a campus bicycle?"), [])


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.environment = patch.dict(os.environ, CAMPUSFLOW_RUNTIME=self.temp.name)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.staff = {}

    async def submit(self, service: str = "clearance", **more):
        response = await self.client.post("/api/services/cases", json={
            "student_name": "Demo Student", "student_ref": "DEMO-003",
            "service": service, "details": "Please review this campus request.", **more,
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def action(self, case, desk, action, note="Reviewed in the desk workspace."):
        return await self.client.post(f"/api/services/staff/cases/{case['id']}/review", headers=self.staff, json={
            "desk": desk, "action": action, "note": note, "version": case["version"],
        })

    async def test_individual_clearance_route_and_receipt_isolation(self):
        a, b = await self.submit(), await self.submit()
        first = a["case"]
        case_url = f"/api/services/cases/{first['id']}"
        good_header = {"X-Case-Receipt": a["receipt"]}
        self.assertEqual((await self.client.get(case_url, headers={"X-Case-Receipt": b["receipt"]})).status_code, 404)
        self.assertEqual((await self.client.get("/api/services/staff/queue?desk=finance")).status_code, 200)
        self.assertEqual((await self.action(first, "registrar", "approve")).status_code, 409)
        finance = await self.action(first, "finance", "approve")
        self.assertEqual(finance.status_code, 200)
        self.assertEqual(finance.json()["desk"], "library")
        self.assertEqual((await self.action(first, "finance", "approve")).status_code, 409)
        library = (await self.action(finance.json(), "library", "approve")).json()
        self.assertEqual(library["desk"], "registrar")
        registrar = (await self.action(library, "registrar", "approve")).json()
        self.assertEqual(registrar["status"], "resolved")
        self.assertEqual((await self.client.get(case_url, headers=good_header)).json(), registrar)
        remaining = (await self.client.get("/api/services/staff/queue?desk=finance", headers=self.staff)).json()["cases"]
        self.assertEqual([case["id"] for case in remaining], [b["case"]["id"]])
        self.assertTrue((Path(self.temp.name) / "campus-cases.sqlite3").is_file())

    async def test_instructor_requests_information_then_replies(self):
        created = await self.submit("consultation")
        item = created["case"]
        self.assertEqual(item["desk"], "instructor")
        waiting = (await self.action(item, "instructor", "request_info", "Please provide the course code.")).json()
        self.assertEqual(waiting["status"], "waiting")
        reply = await self.client.post(f"/api/services/cases/{item['id']}/reply",
            headers={"X-Case-Receipt": created["receipt"]}, json={"note": "CS201.", "version": waiting["version"]})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["desk"], "instructor")
        resolved = (await self.action(reply.json(), "instructor", "approve", "Come to office hours on Monday.")).json()
        self.assertEqual(resolved["status"], "resolved")
        self.assertIn("Come to office hours on Monday.", [event["note"] for event in resolved["events"]])

    async def test_semester_plan_validated_server_side_and_sent_to_advising(self):
        plan = PlanInput(completed=["CS111"], selections=[Selection(code="CS201", section="A")])
        good = await self.submit("semester_plan", plan=plan.model_dump())
        self.assertEqual(good["case"]["desk"], "advising")
        self.assertTrue(good["case"]["plan"]["report"]["valid"])
        bad = plan.model_copy(update={"completed": []}).model_dump()
        result = await self.client.post("/api/services/cases", json={
            "student_name": "Demo Student", "student_ref": "DEMO-003", "service": "semester_plan",
            "details": "A plan with its prerequisite missing.", "plan": bad,
        })
        self.assertEqual(result.status_code, 422)

    async def test_policy_and_intake_use_actual_mcp(self):
        policy = await self.client.post("/api/services/policy", json={"text": "What do I provide for fee verification?"})
        self.assertEqual(policy.status_code, 200)
        self.assertEqual(policy.json()["transport"], "MCP over stdio")
        self.assertEqual(policy.json()["sources"][0]["id"], "CF-FEE-01")
        intake = await self.client.post("/api/services/intake", json={"text": "I lost my student ID card."})
        self.assertEqual(intake.json()["service"], "id_replacement")
        self.assertEqual(intake.json()["transport"], "MCP over stdio")

    async def test_semantic_mode_falls_back_without_index(self):
        response = await self.client.post("/api/services/policy", json={"text": "What approvals are needed for clearance?", "method": "semantic"})
        self.assertEqual(response.json()["retrieval"], "Local TF-IDF")
        self.assertIn("enable_semantic_windows", response.json()["notice"])
