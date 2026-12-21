"""Optional free-model OpenRouter tool round-trip. Never sends personal inputs."""
from __future__ import annotations

import json
import os

import httpx
import anyio
from collections import Counter
from dotenv import dotenv_values

from .campus import ROOT
from .intelligence import call_mcp
from .service_catalog import POLICIES, SERVICES

INTENTS = ("requirements", "process", "deadline", "exception", "submission", "outcome")
URL = "https://openrouter.ai/api/v1/chat/completions"


def configuration() -> tuple[str, str]:
    file = dotenv_values(ROOT / ".env") if (ROOT / ".env").is_file() else {}
    return (os.environ.get("OPENROUTER_API_KEY", file.get("OPENROUTER_API_KEY") or "").strip(),
            os.environ.get("CAMPUSFLOW_LLM_MODEL", file.get("CAMPUSFLOW_LLM_MODEL") or "").strip())


def llm_ready() -> bool:
    key, model = configuration()
    return bool(key and model.endswith(":free"))


def exact_evidence(service: str, intent: str) -> dict:
    return {"sources": [p for p in POLICIES.values() if p["service"] == service and p["intent"] == intent]}


async def select_public_evidence(service: str, purpose: str, *, client: httpx.AsyncClient | None = None, sample: bool = False) -> dict:
    """Two bounded requests. LLM chooses a read-only MCP call then evidence IDs.
    Only catalog content and fixed task labels are sent. Output is checked against exact tool results.
    """
    if service not in SERVICES or purpose not in ("intake", "staff"):
        raise ValueError("Unrecognized public task")
    key, model = configuration()
    if not key or not model.endswith(":free"):
        raise ValueError("Configure a tool-capable free model first.")
    item = SERVICES[service]
    messages = [
        {"role": "system", "content": "You choose a read-only policy evidence tool for a fictional university. "
         "Call service_evidence once with a valid category. After receiving results, return JSON "
         "with source_ids, an array of up to 3 passage IDs from that tool. Never invent IDs."},
        {"role": "user", "content": json.dumps({"service": item["name"], "task": purpose,
                                               "checklist": item["checklist"]})},
    ]
    tools = [{"type": "function", "function": {"name": "service_evidence",
        "description": "Return authoritative campus policy passages for one evidence category.",
        "parameters": {"type": "object", "properties": {"intent": {"type": "string", "enum": list(INTENTS)}},
                       "required": ["intent"], "additionalProperties": False}}}]
    owned = client is None
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(18), follow_redirects=False)
    async def completion(extra: dict) -> dict:
        response = await client.post(URL, headers={"Authorization": f"Bearer {key}"}, json={
            "model": model, "messages": messages, "temperature": 0.45 if sample else 0, "max_tokens": 320,
            **extra,
        })
        response.raise_for_status()
        return response.json()["choices"][0]["message"]
    try:
        first = await completion({"tools": tools, "tool_choice": "required"})
        calls = first.get("tool_calls") or []
        if len(calls) != 1 or calls[0]["function"]["name"] != "service_evidence":
            raise ValueError("Unsupported tool call")
        call = calls[0]
        args = json.loads(call["function"]["arguments"])
        if not isinstance(args, dict) or set(args) != {"intent"} or args["intent"] not in INTENTS:
            raise ValueError("Invalid tool arguments")
        evidence, transport = await call_mcp("service_evidence", {"service": service, "intent": args["intent"]},
                                             lambda: exact_evidence(service, args["intent"]))
        # Accept only canonical passage IDs belonging to the requested service and intent.
        sources = {p["id"]: POLICIES[p["id"]] for p in evidence["sources"] if p.get("id") in POLICIES
                   and POLICIES[p["id"]]["service"] == service and POLICIES[p["id"]]["intent"] == args["intent"]}
        if not sources:
            raise ValueError("No matching tool evidence")
        messages.extend([{"role": "assistant", "content": first.get("content"), "tool_calls": calls},
                         {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(list(sources.values()))}])
        second = await completion({"tools": tools, "tool_choice": "none"})
        if second.get("tool_calls"):
            raise ValueError("Tool budget exceeded")
        selected = json.loads(second["content"])["source_ids"]
        if not isinstance(selected, list) or not 1 <= len(selected) <= 3 or any(not isinstance(i, str) or i not in sources for i in selected):
            raise ValueError("LLM response did not cite retrieved passages")
        return {"model": model, "tool": "service_evidence", "transport": transport,
                "intent": args["intent"], "sources": [sources[i] for i in dict.fromkeys(selected)]}
    finally:
        if owned:
            await client.aclose()



async def consensus_public_evidence(service: str, purpose: str) -> dict:
    """Three independent public-only tool round-trips; require agreement on intent and passage ID.
    Provider failures count as non-votes. No fabricated majority or generated policy text.
    """
    runs = []
    async def sample():
        try:
            with anyio.fail_after(40):
                result = await select_public_evidence(service, purpose, sample=True)
            runs.append(result)
        except Exception:
            runs.append(None)
    async with anyio.create_task_group() as group:
        for _ in range(3):
            group.start_soon(sample)
    valid = [r for r in runs if r is not None]
    votes = Counter((r["intent"], p["id"]) for r in valid for p in r["sources"])
    agreed = sorted(((pair,count) for pair,count in votes.items() if count>=2),key=lambda row:(-row[1],row[0]))
    details = {"attempted": 3, "valid": len(valid),
               "votes": [{"intent": intent, "id": ident, "votes": count} for (intent,ident),count in sorted(votes.items())]}
    if not agreed:
        return {"status":"fallback", "notice":"No shared verified passage reached two of three independent selections. Local evidence retained.", "agreement":details}
    intent = agreed[0][0][0]
    ids = [ident for ((category,ident),_) in agreed if category==intent]
    source = next(r for r in valid if r["intent"]==intent)
    return {"status":"verified", "model":source["model"], "tool":source["tool"], "transport":source["transport"],
            "intent":intent, "sources":[POLICIES[ident] for ident in ids[:3]], "agreement":details}
