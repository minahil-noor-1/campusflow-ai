"""Transport and dependency regressions for the Phase 9 Windows hotfix."""
from __future__ import annotations

import os
import subprocess
import sys
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from campusflow import intelligence
from campusflow.campus import ROOT


class OfflineVectorRuntimeTests(TestCase):
    def test_hybrid_runs_in_fresh_process_without_numpy(self):
        # The normal query path must not depend on BLAS or native DLL loading.
        # Keep the original NumPy matrix/normalization tests in phase nine.
        script = """
import sys
class NoNumPy:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "numpy" or fullname.startswith("numpy."):
            raise ImportError("NumPy intentionally unavailable")
sys.meta_path.insert(0, NoNumPy())
from campusflow.mcp_server import lookup_policy
answer = lookup_policy(
    "What documents are required when checking out a projector?",
    "hybrid", "equipment_loan")
assert answer["retrieval"] == "Offline LSA + BM25 hybrid", answer
assert answer["ranking"]["ranked"], answer
assert answer["ranking"]["index"]["dimensions"] == 64
assert "numpy" not in sys.modules
"""
        env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
        done = subprocess.run([sys.executable, "-X", "utf8", "-c", script],
                              env=env, cwd=ROOT, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class MCPRecoveryTests(IsolatedAsyncioTestCase):
    async def test_transient_failure_retries_real_mcp(self):
        real_attempt = intelligence._attempt
        attempts = []

        async def once_then_real(name, arguments, timeout):
            attempts.append(timeout)
            if len(attempts) == 1:
                return intelligence._Attempt(None, "tool call", "TimeoutError")
            return await real_attempt(name, arguments, timeout)

        def no_fallback():
            raise AssertionError("Unexpected fallback")

        with patch.object(intelligence, "_attempt", side_effect=once_then_real):
            with self.assertLogs("campusflow.intelligence", level="WARNING"):
                result, transport = await intelligence.call_mcp(
                    "lookup_policy",
                    {"question": "What documents are required when checking out a projector?",
                     "method": "hybrid", "service": "equipment_loan"},
                    no_fallback,
                )
        self.assertEqual(attempts, [35, 45])
        self.assertEqual(transport, "MCP over stdio")
        self.assertEqual(result["retrieval"], "Offline LSA + BM25 hybrid")
        self.assertTrue(result["ranking"]["ranked"])

    async def test_transport_exhaustion_keeps_honest_local_label(self):
        failed = intelligence._Attempt(None, "session initialization", "TimeoutError")
        with patch.object(intelligence, "_attempt", new_callable=AsyncMock, return_value=failed) as attempt:
            with self.assertLogs("campusflow.intelligence", level="WARNING") as log:
                answer, transport = await intelligence.call_mcp(
                    "lookup_policy", {}, lambda: {"local": True})
        self.assertEqual(attempt.await_count, 2)
        self.assertEqual(transport, "Local fallback")
        self.assertEqual(answer, {"local": True})
        self.assertIn("session initialization", "\n".join(log.output))
        self.assertIn("using local fallback", "\n".join(log.output))

    async def test_no_replay_of_tool_error_or_unknown_tool(self):
        for name, outcome in (
            ("lookup_policy", intelligence._Attempt(None, "tool call", "server error", False)),
            ("future_write_tool", intelligence._Attempt(None, "tool call", "TimeoutError")),
        ):
            with self.subTest(name=name):
                with patch.object(intelligence, "_attempt", new_callable=AsyncMock, return_value=outcome) as attempt:
                    with self.assertLogs("campusflow.intelligence", level="WARNING"):
                        _, transport = await intelligence.call_mcp(name, {}, lambda: {"local": True})
                self.assertEqual(attempt.await_count, 1)
                self.assertEqual(transport, "Local fallback")
