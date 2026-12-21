from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path

from .case_store import runtime_dir
from .service_catalog import POLICIES, suggest_service

STOP_WORDS = frozenset(
    "a an are as at be can could do does for from had has have how i in is it me my of on or our please "
    "should that the their them this to up use was what when where which who will with would you your campus "
    "student request information need about get take can does provide submit required".split()
)
INTENT_PATTERNS = (
    ("submission", r"submission deadline|deadline to submit|when .* submit|submission window|how many days .* submit|missed .* deadline"),
    ("deadline", r"how long|turnaround|response time|how soon|calendar hours"),
    ("exception", r"\blate\b|already|what if|unavailable|full|wrong|exception|overdue"),
    ("process", r"approvals?|in what order|who reviews"),
    ("requirements", r"what (?:(?:information|details|evidence|documents) )?(?:do i |should i |must i )?(?:provide|include|need)|requirements|documents|checklist|required"),
    ("outcome", r"what happens after|next step|collect|pickup|result of"),
    ("process", r"how (?:can|do|to)|procedure|process"),
    ("submission", r"\bdeadline\b"),
)

def terms(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z\d]+", text.lower()) if word not in STOP_WORDS and len(word) > 1]


def searchable_text(document: dict) -> str:
    return " ".join(document[field] for field in ("title", "section", "text"))


COUNTS = {ident: Counter(terms(searchable_text(document))) for ident, document in POLICIES.items()}
FREQUENCY = Counter(word for counts in COUNTS.values() for word in counts)
REVISION = hashlib.sha256(json.dumps(POLICIES, sort_keys=True).encode()).hexdigest()[:12]


def vector(counts: Counter) -> dict[str, float]:
    return {
        word: (1 + math.log(count)) * (1 + math.log((1 + len(POLICIES)) / (1 + FREQUENCY[word])))
        for word, count in counts.items()
    }


VECTORS = {ident: vector(counts) for ident, counts in COUNTS.items()}
NORMS = {ident: math.sqrt(sum(weight * weight for weight in weights.values())) for ident, weights in VECTORS.items()}


def question_intent(question: str) -> str | None:
    for intent, pattern in INTENT_PATTERNS:
        if re.search(pattern, question.lower()):
            return intent
    return None


def lexical_search(question: str, limit: int = 3, service: str | None = None) -> list[dict]:
    keywords = set(terms(question))
    query = vector(Counter(word for word in terms(question) if word in FREQUENCY))
    query_norm = math.sqrt(sum(weight * weight for weight in query.values()))
    intent = question_intent(question)
    if intent == "submission" and service and not any(
        doc["intent"] == "submission" and doc["service"] == service for doc in POLICIES.values()
    ):
        intent = "deadline"
    ranked = []
    for ident, weights in VECTORS.items():
        item = POLICIES[ident]
        if service and item["service"] != service:
            continue
        common = query.keys() & weights.keys()
        cosine = (sum(query[word] * weights[word] for word in common) / (query_norm * NORMS[ident])
                  if common else 0)
        strong_matches = {word for word in common if FREQUENCY[word] <= len(POLICIES) // 6}
        if not service and (not strong_matches or len(common) < min(2, len(keywords)) or len(common) / len(keywords) < 0.4):
            continue
        generic = {"long", "soon", "review", "target", "deadline", "documents", "details", "requirements", "procedure",
                   "process", "approval", "approvals", "order", "include", "window", "submitted", "submitting",
                   "days", "hours", "calendar", "time", "status", "decision", "next", "step", "required", "information"}
        topical = keywords - generic
        if service and topical and not common and not (intent and topical <= {"more", "exact", "specific"}):
            continue
        score = cosine + (0.50 if item.get("intent") == intent and intent else 0)
        if ident == "CF-FEE-01" and intent == "requirements":
            score += 0.25
        if service and not intent and item.get("intent") in {"requirements", "process"}:
            score += 0.18
        if score >= 0.12:
            ranked.append((score, ident))
    return [{**POLICIES[ident], "score": round(score, 3)} for score, ident in sorted(ranked, reverse=True)[:limit]]


def ready_marker() -> Path:
    return runtime_dir() / "policy-index" / f"ready-{REVISION}"


def index_collection():
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    folder = runtime_dir() / "policy-index"
    folder.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(folder), settings=Settings(anonymized_telemetry=False))
    return client.get_or_create_collection(
        f"campusflow-policy-{REVISION}", embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )


def build_semantic_index() -> None:
    collection = index_collection()
    collection.upsert(
        ids=list(POLICIES), documents=[searchable_text(doc) for doc in POLICIES.values()],
        metadatas=[{"service": doc["service"] or "general"} for doc in POLICIES.values()],
    )
    ready_marker().touch()


def semantic_search(question: str, limit: int = 3, service: str | None = None) -> list[dict]:
    filters = {"where": {"service": service}} if service else {}
    result = index_collection().query(query_texts=[question], n_results=limit, **filters)
    ids = result["ids"][0]
    distances = result["distances"][0]
    return [{**POLICIES[ident], "score": round(1 - distance, 3)} for ident, distance in zip(ids, distances)
            if ident in POLICIES and distance <= 0.50]


def compose(sources: list[dict], question: str) -> tuple[str, list[dict]]:
    if not sources:
        return "The campus policy library has no matching evidence for this question.", []
    primary = sources[0]
    intent = question_intent(question)
    secondary = next((source for source in sources[1:] if source["document"] == primary["document"]
                      and source["intent"] != primary["intent"]), None)
    # A focused question gets one direct passage. For general questions add a different section.
    selected = [primary] if intent or secondary is None else [primary, secondary]
    return primary["text"], [{"text": source["text"], "source": source["id"]} for source in selected]


def search_policy(question: str, method: str = "local", service: str | None = None) -> dict:
    from .routing import GUARD
    if GUARD.search(question):
        return {"retrieval": "Local TF-IDF", "sources": [], "answer": "This question requests an unsupported or unauthorized action. Ask about a campus policy without personal credentials.", "guidance": []}
    focus = service or suggest_service(question)["service"]
    lexical = lexical_search(question, service=focus)
    retrieval = "Local TF-IDF"
    sources = lexical
    result = {}
    if method == "hybrid":
        try:
            from .vector_index import hybrid_search
            sources, audit = hybrid_search(question, focus)
            retrieval = "Offline LSA + BM25 hybrid"
            result["ranking"] = audit
        except (OSError, ValueError, ImportError, RuntimeError, sqlite3.Error):
            result["notice"] = "Offline vector index unavailable; local TF-IDF evidence retained."
    elif method == "semantic":
        if ready_marker().is_file():
            try:
                semantic = semantic_search(question, service=focus)
            except Exception:
                result["notice"] = "Vector index unavailable. Check the embedding setup."
            else:
                if semantic:
                    retrieval = "Chroma vector search"
                    ordered = lexical[:1] if question_intent(question) else []
                    combined = {item["id"]: item for item in ordered}
                    for item in semantic + lexical:
                        combined.setdefault(item["id"], item)
                    sources = list(combined.values())[:4]
        else:
            result["notice"] = "Run enable_semantic_windows.bat to build the vector index for this library."
    answer, guidance = compose(sources, question)
    return {**result, "retrieval": retrieval, "sources": sources, "answer": answer, "guidance": guidance}


if __name__ == "__main__":
    build_semantic_index()
    print(f"Indexed {len(POLICIES)} policy passages.")
