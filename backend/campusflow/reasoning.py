"""Bounded RDFS/OWL rule materializer with provenance and catalog integrity audit.

Supports subclass, subproperty, inverse, declared transitivity and two-link
property chains on the bundled instance graph; not a complete OWL DL reasoner.
"""
from __future__ import annotations
from functools import lru_cache

from rdflib import Graph, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, RDFS, OWL

from .ontology import CF, DATA, campus_graph, resource
from .service_catalog import SERVICES, COURSES, DESKS, DOCUMENTS, POLICIES

RULES=("rdfs:subClassOf","rdfs:subPropertyOf","owl:inverseOf","owl:TransitiveProperty","owl:propertyChainAxiom")


def render(term):
    if isinstance(term,URIRef) and str(term).startswith(str(CF)):return "cf:"+str(term)[len(str(CF)):]
    if isinstance(term,URIRef) and str(term).startswith(str(DATA)):return str(term)[len(str(DATA)):]
    if term==RDF.type:return "rdf:type"
    return str(term)


def materialize(asserted:Graph) -> tuple[Graph,dict]:
    g=Graph()
    for prefix,namespace in asserted.namespaces():g.bind(prefix,namespace)
    for t in asserted:g.add(t)
    proofs={}
    while True:
        additions={}
        def infer(t,rule,premises):
            if t not in g and t not in additions:additions[t]={"rule":rule,"premises":[[render(x) for x in p] for p in premises]}
        for a,b in sorted(g.subject_objects(RDFS.subClassOf),key=lambda p:tuple(map(str,p))):
            for subject in sorted(g.subjects(RDF.type,a),key=str):
                infer((subject,RDF.type,b),RULES[0],[(subject,RDF.type,a),(a,RDFS.subClassOf,b)])
        for a,b in sorted(g.subject_objects(RDFS.subPropertyOf),key=lambda p:tuple(map(str,p))):
            for x,y in sorted(g.subject_objects(a),key=lambda p:tuple(map(str,p))):
                infer((x,b,y),RULES[1],[(x,a,y),(a,RDFS.subPropertyOf,b)])
        for a,b in sorted(g.subject_objects(OWL.inverseOf),key=lambda p:tuple(map(str,p))):
            for forward,back in ((a,b),(b,a)):
                for x,y in sorted(g.subject_objects(forward),key=lambda p:tuple(map(str,p))):
                    infer((y,back,x),RULES[2],[(x,forward,y),(a,OWL.inverseOf,b)])
        for prop in sorted(g.subjects(RDF.type,OWL.TransitiveProperty),key=str):
            for x,y in sorted(g.subject_objects(prop),key=lambda p:tuple(map(str,p))):
                for z in sorted(g.objects(y,prop),key=str):
                    infer((x,prop,z),RULES[3],[(x,prop,y),(y,prop,z),(prop,RDF.type,OWL.TransitiveProperty)])
        for prop,chain in sorted(g.subject_objects(OWL.propertyChainAxiom),key=lambda p:str(p[0])):
            links=list(Collection(g,chain))
            if len(links)!=2:continue
            a,b=links
            for x,y in sorted(g.subject_objects(a),key=lambda p:tuple(map(str,p))):
                for z in sorted(g.objects(y,b),key=str):
                    infer((x,prop,z),RULES[4],[(x,a,y),(y,b,z)])
        if not additions:break
        for t,proof in additions.items():g.add(t);proofs[t]=proof
    return g,proofs


@lru_cache(maxsize=1)
def inferred():
    return materialize(campus_graph())


def consistency(g:Graph) -> list[str]:
    issues=[]
    for a,b in g.subject_objects(OWL.disjointWith):
        for x in set(g.subjects(RDF.type,a)) & set(g.subjects(RDF.type,b)):
            issues.append(f"{render(x)} belongs to disjoint types {render(a)} and {render(b)}")
    for x in g.subjects(CF.dependsOnCourse,None):
        if (x,CF.dependsOnCourse,x) in g:issues.append(f"Cyclic course dependency: {render(x)}")
    for ident,item in SERVICES.items():
        root=resource("service",ident)
        steps=list(g.objects(root,CF.hasStep))
        if len(steps)!=len(item["route"]):issues.append(f"Incorrect number of workflow steps: {ident}");continue
        positions=[]
        for step in steps:
            pos=g.value(step,CF.position);desk=g.value(step,CF.reviewDesk)
            if pos is None or desk is None:issues.append(f"Missing step position or desk: {ident}");continue
            positions.append((int(pos),str(desk).rsplit("/",1)[-1]))
        if [d for _,d in sorted(positions)]!=item["route"]:issues.append(f"Workflow order differs from catalog: {ident}")
    for ident,course in COURSES.items():
        for pre in course["prerequisites"]:
            if pre not in COURSES or not set(course["programs"])<=set(COURSES[pre]["programs"]) or min(COURSES[pre]["semesters"])>=min(course["semesters"]):
                issues.append(f"Invalid catalog prerequisite: {ident} → {pre}")
    for ident,p in POLICIES.items():
        if p["document"] not in DOCUMENTS or DOCUMENTS[p["document"]]["service"]!=p["service"]:
            issues.append(f"Policy document/service mismatch: {ident}")
    return sorted(set(issues))


def inspect(kind:str,ident:str) -> dict:
    catalog={"course":COURSES,"service":SERVICES,"desk":DESKS}
    if kind not in catalog or ident not in catalog[kind]:raise ValueError("Choose a catalog resource")
    root=resource(kind,ident);g,proofs=inferred()
    # Query only the inferred facts associated with the selected subject; explicit terms stay separate.
    query=f"""SELECT ?predicate ?object WHERE {{ VALUES ?subject {{ <{root}> }} ?subject ?predicate ?object . }} ORDER BY ?predicate ?object"""
    facts=[]
    for row in g.query(query):
        t=(root,row.predicate,row.object)
        if t in proofs:facts.append({"subject":render(root),"predicate":render(row.predicate),"object":render(row.object),**proofs[t]})
    counts={rule:sum(p["rule"]==rule for p in proofs.values()) for rule in RULES}
    issues=consistency(g)
    return {"subject":render(root),"asserted":len(campus_graph()),"inferred":len(proofs),"total":len(g),
            "facts":facts,"rules":counts,"issues":issues,"consistent":not issues,"query":query}


def inferred_turtle() -> str:
    return inferred()[0].serialize(format="turtle")
