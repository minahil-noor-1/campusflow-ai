from __future__ import annotations

import json
import unittest

from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF, RDFS

from campusflow.campus import WORKFLOW, ROOT, shortest_path
from campusflow.experiments import ALL_STRATEGIES, compare
from campusflow.ontology import CF, campus_graph, graph_summary, lookup_knowledge, resource, turtle
from campusflow.service_catalog import COURSES, DOCUMENTS, POLICIES, SERVICES
from campusflow.simulation import RunConfig, simulate
import test_phase_three
from test_phase_two import records


class SemanticGraphTests(unittest.TestCase):
    def test_owl_schema_and_export_roundtrip(self):
        graph = Graph().parse(data=turtle(), format="turtle")
        self.assertTrue(isomorphic(graph, campus_graph()))
        self.assertTrue(isomorphic(Graph().parse(ROOT / "data" / "campus_ontology.ttl", format="turtle"), graph))
        self.assertIn((CF.Course, RDFS.subClassOf, CF.CampusResource), graph)
        self.assertIn((CF.requiresCourse, OWL.inverseOf, CF.prerequisiteFor), graph)
        self.assertEqual(len(set(graph.subjects(RDF.type, CF.Course))), len(COURSES))
        self.assertEqual(graph_summary()["passages"], len(POLICIES))

    def test_workflow_steps_and_policy_links_match_all_catalog_services(self):
        for ident, service in SERVICES.items():
            result = lookup_knowledge("workflow", ident)
            self.assertEqual([row["id"] for row in result["rows"]], service["route"])
            self.assertEqual([row["position"] for row in result["rows"]], list(range(1, len(service["route"]) + 1)))
            policies = lookup_knowledge("policies", ident)["rows"]
            expected = {doc["id"] for doc in DOCUMENTS.values() if doc["service"] == ident}
            self.assertEqual({row["id"] for row in policies}, expected)
            for row in policies:
                self.assertEqual(row["passages"], sum(p["document"] == row["id"] for p in POLICIES.values()))

    def test_direct_and_transitive_prerequisites(self):
        direct = lookup_knowledge("prerequisites", "CS311")
        chain = lookup_knowledge("prerequisite_chain", "CS311")
        self.assertEqual({row["id"] for row in direct["rows"]}, set(COURSES["CS311"]["prerequisites"]))
        self.assertGreater(len(chain["rows"]), len(direct["rows"]))
        self.assertIn("CS111", {row["id"] for row in chain["rows"]})
        for edge in chain["edges"]:
            self.assertIn(edge["to"], COURSES[edge["from"]]["prerequisites"])
        dependent = lookup_knowledge("dependents", "CS111")["rows"]
        self.assertIn("CS311", {row["id"] for row in dependent})
        rows = list(campus_graph().query(chain["query"]))
        self.assertEqual(len(rows), len(chain["rows"]))
        with self.assertRaises(ValueError):
            lookup_knowledge("workflow", "unknown")


class RoutingTests(unittest.TestCase):
    def test_shortest_walk_and_distance_measurement(self):
        trace, frames, events = records(RunConfig(strategy="shortest"))
        self.assertTrue(trace[-1]["all_completed"])
        profiles = {profile["id"]: profile for profile in trace[0]["profiles"]}
        for event in events:
            if event["kind"] != "route_selected":
                continue
            profile = profiles[event["student"]]
            chosen = (profile["gate"], *event["plan"])
            self.assertEqual(chosen[-1], "registrar")
            other = (chosen[0], chosen[2], chosen[1], chosen[3])
            distance = lambda route: sum(shortest_path(a, b)[0] for a, b in zip(route, route[1:]))
            self.assertLessEqual(distance(chosen), distance(other) + 1e-9)
            student = next(s for s in frames[trace[-1]["duration"]]["students"] if s["id"] == event["student"])
            self.assertAlmostEqual(student["walk_distance"], distance(chosen), delta=0.11)

    def test_deadline_bdi_uses_auditable_candidates_and_respects_closure(self):
        config = RunConfig(strategy="deadline", incident="finance_closure", preset="peak", students=26)
        trace, frames, events = records(config)
        self.assertTrue(trace[-1]["all_completed"])
        self.assertEqual(trace, list(simulate(config)))
        decisions = [event["decision_trace"] for event in events if event.get("decision_trace")]
        self.assertGreater(len(decisions), config.students)
        for decision in decisions:
            selected = [candidate for candidate in decision["candidates"] if candidate["selected"]]
            self.assertEqual(len(selected), 1)
            self.assertEqual(selected[0]["stops"], decision["intention"]["stops"])
            self.assertEqual(selected[0], decision["candidates"][0])
            self.assertGreaterEqual(selected[0]["buffered_finish"], selected[0]["estimated_finish"])
            self.assertFalse(set(selected[0]["stops"]) & set(decision["beliefs"]["closed"]))
        self.assertTrue(any("finance" in decision["beliefs"]["closed"] for decision in decisions))
        self.assertFalse(any(e["office"] == "finance" and e["kind"] in {"serving", "approved"} and 8 <= e["t"] < 26 for e in events))
        self.assertTrue(all(set(student["approvals"]) == set(WORKFLOW) for student in frames[trace[-1]["duration"]]["students"]))

    def test_six_strategy_comparison_is_reproducible(self):
        config = RunConfig(preset="peak", incident="library_closure", students=20, seed=31)
        result = compare(config, 2, ALL_STRATEGIES)
        self.assertEqual(result, compare(config, 2, ALL_STRATEGIES))
        self.assertEqual(len(result["runs"]), 2 * len(ALL_STRATEGIES))
        self.assertEqual({row["strategy"] for row in result["summary"]}, set(ALL_STRATEGIES))
        self.assertTrue(all(row["mean_walk"] > 0 for row in result["summary"]))


class PhaseFiveApiTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_phase_three.ServiceTests.asyncSetUp

    async def test_graph_mcp_and_download(self):
        response = await self.client.post("/api/services/knowledge/query", json={"kind": "workflow", "ident": "internship_letter"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["transport"], "MCP over stdio")
        self.assertEqual([row["id"] for row in data["rows"]], ["careers", "registrar"])
        self.assertEqual((await self.client.post("/api/services/knowledge/query", json={"kind": "workflow", "ident": "invalid"})).status_code, 422)
        downloaded = await self.client.get("/api/services/knowledge/ontology.ttl")
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(len(Graph().parse(data=downloaded.text, format="turtle")), len(campus_graph()))

    async def test_strategy_api_and_duplicate_validation(self):
        response = await self.client.post("/api/experiments", json={"repeats": 1, "strategies": list(ALL_STRATEGIES)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["runs"]), len(ALL_STRATEGIES))
        invalid = await self.client.post("/api/experiments", json={"strategies": ["shortest", "shortest"]})
        self.assertEqual(invalid.status_code, 422)
        run = await self.client.post("/api/runs", json={"strategy": "deadline", "students": 4})
        self.assertEqual(run.status_code, 200)
        self.assertTrue(json.loads(run.text.splitlines()[-1])["all_completed"])
