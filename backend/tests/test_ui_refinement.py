"""Working-memory scope, privacy and persistence regression tests."""
import json
from unittest import TestCase, IsolatedAsyncioTestCase
from campusflow.agent_memory import WorkingMemory, new_episode, record_feedback
from campusflow.service_catalog import POLICIES, PlanInput
import test_phase_three
from test_phase_six import unpack


class WorkingMemoryTests(TestCase):
    def test_canonical_scoped_deduplicated_evidence(self):
        memory = WorkingMemory("intake", "fee_verification")
        fee = next(p for p in POLICIES.values() if p["service"] == "fee_verification")
        other = next(p for p in POLICIES.values() if p["service"] != "fee_verification")
        self.assertEqual(memory.remember_sources([{"id": fee["id"], "text": "forged"}, fee, other, {"id": "fake"}]), [fee])
        self.assertEqual(memory.sources, [fee])
        self.assertNotIn(fee["intent"], memory.missing([fee["intent"]]))
        self.assertEqual(memory.snapshot()["evidence_ids"], [fee["id"]])
        self.assertFalse(memory.snapshot()["stored"])
        self.assertEqual(WorkingMemory("intake", "fee_verification").sources, [])

    def test_planner_scope_stays_local(self):
        memory = WorkingMemory("planner", "semester_plan")
        original = PlanInput(completed=["CS101"])
        memory.pin_plan(original)
        self.assertTrue(memory.same_plan_scope(original))
        self.assertFalse(memory.same_plan_scope(PlanInput(completed=["CS101", "CS111"])))
        self.assertNotIn("CS101", json.dumps(memory.snapshot()))


class MemoryAPITests(IsolatedAsyncioTestCase):
    asyncSetUp = test_phase_three.ServiceTests.asyncSetUp

    async def test_scope_and_anonymous_persistent_feedback(self):
        for _ in range(2):
            self.assertTrue(record_feedback(new_episode("intake", "fee_verification"), "unclear"))
        _, result = unpack(await self.client.post("/api/services/agents/intake", json={
            "problem": "Verify payment reference PRIVATE-TEST-999.", "service": "fee_verification"}))
        memory = result["working_memory"]
        self.assertTrue(memory["checks"]["extended_evidence_audit"])
        self.assertEqual(memory["evidence_ids"], [p["id"] for p in result["sources"]])
        self.assertFalse(memory["stored"])
        self.assertNotIn("PRIVATE-TEST-999", json.dumps(memory))
        endpoint = "/api/services/agents/memory"
        initial = (await self.client.get(endpoint)).json()
        self.assertEqual(initial["totals"], {"episodes": 3, "helpful": 0, "unclear": 2, "unrated": 1})
        self.assertTrue(initial["groups"][0]["extended_audit"])
        self.assertNotIn(result["token"], json.dumps(initial))
        self.assertNotIn("PRIVATE-TEST-999", json.dumps(initial))
        self.assertEqual((await self.client.post("/api/services/agents/feedback", json={
            "token": result["token"], "rating": "helpful"})).status_code, 200)
        after = (await self.client.get(endpoint)).json()
        self.assertEqual(after["totals"], {"episodes": 3, "helpful": 1, "unclear": 2, "unrated": 0})

    async def test_ambiguous_request_has_no_episode(self):
        _, result = unpack(await self.client.post("/api/services/agents/intake", json={"problem": "purple bicycle purchase"}))
        self.assertIsNone(result["working_memory"]["scope"])
        self.assertEqual(result["working_memory"]["evidence_ids"], [])
        self.assertNotIn("token", result)
        inventory = (await self.client.get("/api/services/agents/memory")).json()
        self.assertEqual(inventory["totals"]["episodes"], 0)
