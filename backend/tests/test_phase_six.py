from __future__ import annotations

import json
import os
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import httpx

from campusflow.agent_llm import select_public_evidence
from campusflow.agent_memory import new_episode, record_feedback
from campusflow.case_store import database
from campusflow.planning import search_alternatives
from campusflow.service_catalog import POLICIES, SERVICES, PlanInput, Selection, validate_plan
import test_phase_three


def unpack(response):
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[-1]["type"] == "result", events
    return events, events[-1]["result"]


class SearchTests(TestCase):
    def test_branches_are_valid_deterministic_and_preserve_history(self):
        plan = PlanInput(completed=["CS101", "CS111"], selections=[
            Selection(code="CS201", section="A"), Selection(code="CS202", section="A")])
        self.assertFalse(validate_plan(plan)["valid"])
        result = search_alternatives(plan)
        self.assertEqual(result, search_alternatives(plan))
        self.assertGreaterEqual(len(result["alternatives"]), 2)
        self.assertGreater(result["expanded"], 0)
        for candidate in result["alternatives"]:
            revised = PlanInput.model_validate(candidate["plan"])
            self.assertEqual(revised.completed, plan.completed)
            self.assertTrue(validate_plan(revised)["valid"])
            self.assertEqual(candidate["report"], validate_plan(revised))
            self.assertEqual(candidate["credits"], candidate["report"]["credits"])

    def test_invalid_completed_history_is_not_repaired_by_guessing(self):
        result = search_alternatives(PlanInput(completed=["ZZ999"]))
        self.assertFalse(result["alternatives"])

    def test_search_across_all_programs_and_semesters(self):
        from campusflow.service_catalog import CATALOG, COURSES
        for program in CATALOG["programs"]:
            for semester in CATALOG["semesters"]:
                completed = [code for code, course in COURSES.items()
                             if program in course["programs"] and min(course["semesters"]) < semester]
                plan = PlanInput(program=program, semester=semester, completed=completed)
                for candidate in search_alternatives(plan)["alternatives"]:
                    self.assertEqual(candidate["plan"]["completed"], completed)
                    self.assertTrue(validate_plan(PlanInput.model_validate(candidate["plan"]))["valid"])


class PhaseSixApiTests(IsolatedAsyncioTestCase):
    asyncSetUp = test_phase_three.ServiceTests.asyncSetUp
    submit = test_phase_three.ServiceTests.submit
    action = test_phase_three.ServiceTests.action

    async def test_intake_streams_actual_mcp_and_grounded_sources(self):
        response = await self.client.post("/api/services/agents/intake", json={
            "problem": "I lost my student ID card and need a replacement."})
        events, result = unpack(response)
        self.assertEqual(result["service"], "id_replacement")
        self.assertEqual(result["route"], SERVICES["id_replacement"]["route"])
        self.assertTrue(result["route_verified"])
        self.assertTrue(result["sources"])
        self.assertTrue(all(source == POLICIES[source["id"]] for source in result["sources"]))
        self.assertEqual({event["stage"] for event in events if event["type"] == "step"}, {"orient", "evidence", "plan", "reflect", "handoff"})
        self.assertTrue(any(event.get("transport") == "MCP over stdio" for event in events))
        with database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM campus_cases").fetchone()[0], 0)

    async def test_unknown_intake_abstains_and_feedback_is_validated(self):
        _, result = unpack(await self.client.post("/api/services/agents/intake", json={"problem": "purple bicycle purchase"}))
        self.assertIsNone(result["service"])
        self.assertNotIn("token", result)
        self.assertEqual((await self.client.post("/api/services/agents/intake", json={"problem": "help", "service": "unknown"})).status_code, 422)
        token = new_episode("intake", "id_replacement")
        payload = {"token": token, "rating": "helpful"}
        self.assertEqual((await self.client.post("/api/services/agents/feedback", json=payload)).status_code, 200)
        self.assertEqual((await self.client.post("/api/services/agents/feedback", json=payload)).status_code, 409)
        self.assertEqual((await self.client.post("/api/services/agents/feedback", json={"token": "x"*32, "rating": "unclear"})).status_code, 409)

    async def test_memory_changes_evidence_audit(self):
        for _ in range(2):
            self.assertTrue(record_feedback(new_episode("intake", "fee_verification"), "unclear"))
        events, result = unpack(await self.client.post("/api/services/agents/intake", json={
            "problem": "What do I provide for fee verification?", "service": "fee_verification"}))
        self.assertTrue(result["memory_warning"])
        self.assertEqual(result["feedback"], {"helpful": 0, "unclear": 2})
        self.assertTrue(any("broader exception" in event.get("detail", "") for event in events))
        self.assertTrue(all(p["service"] == "fee_verification" for p in result["sources"]))

    async def test_unconfigured_llm_falls_back(self):
        with patch("campusflow.agents.llm_ready", return_value=False):
            _, result = unpack(await self.client.post("/api/services/agents/intake", json={
                "problem": "Need campus clearance", "service": "clearance", "use_llm": True}))
        self.assertEqual(result["llm"]["status"], "fallback")
        self.assertTrue(result["route_verified"])

    async def test_planner_stream_repairs_without_writing(self):
        plan = PlanInput(completed=["CS101", "CS111"], selections=[
            Selection(code="CS201", section="A"), Selection(code="CS202", section="A")])
        events, result = unpack(await self.client.post("/api/services/agents/planner", json=plan.model_dump()))
        self.assertFalse(result["initial"]["valid"])
        self.assertTrue(result["alternatives"])
        self.assertTrue(any(e.get("tool") == "explore_semester_plans" and e.get("transport") == "MCP over stdio" for e in events))
        for candidate in result["alternatives"]:
            self.assertTrue(candidate["report"]["valid"])
        with database() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM campus_cases").fetchone()[0], 0)

    async def test_staff_open_current_version_and_isolates_history(self):
        old = (await self.submit("fee_verification"))["case"]
        await self.action(old, "finance", "request_info", "PRIVATE NOTE")
        current = (await self.submit("fee_verification"))["case"]
        await self.client.post("/api/services/staff/demo-data", headers=self.staff, json={})
        url = f"/api/services/agents/staff/{current['id']}"
        body = {"desk": "finance", "version": current["version"]}
        self.assertEqual((await self.client.post(url, headers=self.staff, json={**body, "desk": "library"})).status_code, 409)
        self.assertEqual((await self.client.post(url, headers=self.staff, json={**body, "version": 99})).status_code, 409)
        response = await self.client.post(url, json=body)
        _, result = unpack(response)
        self.assertEqual(result["history"]["cases"], 1)
        self.assertEqual(result["history"]["information_requested"], 1)
        self.assertEqual(result["history"]["scope"], "Submitted records")
        self.assertNotIn("PRIVATE NOTE", response.text)
        self.assertNotIn(current["student_ref"], response.text)
        self.assertIn("Please confirm", result["draft"])
        with database() as conn:
            row = conn.execute("SELECT status,version FROM campus_cases WHERE id=?", (current["id"],)).fetchone()
            self.assertEqual((row["status"], row["version"]), ("review", current["version"]))


class LLMTests(IsolatedAsyncioTestCase):
    async def test_valid_tool_roundtrip_checks_sources(self):
        seen = []
        source = next(p for p in POLICIES.values() if p["service"] == "clearance" and p["intent"] == "requirements")
        def handler(request):
            payload = json.loads(request.content)
            seen.append(payload)
            self.assertEqual(request.headers["Authorization"], "Bearer fake-test-key")
            self.assertTrue(payload["model"].endswith(":free"))
            if len(seen) == 1:
                message = {"role": "assistant", "content": None, "tool_calls": [{"id": "call1", "type": "function", "function": {
                    "name": "service_evidence", "arguments": '{"intent":"requirements"}'}}]}
            else:
                self.assertEqual(payload["messages"][-1]["role"], "tool")
                self.assertEqual(payload["tool_choice"], "none")
                self.assertEqual(payload["messages"][-1]["tool_call_id"], "call1")
                message = {"role": "assistant", "content": json.dumps({"source_ids": [source["id"]]})}
            return httpx.Response(200, json={"choices": [{"message": message}]})
        with patch.dict(os.environ, OPENROUTER_API_KEY="fake-test-key", CAMPUSFLOW_LLM_MODEL="test/model:free"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                result = await select_public_evidence("clearance", "intake", client=client)
        self.assertEqual(result["sources"], [source])
        self.assertEqual(result["transport"], "MCP over stdio")
        self.assertEqual(len(seen), 2)

    async def test_unknown_tool_is_rejected(self):
        def handler(request):
            return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [{"function": {
                "name": "delete_case", "arguments": "{}"}}]}}]})
        with patch.dict(os.environ, OPENROUTER_API_KEY="fake-test-key", CAMPUSFLOW_LLM_MODEL="test/model:free"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(ValueError):
                    await select_public_evidence("clearance", "staff", client=client)

    async def test_paid_model_is_never_called(self):
        def handler(request):
            raise AssertionError("A paid model must not be called.")
        with patch.dict(os.environ, OPENROUTER_API_KEY="fake-test-key", CAMPUSFLOW_LLM_MODEL="test/model"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(ValueError):
                    await select_public_evidence("clearance", "staff", client=client)
