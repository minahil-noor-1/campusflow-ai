"""Matched offline retrieval evaluation: shared evidence admission, separate rankings."""
from __future__ import annotations
from statistics import mean
from .service_catalog import read_data, suggest_service
from .knowledge import search_policy
from .routing import GUARD
from .vector_index import hybrid_search, index_info

METHODS=("local","bm25","vector","hybrid")
def benchmark(dataset="challenge"):
    cases=read_data("retrieval_challenge.json")["cases"] if dataset=="challenge" else read_data("evaluation_cases.json")["retrieval"]
    summaries=[];observed=[]
    for case in cases:
        methods={}
        for method in METHODS:
            q=case["question"];focus=case["service"] or suggest_service(q)["service"]
            if method=="local": docs=search_policy(q,"local",case["service"])["sources"]
            elif GUARD.search(q): docs=[]
            else: docs,_=hybrid_search(q,focus,mode=method)
            ids=[p["id"] for p in docs[:3]]
            rank=next((i+1 for i,x in enumerate(ids) if x in case["expected"]),None)
            methods[method]={"retrieved":ids,"rank":rank,"correct":bool(rank) if case["expected"] else not ids}
        observed.append({**case,"methods":methods})
    answerable=[r for r in observed if r["expected"]];unsupported=[r for r in observed if not r["expected"]]
    for method in METHODS:
        ranks=[r["methods"][method]["rank"] for r in answerable]
        summaries.append({"method":method,"hit_at_1":round(mean(r==1 for r in ranks),4),
                          "hit_at_3":round(mean(r is not None for r in ranks),4),
                          "mrr":round(mean(1/r if r else 0 for r in ranks),4),
                          "abstention":round(mean(r["methods"][method]["correct"] for r in unsupported),4)})
    return {"dataset":dataset,"total":len(cases),"answerable":len(answerable),"unsupported":len(unsupported),
            "index":index_info(),"summary":summaries,"cases":observed,
            "note":"Authored diagnostic data. BM25 and LSA baselines share the hybrid evidence gate and intent prior; fusion is the only difference. Expected IDs represent acceptable evidence, not free-text answer correctness."}
