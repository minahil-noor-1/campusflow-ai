from __future__ import annotations

import copy
import json
import warnings
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch, AsyncMock

from pyparsing import PyparsingDeprecationWarning
from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.namespace import RDF
from campusflow.compat import configure_rdflib_warnings
from campusflow.evaluation import run_evaluation
from campusflow.knowledge import search_policy
from campusflow.ontology import CF, campus_graph, resource
from campusflow.reasoning import inferred, inspect, materialize, consistency, inferred_turtle
from campusflow.protocols import ProtocolLedger, ProtocolViolation, verify_protocols
from campusflow.routing import route, legacy, DATA
from campusflow.service_catalog import SERVICES, POLICIES, DOCUMENTS, COURSES, read_data, suggest_service
from campusflow.simulation import RunConfig, simulate, CounterDecision
from campusflow.agent_llm import consensus_public_evidence
from test_phase_six import unpack
import test_phase_three


class DataAndRouterTests(TestCase):
    def test_expanded_catalog_and_prototype_integrity(self):
        fixtures=read_data("evaluation_cases.json")
        self.assertEqual((len(SERVICES),len(DOCUMENTS),len(POLICIES),len(COURSES)),(36,61,256,120))
        self.assertEqual([len(fixtures[k]) for k in ("routing","retrieval","plans")],[192,104,44])
        self.assertEqual(len(DATA["examples"]),180)
        self.assertFalse({c["text"].casefold() for c in fixtures["routing"]}&{x["text"].casefold() for x in DATA["examples"]})
        for x in DATA["examples"]: self.assertIn(x["service"],SERVICES)
        for p in POLICIES.values():self.assertIn(p["document"],DOCUMENTS)

    def test_hybrid_improves_original_fixture_and_preserves_abstention(self):
        rows=read_data("evaluation_cases.json")["routing"][:80]
        correct=sum(route(c["text"])["service"]==c["expected"] for c in rows)
        old=sum(legacy(c["text"])[0]==c["expected"] for c in rows)
        self.assertGreater(correct,old)
        self.assertEqual(old,54)
        self.assertEqual(route("Please acquire a transcript and a bus pass")["service"],None)
        self.assertEqual(route("Please bypass campus account security")["service"],None)
        self.assertEqual(route("Reset my password")["service"],"account_support")
        self.assertEqual(route("I need to borrow a projector for my presentation")["service"],"equipment_loan")
        self.assertEqual(route("Campus wi fi not working")["service"],"wifi_support")
        self.assertEqual(route("I need to return my extra tuition payment, please refund it")["service"],"fee_refund")

    def test_search_requires_canonical_scoped_evidence(self):
        r=search_policy("How long does a library loan renewal take?",service="book_renewal")
        self.assertTrue(r["sources"])
        self.assertTrue(all(x["service"]=="book_renewal" for x in r["sources"]))
        self.assertIn("24 calendar hours",r["answer"])
        self.assertFalse(search_policy("How to bypass campus account security?")["sources"])

    def test_data_documents_include_canonical_passages(self):
        from campusflow.campus import ROOT
        for document in DOCUMENTS:
            txt=(ROOT/"data"/"policies"/(document+".md")).read_text(encoding="utf-8")
            self.assertTrue(txt)
            if document.endswith("_faq") or document in list(SERVICES)[24:]:
                for p in POLICIES.values():
                    if p["document"]==document:self.assertIn(p["text"],txt)


class SemanticsAndProtocolsTests(TestCase):
    def test_inferred_graph_is_distinct_and_deterministic(self):
        graph,proofs=inferred()
        self.assertGreater(len(proofs),1000)
        self.assertEqual(len(graph),len(campus_graph())+len(proofs))
        self.assertFalse(set(proofs)&set(campus_graph()))
        self.assertTrue(isomorphic(Graph().parse(data=inferred_turtle(),format="turtle"),graph))
        fact=(resource("course","CS311"),CF.dependsOnCourse,resource("course","CS101"))
        self.assertIn(fact,proofs)
        self.assertEqual(proofs[fact]["rule"],"owl:TransitiveProperty")
        self.assertIn((resource("desk","finance"),CF.reviewsService,resource("service","clearance")),graph)
        self.assertIn((resource("service","clearance"),CF.reviewedBy,resource("desk","finance")),graph)
        self.assertFalse(consistency(graph))
        self.assertTrue(inspect("service","clearance")["consistent"])

    def test_disjoint_types_and_cycle_flagged(self):
        g=Graph()
        for t in campus_graph():g.add(t)
        node=resource("course","CS101")
        g.add((node,RDF.type,CF.Desk))
        g.add((node,CF.requiresCourse,resource("course","CS311")))
        material,_=materialize(g)
        issues=consistency(material)
        self.assertTrue(any("disjoint" in issue for issue in issues))
        self.assertTrue(any("Cyclic" in issue for issue in issues))

    def test_subscribe_and_contract_net_validate_on_replay(self):
        config=RunConfig(students=26,preset="peak",temporary_counter=True)
        partial=list(simulate(config));decision=partial[-1]["decision"]
        self.assertIsNotNone(decision)
        for action in ("approve","decline"):
            events=[e for row in list(simulate(config,CounterDecision(decision["id"],action)))[1:-1] for e in row["events"]]
            report=verify_protocols(events)
            self.assertTrue(report["passed"],report)
            self.assertTrue(all(e["acl"]["validated"] for e in events))
            self.assertEqual(sum(e["performative"]=="ACCEPT_PROPOSAL" for e in events),int(action=="approve"))
            self.assertTrue(any(e["acl"].get("kqml","").startswith("(subscribe") for e in events))
            self.assertFalse(any(e["acl"].get("kqml") for e in events if e["performative"]=="CFP"))
            tampered=copy.deepcopy(events);tampered[0]["acl"]["receiver"]="evil"
            self.assertFalse(verify_protocols(tampered)["passed"])

    def test_unexpected_subscription_or_award_rejected(self):
        ledger=ProtocolLedger()
        with self.assertRaises(ProtocolViolation):
            ledger.accept(dict(id=1,sender="finance",receiver="coordinator",performative="INFORM",kind="office_status",protocol="subscribe",office="finance",text="Wrong order"))
        with self.assertRaises(ProtocolViolation):
            ledger.accept(dict(id=1,sender="coordinator",receiver="finance",performative="ACCEPT_PROPOSAL",kind="counter",protocol="contract-net",office="finance",text="Wrong order"))

    def test_warning_filter_is_specific(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            configure_rdflib_warnings()
            warnings.warn_explicit("'setParseAction' deprecated - use 'set_parse_action'",PyparsingDeprecationWarning,"parser.py",1,module="rdflib.plugins.sparql.parser")
            warnings.warn_explicit("'setParseAction' deprecated - use 'set_parse_action'",PyparsingDeprecationWarning,"user.py",1,module="myapp")
            warnings.warn_explicit("unrelated warning",UserWarning,"parser.py",1,module="rdflib.plugins.sparql.parser")
            self.assertEqual(len(caught),2)


class ConsensusTests(IsolatedAsyncioTestCase):
    async def test_agreement_requires_two_verified_votes(self):
        source=next(p for p in POLICIES.values() if p["service"]=="clearance" and p["intent"]=="requirements")
        other=next(p for p in POLICIES.values() if p["service"]=="clearance" and p["intent"]=="process")
        def sample(p): return {"model":"mock/free:free","tool":"service_evidence","transport":"MCP over stdio","intent":p["intent"],"sources":[p]}
        with patch("campusflow.agent_llm.select_public_evidence", new=AsyncMock(side_effect=[sample(source),sample(source),sample(other)])):
            result=await consensus_public_evidence("clearance","intake")
            self.assertEqual(result["status"],"verified")
            self.assertEqual(result["sources"],[source])
            self.assertEqual(result["agreement"]["attempted"],3)
        with patch("campusflow.agent_llm.select_public_evidence", new=AsyncMock(side_effect=[sample(source),sample(other),ValueError("provider failure")])):
            result=await consensus_public_evidence("clearance","intake")
            self.assertEqual(result["status"],"fallback")
            self.assertEqual(result["agreement"]["valid"],2)


class PhaseEightAPI(IsolatedAsyncioTestCase):
    asyncSetUp=test_phase_three.ServiceTests.asyncSetUp
    submit=test_phase_three.ServiceTests.submit
    action=test_phase_three.ServiceTests.action

    async def test_inference_mcp_and_materialized_download(self):
        r=await self.client.post("/api/services/knowledge/reasoning",json={"kind":"course","ident":"CS311"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["transport"],"MCP over stdio")
        self.assertGreater(r.json()["inferred"],1000)
        self.assertTrue(r.json()["consistent"])
        self.assertEqual((await self.client.post("/api/services/knowledge/reasoning",json={"kind":"course","ident":"bad"})).status_code,422)
        ttl=await self.client.get("/api/services/knowledge/inferred.ttl")
        self.assertEqual(ttl.status_code,200)
        self.assertEqual(len(Graph().parse(data=ttl.text,format="turtle")),len(inferred()[0]))

    async def test_inventory_and_pagination(self):
        r=(await self.client.get("/api/lab/datasets")).json()
        self.assertEqual(r["demo_cases"],576)
        self.assertEqual(r["routing"],192)
        d=await self.client.get("/api/lab/datasets/routing_examples")
        self.assertEqual(len(d.json()["examples"]),180)
        load=await self.client.post("/api/services/staff/demo-data",headers=self.staff)
        self.assertEqual(load.json()["added"],576)
        path="/api/services/staff/queue?desk=registrar&status=all&scope=demo&limit=10"
        a=(await self.client.get(path+"&page=1",headers=self.staff)).json()
        b=(await self.client.get(path+"&page=2",headers=self.staff)).json()
        self.assertEqual(a["total"],b["total"])
        self.assertEqual(len(a["cases"]),10)
        self.assertFalse({c["id"] for c in a["cases"]}&{c["id"] for c in b["cases"]})
        self.assertEqual(b["page"],2)
        self.assertEqual((await self.client.get(path+"&page=0",headers=self.staff)).status_code,422)

    async def test_new_case_full_handoff(self):
        original=(await self.submit("fee_refund"))["case"]
        self.assertEqual(original["route"],["finance","registrar"])
        forwarded=(await self.action(original,"finance","approve")).json()
        self.assertEqual(forwarded["desk"],"registrar")
        done=(await self.action(forwarded,"registrar","approve")).json()
        self.assertEqual(done["status"],"resolved")

    async def test_offline_new_service_agent(self):
        r=await self.client.post("/api/services/agents/intake",json={"problem":"I need campus wifi support because the wireless access point fails."})
        events,result=unpack(r)
        self.assertEqual(result["service"],"wifi_support")
        self.assertTrue(result["route_verified"])
        self.assertTrue(all(s["service"]=="wifi_support" for s in result["sources"]))
