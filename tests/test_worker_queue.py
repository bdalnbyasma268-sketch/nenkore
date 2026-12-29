"""Unit & integration tests for SequentialWorkerQueue, persistent worker memory, and TeamMcpServer."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from tonytak_cc.core.config import settings_from_dict
from tonytak_cc.core.worker_queue import SequentialWorkerQueue
from tonytak_cc.mcp_team_server import TeamMcpServer
from tonytak_cc.web.server import SESSION_HEADER, WebServer


def _make_mock_worker_agy(path: Path, state_log: Path) -> Path:
    code = f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path

state_log = Path({str(state_log)!r})
args = sys.argv[1:]
prompt = ""
if "-p" in args:
    prompt = args[args.index("-p") + 1]
conv_arg = ""
if "--conversation" in args:
    conv_arg = args[args.index("--conversation") + 1]
role = Path(os.environ.get("HOME", "")).name

# Track active concurrency to prove strictly 1-at-a-time execution
lock_marker = state_log.parent / "concurrent_active.log"
with lock_marker.open("a", encoding="utf-8") as fh:
    fh.write(f"START {{role}} {{os.getpid()}} {{time.time():.3f}}\\n")

conv_id = conv_arg or f"agy_mem_{{role}}_001"
print(json.dumps({{"event": "init", "conversation_id": conv_id, "init": {{}}}}), flush=True)

with state_log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "role": role,
        "conv_arg": conv_arg,
        "has_skip_perms": "--dangerously-skip-permissions" in args,
        "has_no_server": "--no-server" in args,
        "prompt": prompt[:500],
    }}) + "\\n")

if "SLEEP_FOREVER" in prompt:
    print(json.dumps({{"event": "step_update", "step_update": {{
        "conversation_id": conv_id, "step_index": 1, "state": "ACTIVE",
        "step_type": "agent_response", "text_delta": "Partial work done before stop."
    }}}}), flush=True)
    time.sleep(30)
    sys.exit(0)

if "FAIL_ONCE" in prompt:
    marker = state_log.parent / f"failed_once_{{role}}"
    if not marker.exists():
        marker.write_text("1", encoding="utf-8")
        sys.stderr.write("transient boom error\\n")
        sys.stderr.flush()
        with lock_marker.open("a", encoding="utf-8") as fh:
            fh.write(f"END {{role}} {{os.getpid()}} {{time.time():.3f}}\\n")
        sys.exit(1)

if "EXPIRED_CONV" in prompt and conv_arg == "stale_conv_999":
    sys.stderr.write("Error: conversation not found\\n")
    sys.stderr.flush()
    with lock_marker.open("a", encoding="utf-8") as fh:
        fh.write(f"END {{role}} {{os.getpid()}} {{time.time():.3f}}\\n")
    sys.exit(1)

time.sleep(0.45 if "SLOW_PARALLEL" in prompt else 0.15)
reply = f"DONE role={{role}} conv={{conv_id}} resumed={{bool(conv_arg)}}"
print(json.dumps({{"event": "step_update", "step_update": {{
    "conversation_id": conv_id, "step_index": 1, "state": "DONE",
    "step_type": "agent_response", "text_delta": reply
}}}}), flush=True)
print(json.dumps({{"event": "result", "result": {{
    "conversation_id": conv_id, "status": "SUCCESS", "response": reply
}}}}), flush=True)
with lock_marker.open("a", encoding="utf-8") as fh:
    fh.write(f"END {{role}} {{os.getpid()}} {{time.time():.3f}}\\n")
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


class WorkerQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles = self.root / "profiles"
        self.data = self.root / "data"
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        for role in ("architect", "frontend", "media_qa"):
            (self.profiles / role / ".gemini" / "antigravity-cli").mkdir(parents=True)
            (self.profiles / role / ".config").mkdir(parents=True)
        self.state_log = self.root / "runs.jsonl"
        self.mock_agy = _make_mock_worker_agy(self.root / "mock_worker_agy", self.state_log)
        self.queue = SequentialWorkerQueue(
            db_path=self.data / "worker_orchestrator.db",
            profiles_dir=self.profiles,
            data_dir=self.data,
            agy_bin=str(self.mock_agy),
            lock_path=self.root / "worker.lock",
            meta_path=self.root / "worker.meta",
            poll_interval=0.1,
            retry_delay=0.15,
            use_fast_home=True,
        )
        self.queue.start()

    def tearDown(self) -> None:
        self.queue.shutdown()
        self._tmp.cleanup()

    def test_strictly_sequential_execution_and_auto_advance(self) -> None:
        j1 = self.queue.enqueue(role="architect", task="Build contract", working_dir=self.workspace)
        j2 = self.queue.enqueue(role="frontend", task="Build UI", working_dir=self.workspace)

        r1 = self.queue.wait_for_job(j1["id"], timeout=10.0)
        r2 = self.queue.wait_for_job(j2["id"], timeout=10.0)
        assert r1 is not None and r2 is not None
        self.assertEqual(r1["status"], "done")
        self.assertEqual(r2["status"], "done")

        # Verify strictly 1 active worker at any moment (START -> END -> START -> END)
        events = [
            ln.split()[0]
            for ln in (self.root / "concurrent_active.log").read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        self.assertEqual(events, ["START", "END", "START", "END"])

        runs = [json.loads(ln) for ln in self.state_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual([r["role"] for r in runs], ["architect", "frontend"])
        self.assertTrue(all(r["has_skip_perms"] and r["has_no_server"] for r in runs))

    def test_auto_retry_on_error_and_memory_resume_after_stop(self) -> None:
        # 1. Auto-retry on transient failure
        j_fail = self.queue.enqueue(
            role="media_qa",
            task="FAIL_ONCE verify build",
            working_dir=self.workspace,
            max_retries=2,
        )
        done_retry = self.queue.wait_for_job(j_fail["id"], timeout=10.0)
        assert done_retry is not None
        self.assertEqual(done_retry["status"], "done")
        self.assertEqual(done_retry["attempt"], 2)

        # 2. Run architect once -> saves native conversation_id & memory
        j_a1 = self.queue.enqueue(role="architect", task="Step 1 schema", working_dir=self.workspace)
        done_a1 = self.queue.wait_for_job(j_a1["id"], timeout=10.0)
        assert done_a1 is not None and done_a1["status"] == "done"
        saved_conv = done_a1["agy_conversation_id"]
        self.assertEqual(saved_conv, "agy_mem_architect_001")

        # 3. Start architect on long job and STOP it mid-run -> memory MUST stay intact!
        j_stop = self.queue.enqueue(role="architect", task="SLEEP_FOREVER long task", working_dir=self.workspace)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            cur = self.queue.store.get_job(j_stop["id"])
            if cur and cur["status"] == "running" and cur["output_tail"]:
                break
            time.sleep(0.05)
        stopped = self.queue.stop_job(j_stop["id"])
        assert stopped is not None
        self.assertEqual(stopped["status"], "stopped")
        time.sleep(0.25)

        # 4. Restart architect -> MUST pass saved `--conversation agy_mem_architect_001`!
        j_a2 = self.queue.enqueue(role="architect", task="Continue step 2", working_dir=self.workspace)
        done_a2 = self.queue.wait_for_job(j_a2["id"], timeout=10.0)
        assert done_a2 is not None
        self.assertEqual(done_a2["status"], "done")
        self.assertIn("resumed=True", done_a2["output_tail"])

        mem = self.queue.store.get_memory("architect", str(self.workspace))
        assert mem is not None
        self.assertEqual(mem["agy_conversation_id"], saved_conv)
        self.assertGreaterEqual(mem["run_count"], 2)

        # 5. If upstream conversation expires, engine falls back seamlessly injecting memory ledger!
        self.queue.store.record_memory_checkpoint(
            role="frontend",
            working_dir=str(self.workspace),
            agy_conversation_id="stale_conv_999",
            task="Old finished frontend work",
            status="done",
            summary="Built navbar and auth screen",
            increment_run=True,
        )
        j_exp = self.queue.enqueue(role="frontend", task="EXPIRED_CONV add footer", working_dir=self.workspace)
        done_exp = self.queue.wait_for_job(j_exp["id"], timeout=10.0)
        assert done_exp is not None
        self.assertEqual(done_exp["status"], "done")
        runs = [json.loads(ln) for ln in self.state_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        fallback_run = runs[-1]
        self.assertEqual(fallback_run["role"], "frontend")
        self.assertEqual(fallback_run["conv_arg"], "")
        self.assertIn("Built navbar and auth screen", fallback_run["prompt"])

    def test_parallel_concurrency_distinct_roles_and_same_role_serialization(self) -> None:
        # Default must be 1 (sequential)
        self.assertEqual(self.queue.get_max_concurrent(), 1)

        # Raise concurrency to 3 for powerful PCs / Commander parallel requests
        self.assertEqual(self.queue.set_max_concurrent(3), 3)
        self.assertEqual(self.queue.snapshot()["max_concurrent"], 3)

        j_a1 = self.queue.enqueue(role="architect", task="SLOW_PARALLEL arch 1", working_dir=self.workspace)
        j_f1 = self.queue.enqueue(role="frontend", task="SLOW_PARALLEL front 1", working_dir=self.workspace)
        j_m1 = self.queue.enqueue(role="media_qa", task="SLOW_PARALLEL media 1", working_dir=self.workspace)
        j_a2 = self.queue.enqueue(role="architect", task="SLOW_PARALLEL arch 2", working_dir=self.workspace)

        results = [
            self.queue.wait_for_job(jid, timeout=15.0)
            for jid in (j_a1["id"], j_f1["id"], j_m1["id"], j_a2["id"])
        ]
        for res in results:
            assert res is not None
            self.assertEqual(res["status"], "done")

        # Architect's second job MUST have waited for architect's first job and resumed its saved memory!
        assert results[3] is not None
        self.assertIn("resumed=True", results[3]["output_tail"])

        # Inspect active overlap timeline
        active_total = 0
        max_total = 0
        per_role: dict[str, int] = {}
        max_per_role: dict[str, int] = {}
        for ln in (self.root / "concurrent_active.log").read_text(encoding="utf-8").splitlines():
            parts = ln.split()
            if len(parts) < 2:
                continue
            ev, role = parts[0], parts[1]
            if ev == "START":
                active_total += 1
                per_role[role] = per_role.get(role, 0) + 1
                max_total = max(max_total, active_total)
                max_per_role[role] = max(max_per_role.get(role, 0), per_role[role])
            elif ev == "END":
                active_total = max(0, active_total - 1)
                per_role[role] = max(0, per_role.get(role, 0) - 1)

        # Distinct roles ran truly concurrently in parallel (>= 2 overlapping)
        self.assertGreaterEqual(max_total, 2)
        self.assertLessEqual(max_total, 3)
        # Same role NEVER ran two jobs simultaneously!
        self.assertEqual(max_per_role.get("architect", 0), 1)
        self.assertEqual(max_per_role.get("frontend", 0), 1)
        self.assertEqual(max_per_role.get("media_qa", 0), 1)


class TeamMcpAndWebWorkerApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles = self.root / "profiles"
        self.data = self.root / "data"
        self.config = self.root / "config"
        self.chrome = self.root / "chrome"
        self.ws = self.root / "ws"
        for d in (
            self.profiles / "architect",
            self.profiles / "frontend",
            self.data,
            self.config,
            self.chrome,
            self.ws,
        ):
            d.mkdir(parents=True, exist_ok=True)
        self.state_log = self.root / "api_runs.jsonl"
        self.mock_agy = _make_mock_worker_agy(self.root / "mock_api_agy", self.state_log)
        self.settings = settings_from_dict(
            {
                "profiles_dir": str(self.profiles),
                "data_dir": str(self.data),
                "config_dir": str(self.config),
                "chrome_config_dir": str(self.chrome),
                "agy_bin": str(self.mock_agy),
            }
        )
        self.web_srv = WebServer(
            settings=self.settings,
            settings_path=self.config / "settings.json",
            session_token="test_worker_tok_123",
            enable_background_poll=False,
            enable_warmup=False,
            enable_persistent_sessions=False,
        )
        self.web_srv.worker_queue.poll_interval = 0.1
        self.web_srv.worker_queue.retry_delay = 0.1
        self.test_server = TestServer(self.web_srv.app)
        self.client = TestClient(self.test_server)
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.web_srv.shutdown()
        await self.client.close()
        self._tmp.cleanup()

    async def test_web_api_and_mcp_server_protocol(self) -> None:
        headers = {SESSION_HEADER: "test_worker_tok_123"}

        # Default execution_policy is "auto" and max_concurrent_workers is 1 (CPU-safe default)
        resp_s = await self.client.get("/api/settings", headers=headers)
        self.assertEqual(resp_s.status, 200)
        sdata = await resp_s.json()
        self.assertEqual(sdata["settings"]["execution_policy"], "auto")
        self.assertEqual(sdata["settings"]["max_concurrent_workers"], 1)

        # Dynamic concurrency endpoint clamps cleanly and persists
        r_conc = await self.client.post("/api/workers/concurrency", headers=headers, json={"max_concurrent": 4})
        self.assertEqual(r_conc.status, 200)
        cdata = await r_conc.json()
        self.assertEqual(cdata["max_concurrent"], 4)
        self.assertEqual(cdata["queue"]["max_concurrent"], 4)
        self.assertEqual(self.web_srv.worker_queue.get_max_concurrent(), 4)

        r_clamp = await self.client.post("/api/workers/concurrency", headers=headers, json={"max_concurrent": 99})
        self.assertEqual((await r_clamp.json())["max_concurrent"], 12)
        r_reset = await self.client.put("/api/settings", headers=headers, json={"max_concurrent_workers": 1})
        self.assertEqual(r_reset.status, 200)
        self.assertEqual((await r_reset.json())["settings"]["max_concurrent_workers"], 1)
        self.assertEqual(self.web_srv.worker_queue.get_max_concurrent(), 1)

        # Enqueue a 2-worker parallel pipeline via HTTP API -> automatically raises concurrency >= 2
        resp_q = await self.client.post(
            "/api/workers/enqueue",
            headers=headers,
            json={
                "working_dir": str(self.ws),
                "parallel": True,
                "jobs": [
                    {"role": "architect", "task": "Design API"},
                    {"role": "frontend", "task": "Build View"},
                ],
            },
        )
        self.assertEqual(resp_q.status, 201)
        qdata = await resp_q.json()
        self.assertEqual(len(qdata["jobs"]), 2)
        self.assertGreaterEqual(qdata["queue"]["max_concurrent"], 2)

        # Wait for both jobs to complete sequentially
        for _ in range(60):
            r_poll = await self.client.get("/api/workers/queue", headers=headers)
            snap = await r_poll.json()
            done_jobs = [j for j in snap["jobs"] if j["status"] == "done"]
            if len(done_jobs) >= 2:
                break
            await self._async_sleep(0.1)

        r_mem = await self.client.get("/api/workers/memory", headers=headers)
        mdata = await r_mem.json()
        roles_in_mem = {m["role"] for m in mdata["memories"]}
        self.assertIn("architect", roles_in_mem)
        self.assertIn("frontend", roles_in_mem)

        # Test TeamMcpServer JSON-RPC protocol directly against the same DB
        mcp = TeamMcpServer(settings=self.settings)
        try:
            init_resp = mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            assert init_resp is not None
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "team-orchestrator")

            list_resp = mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            assert list_resp is not None
            tool_names = {t["name"] for t in list_resp["result"]["tools"]}
            for expected in (
                "list_team_roles",
                "get_team_status",
                "queue_worker",
                "queue_pipeline",
                "set_worker_concurrency",
                "run_worker",
                "get_worker_queue",
                "get_worker_memory",
                "stop_worker",
                "retry_worker",
            ):
                self.assertIn(expected, tool_names)

            conc_resp = mcp.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 25,
                    "method": "tools/call",
                    "params": {"name": "set_worker_concurrency", "arguments": {"max_concurrent": 3}},
                }
            )
            assert conc_resp is not None
            self.assertFalse(conc_resp["result"]["isError"])
            conc_payload = json.loads(conc_resp["result"]["content"][0]["text"])
            self.assertEqual(conc_payload["max_concurrent"], 3)

            call_resp = mcp.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_worker_memory", "arguments": {}},
                }
            )
            assert call_resp is not None
            self.assertFalse(call_resp["result"]["isError"])
            payload = json.loads(call_resp["result"]["content"][0]["text"])
            self.assertGreaterEqual(len(payload["memories"]), 2)
        finally:
            mcp.close()

    @staticmethod
    async def _async_sleep(sec: float) -> None:
        import asyncio

        await asyncio.sleep(sec)


if __name__ == "__main__":
    unittest.main()
