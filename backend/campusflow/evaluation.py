"""Local diagnostic benchmark on explicitly labeled, fictional fixtures."""
from __future__ import annotations

from statistics import mean

from .routing import route, legacy
from .knowledge import search_policy
from .planning import search_alternatives
from .service_catalog import SERVICES, POLICIES, PlanInput, read_data, suggest_service, validate_plan

UNKNOWN = "unmatched"
LABELS = (*SERVICES, UNKNOWN)
DATA = read_data("evaluation_cases.json")


def ratio(a: int, b: int) -> float:
    return round(a / b, 4) if b else 0.0


def run_evaluation() -> dict:
    matrix = [[0 for _ in LABELS] for _ in LABELS]
    routing = []
    for case in DATA["routing"]:
        decision = route(case["text"])
        chosen, candidates = decision["service"], decision["candidates"]
        old, _ = legacy(case["text"])
        expected, predicted = case["expected"] or UNKNOWN, chosen or UNKNOWN
        matrix[LABELS.index(expected)][LABELS.index(predicted)] += 1
        routing.append({**case, "expected": expected, "predicted": predicted, "correct": expected == predicted,
                        "matched_terms": candidates[0]["matches"] if candidates else [], "concepts": candidates[0]["concepts"] if candidates else [],
                        "prototype": candidates[0]["prototype"] if candidates else None, "reason": decision["reason"],
                        "legacy": old or UNKNOWN, "margin": decision["margin"]})
    scores = []
    for i, label in enumerate(LABELS):
        support = sum(matrix[i])
        predicted = sum(row[i] for row in matrix)
        tp = matrix[i][i]
        scores.append({"label": label, "support": support, "predicted": predicted,
                       "precision": ratio(tp, predicted), "recall": ratio(tp, support),
                       "f1": ratio(2*tp, predicted+support)})
    answered = [case for case in routing if case["predicted"] != UNKNOWN]
    # Out-of-scope and ambiguous inputs share an abstain class.
    correct = sum(row["correct"] for row in routing)
    retrieval = []
    for case in DATA["retrieval"]:
        result = search_policy(case["question"], "local", case["service"])
        ids = [p["id"] for p in result["sources"][:3]]
        expected = set(case["expected"])
        rank = next((index+1 for index, ident in enumerate(ids) if ident in expected), None)
        retrieval.append({**case, "retrieved": ids, "rank": rank, "hit": rank is not None if expected else not ids,
                          "canonical": all(ident in POLICIES for ident in ids)})
    answerable = [row for row in retrieval if row["expected"]]
    no_answer = [row for row in retrieval if not row["expected"]]
    plans = []
    for case in DATA["plans"]:
        plan = PlanInput.model_validate(case["plan"])
        report = validate_plan(plan)
        alternatives = search_alternatives(plan)["alternatives"]
        verified = sum(validate_plan(PlanInput.model_validate(row["plan"]))["valid"] and row["plan"]["completed"] == plan.completed
                       for row in alternatives)
        plans.append({**case, "observed_valid": report["valid"], "issues": report["issues"], "correct": report["valid"] == case["expected_valid"],
                      "alternatives": len(alternatives), "verified_alternatives": verified})
    return {
        "version": DATA["version"], "description": DATA["description"],
        "routing": {"method": "Hybrid word/character TF-IDF + catalog concepts", "prototype_count": len(read_data("routing_examples.json")["examples"]),
                    "legacy_accuracy": ratio(sum(row["expected"]==row["legacy"] for row in routing),len(routing)),
                    "original_count": min(80,len(routing)), "original_accuracy": ratio(sum(row["correct"] for row in routing[:80]),min(80,len(routing))),
                    "original_legacy_accuracy": ratio(sum(row["expected"]==row["legacy"] for row in routing[:80]),min(80,len(routing))),
                    "labels": [{"id": label, "name": SERVICES[label]["name"] if label in SERVICES else "Unmatched / clarify"} for label in LABELS],
                    "matrix": matrix, "scores": scores, "cases": routing, "accuracy": ratio(correct,len(routing)),
                    "macro_precision": round(mean(r["precision"] for r in scores),4),
                    "macro_recall": round(mean(r["recall"] for r in scores),4),
                    "macro_f1": round(mean(r["f1"] for r in scores),4),
                    "micro_f1": ratio(correct,len(routing)),
                    "coverage": ratio(len(answered),len(routing)),
                    "answered_accuracy": ratio(sum(c["correct"] for c in answered),len(answered)),
                    "unmatched_recall": scores[-1]["recall"]},
        "retrieval": {"cases": retrieval, "hit_at_1": ratio(sum(row["rank"]==1 for row in answerable),len(answerable)),
                      "hit_at_3": ratio(sum(row["rank"] is not None for row in answerable),len(answerable)),
                      "mrr": round(mean(1/row["rank"] if row["rank"] else 0 for row in answerable),4),
                      "abstention_accuracy": ratio(sum(row["hit"] for row in no_answer),len(no_answer)),
                      "answerable": len(answerable), "unanswerable": len(no_answer)},
        "planning": {"cases": plans, "accuracy": ratio(sum(row["correct"] for row in plans),len(plans)),
                     "alternatives": sum(row["alternatives"] for row in plans),
                     "verified_alternatives": sum(row["verified_alternatives"] for row in plans)},
    }
