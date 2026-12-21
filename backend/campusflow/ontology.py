"""Local campus vocabulary, instance graph and bounded SPARQL queries."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from rdflib import Graph, Literal as RDFLiteral, Namespace, URIRef, BNode
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD

from .compat import configure_rdflib_warnings
from .campus import ROOT

configure_rdflib_warnings()
from .service_catalog import CATALOG, COURSES, DESKS, DOCUMENTS, POLICIES, SERVICES

CF = Namespace("https://campusflow.example/ontology#")
DATA = Namespace("https://campusflow.example/resource/")
ONTOLOGY = URIRef("https://campusflow.example/ontology")
QueryKind = Literal["workflow", "prerequisites", "prerequisite_chain", "dependents", "desk_services", "policies"]
CLASSES = ("CampusResource", "Course", "Program", "CampusService", "Desk", "WorkflowStep", "PolicyDocument", "PolicyPassage")
OBJECT_PROPERTIES = {
    "requiresCourse": ("Course", "Course"), "prerequisiteFor": ("Course", "Course"),
    "offeredIn": ("Course", "Program"),
    "hasStep": ("CampusService", "WorkflowStep"), "reviewDesk": ("WorkflowStep", "Desk"),
    "nextStep": ("WorkflowStep", "WorkflowStep"),
    "hasPolicy": ("CampusService", "PolicyDocument"), "hasPassage": ("PolicyDocument", "PolicyPassage"),
    "dependsOnCourse": ("Course", "Course"), "reviewedBy": ("CampusService", "Desk"),
    "reviewsService": ("Desk", "CampusService"),
}
DATA_PROPERTIES = {
    "identifier": ("CampusResource", XSD.string), "credits": ("Course", XSD.integer),
    "semester": ("Course", XSD.integer), "targetHours": ("CampusService", XSD.integer),
    "position": ("WorkflowStep", XSD.integer), "version": ("CampusResource", XSD.string),
    "excerpt": ("PolicyPassage", XSD.string),
}
PREFIXES = """PREFIX cf: <https://campusflow.example/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

QUERIES = {
    "workflow": ("service", """SELECT ?position ?id ?label WHERE {
  ?selected cf:hasStep ?step .
  ?step cf:position ?position ; cf:reviewDesk ?desk .
  ?desk cf:identifier ?id ; rdfs:label ?label .
} ORDER BY ?position"""),
    "prerequisites": ("course", """SELECT DISTINCT ?id ?label WHERE {
  ?selected cf:requiresCourse ?course .
  ?course cf:identifier ?id ; rdfs:label ?label .
} ORDER BY ?id"""),
    "prerequisite_chain": ("course", """SELECT DISTINCT ?id ?label WHERE {
  ?selected cf:requiresCourse+ ?course .
  ?course cf:identifier ?id ; rdfs:label ?label .
} ORDER BY ?id"""),
    "dependents": ("course", """SELECT DISTINCT ?id ?label WHERE {
  ?course cf:requiresCourse+ ?selected .
  ?course cf:identifier ?id ; rdfs:label ?label .
} ORDER BY ?id"""),
    "desk_services": ("desk", """SELECT DISTINCT ?id ?label WHERE {
  ?service cf:hasStep/cf:reviewDesk ?selected .
  ?service cf:identifier ?id ; rdfs:label ?label .
} ORDER BY ?label"""),
    "policies": ("service", """SELECT ?id ?label ?version (COUNT(?passage) AS ?passages) WHERE {
  ?selected cf:hasPolicy ?policy .
  ?policy cf:identifier ?id ; rdfs:label ?label ; cf:version ?version .
  OPTIONAL { ?policy cf:hasPassage ?passage . }
} GROUP BY ?id ?label ?version ORDER BY ?label"""),
}


def resource(kind: str, ident: str) -> URIRef:
    return DATA[f"{kind}/{ident}"]


@lru_cache(maxsize=1)
def campus_graph() -> Graph:
    graph = Graph()
    graph.bind("cf", CF)
    graph.bind("campus", DATA)
    graph.bind("owl", OWL)
    graph.bind("rdfs", RDFS)
    graph.add((ONTOLOGY, RDF.type, OWL.Ontology))
    graph.add((ONTOLOGY, RDFS.label, RDFLiteral("Cedar Valley CampusFlow ontology")))
    graph.add((ONTOLOGY, OWL.versionInfo, RDFLiteral("0.8.0")))
    for name in CLASSES:
        graph.add((CF[name], RDF.type, OWL.Class))
        graph.add((CF[name], RDFS.label, RDFLiteral(name)))
        if name != "CampusResource":
            graph.add((CF[name], RDFS.subClassOf, CF.CampusResource))
    for name, (domain, target) in OBJECT_PROPERTIES.items():
        graph.add((CF[name], RDF.type, OWL.ObjectProperty))
        graph.add((CF[name], RDFS.domain, CF[domain]))
        graph.add((CF[name], RDFS.range, CF[target]))
    graph.add((CF.requiresCourse, OWL.inverseOf, CF.prerequisiteFor))
    graph.add((CF.requiresCourse, RDFS.subPropertyOf, CF.dependsOnCourse))
    graph.add((CF.dependsOnCourse, RDF.type, OWL.TransitiveProperty))
    graph.add((CF.reviewedBy, OWL.inverseOf, CF.reviewsService))
    chain = BNode("reviewed-by-chain")
    Collection(graph, chain, [CF.hasStep, CF.reviewDesk])
    graph.add((CF.reviewedBy, OWL.propertyChainAxiom, chain))
    for i, a in enumerate(CLASSES[1:]):
        for b in CLASSES[i+2:]:
            graph.add((CF[a], OWL.disjointWith, CF[b]))
    for name, (domain, target) in DATA_PROPERTIES.items():
        graph.add((CF[name], RDF.type, OWL.DatatypeProperty))
        graph.add((CF[name], RDFS.domain, CF[domain]))
        graph.add((CF[name], RDFS.range, target))

    def entity(kind: str, ident: str, label: str, class_name: str) -> URIRef:
        node = resource(kind, ident)
        graph.add((node, RDF.type, CF[class_name]))
        graph.add((node, RDF.type, OWL.NamedIndividual))
        graph.add((node, CF.identifier, RDFLiteral(ident)))
        graph.add((node, RDFS.label, RDFLiteral(label)))
        return node

    for program in CATALOG["programs"]:
        entity("program", program, program, "Program")
    for ident, course in COURSES.items():
        node = entity("course", ident, course["name"], "Course")
        graph.add((node, CF.credits, RDFLiteral(course["credits"])))
        for term in course["semesters"]:
            graph.add((node, CF.semester, RDFLiteral(term)))
        for program in course["programs"]:
            graph.add((node, CF.offeredIn, resource("program", program)))
        for prerequisite in course["prerequisites"]:
            graph.add((node, CF.requiresCourse, resource("course", prerequisite)))
    for ident, label in DESKS.items():
        entity("desk", ident, label, "Desk")
    for ident, service in SERVICES.items():
        node = entity("service", ident, service["name"], "CampusService")
        graph.add((node, CF.targetHours, RDFLiteral(service["target_hours"])))
        previous = None
        for position, desk in enumerate(service["route"], 1):
            step = entity("step", f"{ident}/{position}", f"{service['name']} review {position}", "WorkflowStep")
            graph.add((node, CF.hasStep, step))
            graph.add((step, CF.position, RDFLiteral(position)))
            graph.add((step, CF.reviewDesk, resource("desk", desk)))
            if previous is not None:
                graph.add((previous, CF.nextStep, step))
            previous = step
    for ident, document in DOCUMENTS.items():
        node = entity("document", ident, document["title"], "PolicyDocument")
        graph.add((node, CF.version, RDFLiteral(document["version"])))
        if document["service"] in SERVICES:
            graph.add((resource("service", document["service"]), CF.hasPolicy, node))
    for ident, policy in POLICIES.items():
        node = entity("passage", ident, policy["section"], "PolicyPassage")
        graph.add((node, CF.version, RDFLiteral(policy["version"])))
        graph.add((node, CF.excerpt, RDFLiteral(policy["text"])))
        graph.add((resource("document", policy["document"]), CF.hasPassage, node))
    return graph


def graph_summary() -> dict:
    graph = campus_graph()
    # Follow the class hierarchy with a property path, including all subclasses.
    resource_count = graph.query(PREFIXES + """
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
SELECT (COUNT(DISTINCT ?item) AS ?count) WHERE {
  ?item rdf:type/rdfs:subClassOf* cf:CampusResource .
}""")
    return {
        "triples": len(graph),
        "resources": int(next(iter(resource_count))[0]),
        "classes": len(CLASSES),
        "courses": len(COURSES), "services": len(SERVICES),
        "desks": len(DESKS), "policies": len(DOCUMENTS), "passages": len(POLICIES),
    }


def known_selection(kind: str, ident: str) -> bool:
    if kind not in QUERIES:
        return False
    catalog = {"course": COURSES, "service": SERVICES, "desk": DESKS}[QUERIES[kind][0]]
    return ident in catalog


def lookup_knowledge(kind: QueryKind, ident: str) -> dict:
    if not known_selection(kind, ident):
        raise ValueError("Choose a matching resource in the campus catalog.")
    resource_kind, pattern = QUERIES[kind]
    selected = resource(resource_kind, ident)
    graph = campus_graph()
    # The template and IRI are selected entirely from the campus catalog.
    # VALUES makes the displayed query executable verbatim in SPARQL tools.
    query = PREFIXES + pattern.replace("WHERE {", f"WHERE {{\n  VALUES ?selected {{ <{selected}> }}", 1)
    rows = [
        {str(key): value.toPython() for key, value in row.asdict().items()}
        for row in graph.query(query)
    ]
    root = {"id": ident, "label": str(graph.value(selected, RDFS.label)), "kind": resource_kind}
    edges = []
    if resource_kind == "course":
        # Include real direct edges among the matching nodes so prerequisite
        # chains never imply that a transitive dependency is direct.
        ids = {ident, *(row["id"] for row in rows)}
        for code in sorted(ids):
            for prerequisite in sorted(COURSES[code]["prerequisites"]):
                if prerequisite in ids:
                    edges.append({"from": code, "to": prerequisite, "relation": "requires"})
    return {"kind": kind, "root": root, "rows": rows, "edges": edges, "query": query}


def turtle() -> str:
    return campus_graph().serialize(format="turtle")


if __name__ == "__main__":
    target = ROOT / "data" / "campus_ontology.ttl"
    target.write_text(turtle(), encoding="utf-8")
    print(f"Wrote {target.name} with {len(campus_graph())} triples.")
