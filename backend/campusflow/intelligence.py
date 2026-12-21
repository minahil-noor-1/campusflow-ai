from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass
from typing import Callable, TypeVar

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .campus import ROOT

T = TypeVar("T", bound=dict)
LOG = logging.getLogger(__name__)

# Only the application's read-only tools may be retried after a connection
# failure. Do not replay unknown or future state-changing tools.
READ_ONLY_TOOLS = frozenset({
    "lookup_policy", "interpret_request", "check_semester_plan",
    "find_prerequisites", "get_office_status", "query_campus_graph",
    "inspect_plan_prerequisites", "explore_semester_plans", "service_evidence",
    "infer_campus_facts", "mine_case_process",
})


def _parameters() -> StdioServerParameters:
    # SDK inherits a small safe environment. Supply additional OS paths used
    # by Windows Python/runtime DLL loading without copying API secrets.
    platform_paths = (
        "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
        "PATH", "TEMP", "TMP", "TMPDIR", "USERPROFILE", "APPDATA",
        "LOCALAPPDATA", "PROGRAMDATA", "HOME",
    )
    env = {key: os.environ[key] for key in platform_paths if key in os.environ}
    if "CAMPUSFLOW_RUNTIME" in os.environ:
        env["CAMPUSFLOW_RUNTIME"] = os.environ["CAMPUSFLOW_RUNTIME"]
    env.update({
        "PYTHONPATH": str(ROOT / "backend"),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        # Relevant only if a changed/missing vector index needs retraining.
        # Avoid expensive thread-pool startup for small CPU-only matrices.
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    })
    return StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", "-u", "-m", "campusflow.mcp_server"],
        cwd=str(ROOT),
        env=env,
        encoding="utf-8",
    )


@dataclass(frozen=True)
class _Attempt:
    result: dict | None
    stage: str
    reason: str = ""
    retryable: bool = True


def _debug_enabled() -> bool:
    return os.getenv("CAMPUSFLOW_MCP_DEBUG", "").lower() in {"1", "true", "yes"}


async def _attempt(name: str, arguments: dict, timeout: float) -> _Attempt:
    received: dict | None = None
    stage = "process startup"
    try:
        with anyio.fail_after(timeout):
            async with stdio_client(_parameters()) as (read, write):
                stage = "session initialization"
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    stage = "tool call"
                    result = await session.call_tool(name, arguments)
                    if result.isError:
                        # An explicit tool error is a real response, not a
                        # transport failure. Do not needlessly repeat it.
                        if _debug_enabled():
                            messages = [item.text[:500] for item in result.content
                                        if item.type == "text"]
                            LOG.warning("MCP diagnostic: %s returned tool error: %s", name, messages)
                        return _Attempt(None, stage, "server reported a tool error", False)
                    stage = "response decoding"
                    if isinstance(result.structuredContent, dict):
                        received = result.structuredContent
                    else:
                        for item in result.content:
                            if item.type == "text":
                                data = json.loads(item.text)
                                if isinstance(data, dict):
                                    received = data
                                    break
                    if received is None:
                        return _Attempt(None, stage, "no structured object in tool response", False)
                    # The complete response is saved before closing the pipes.
                    stage = "session shutdown"
    except Exception as exc:
        # A completed call remains successful even if Windows is slow to
        # close the child process. Do not invent a successful transport.
        if received is not None:
            if _debug_enabled():
                LOG.warning("MCP diagnostic: %s received its response; shutdown raised %s",
                            name, type(exc).__name__, exc_info=True)
            return _Attempt(received, stage)
        if _debug_enabled():
            LOG.warning("MCP diagnostic: %s failed during %s", name, stage, exc_info=True)
        return _Attempt(None, stage, type(exc).__name__)
    return _Attempt(received, stage)


async def call_mcp(name: str, arguments: dict, fallback: Callable[[], T]) -> tuple[dict, str]:
    # Each retry opens a fresh real session; only actual MCP results receive
    # the MCP label. One bounded retry handles transient process/pipe failures.
    timeouts = (35, 45) if name in READ_ONLY_TOOLS else (35,)
    for number, timeout in enumerate(timeouts, 1):
        attempt = await _attempt(name, arguments, timeout)
        if attempt.result is not None:
            return attempt.result, "MCP over stdio"
        retry = number < len(timeouts) and attempt.retryable
        LOG.warning("MCP %s attempt %d failed during %s (%s); %s.",
                    name, number, attempt.stage, attempt.reason,
                    "retrying once" if retry else "using local fallback")
        if not retry:
            break
        await anyio.sleep(0.15)
    return await anyio.to_thread.run_sync(fallback), "Local fallback"
