import json
import unittest
from collections import defaultdict, deque

from httpx import ASGITransport, AsyncClient

from campusflow.campus import OFFICES, clearance_plan, shortest_path
from campusflow.main import app
from campusflow.simulation import RunConfig, simulate


class ClearanceTests(unittest.TestCase):
    def test_both_entrances_allow_different_valid_orders(self):
        self.assertEqual(clearance_plan("west_gate"), ("finance", "library", "registrar"))
        self.assertEqual(clearance_plan("east_gate"), ("library", "finance", "registrar"))

    def test_route_uses_connected_path(self):
        distance, points = shortest_path("west_gate", "registrar")
        self.assertGreater(distance, 0)
        self.assertEqual(points[0], (66, 292))
        self.assertEqual(points[-1], (744, 370))
        self.assertIn((744, 292), points)

    def test_seed_reproducibility(self):
        config = RunConfig(73, "standard", 10)
        self.assertEqual(list(simulate(config)), list(simulate(config)))
        self.assertNotEqual(list(simulate(config)), list(simulate(RunConfig(74, "standard", 10))))

    def test_capacity_fifo_prerequisites_and_frame_consistency(self):
        trace = list(simulate(RunConfig(42, "peak", 36)))
        self.assertTrue(trace[-1]["all_completed"])
        frames = trace[1:-1]
        self.assertEqual([row["frame"]["t"] for row in frames], list(range(trace[-1]["duration"] + 1)))
        approvals = defaultdict(set)
        queues = defaultdict(deque)
        service_pairs = set()
        events = []
        for row in frames:
            frame = row["frame"]
            self.assertEqual(frame["metrics"]["waiting"], sum(len(office["queue"]) for office in frame["offices"]))
            office_entries = []
            for office in frame["offices"]:
                self.assertLessEqual(len(office["serving"]), OFFICES[office["id"]]["capacity"])
                office_entries.extend(office["queue"] + office["serving"])
            self.assertEqual(len(office_entries), len(set(office_entries)))
            for event in row["events"]:
                events.append(event)
                student, office = event["student"], event["office"]
                if event["kind"] == "queued":
                    queues[office].append(student)
                elif event["kind"] == "serving":
                    self.assertEqual(queues[office].popleft(), student)
                    self.assertNotIn((student, office), service_pairs)
                    service_pairs.add((student, office))
                    self.assertTrue(set(OFFICES[office]["requires"]).issubset(approvals[student]))
                elif event["kind"] == "approved":
                    self.assertIn((student, office), service_pairs)
                    approvals[student].add(office)
                    self.assertTrue(set(OFFICES[office]["requires"]).issubset(approvals[student]))
                elif event["kind"] == "completed":
                    self.assertEqual(approvals[student], {"finance", "library", "registrar"})
        self.assertEqual([event["id"] for event in events], list(range(1, len(events) + 1)))
        self.assertEqual(len(service_pairs), 36 * 3)
        self.assertEqual(frames[-1]["frame"]["metrics"]["completed"], 36)
        self.assertEqual(frames[-1]["frame"]["metrics"]["active"], 0)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def test_health_campus_and_built_entrypoint(self):
        health = await self.client.get("/api/health")
        self.assertEqual(health.json()["status"], "ok")
        campus = await self.client.get("/api/campus")
        self.assertEqual(len(campus.json()["offices"]), 6)
        response = await self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("CampusFlow AI", response.text)

    async def test_stream_has_complete_replay(self):
        async with self.client.stream("POST", "/api/runs", json={"seed": 28, "preset": "standard", "students": 4}) as response:
            self.assertTrue(response.is_success)
            self.assertTrue(response.headers["content-type"].startswith("application/x-ndjson"))
            rows = [json.loads(line) async for line in response.aiter_lines()]
        self.assertEqual(rows[0]["kind"], "run")
        self.assertEqual(rows[-1]["kind"], "end")
        self.assertEqual(len(rows[1:-1]), rows[-1]["duration"] + 1)
        self.assertEqual(rows[-2]["frame"]["metrics"]["completed"], 4)

    async def test_invalid_configurations_are_rejected(self):
        for request in [
            {"students": 3}, {"students": 37}, {"students": 12.3},
            {"seed": -1}, {"seed": "42"}, {"preset": "invalid"},
        ]:
            response = await self.client.post("/api/runs", json=request)
            self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
