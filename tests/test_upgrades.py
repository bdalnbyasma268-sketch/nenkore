"""Comprehensive unit & integration tests for tonytak Control Center v2.5 upgrades."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from tonytak_cc.core.automations import AutomationScheduler, AutomationStore
from tonytak_cc.core.config import settings_from_dict
from tonytak_cc.core.git_worktree import (
    browse_directories,
    create_worktree,
    discard_worktree,
    get_worktree_diff,
    is_git_repo,
    merge_worktree,
)
from tonytak_cc.core.interfaces import AccountRecord, QuotaSlot
from tonytak_cc.core.mcp_bridge import (
    delete_mcp_server,
    inspect_mcp_config,
    save_rule_file,
    toggle_mcp_server,
    upsert_mcp_server,
)
from tonytak_cc.core.smart_router import (
    compute_adaptive_concurrency,
    is_quota_or_rate_limit_error,
    pick_best_account,
    sample_host_resources,
)
from tonytak_cc.core.token_tracker import TokenTracker
from tonytak_cc.core.worker_queue import SequentialWorkerQueue
from tonytak_cc.web.server import SESSION_HEADER, WebServer


def _make_upgrade_mock_agy(path: Path, event_log: Path) -> Path:
    code = f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path

log_file = Path({str(event_log)!r})
args = sys.argv[1:]
prompt = args[args.index("-p") + 1] if "-p" in args else ""
role = Path(os.environ.get("HOME", "")).name

with log_file.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"ev": "START", "role": role, "cwd": os.getcwd(), "prompt": prompt[:200]}}) + "\\n")

if "QUOTA_FAIL_ARCHITECT" in prompt and role == "architect":
    sys.stderr.write("Error 429: RESOURCE_EXHAUSTED quota limit reached\\n")
    sys.stderr.flush()
    sys.exit(1)

if "WRITE_WORKTREE_FILE" in prompt:
    Path("worker_feature.txt").write_text("built by " + role + "\\n", encoding="utf-8")

time.sleep(0.08)
reply = f"OK role={{role}}"
print(json.dumps({{"event": "init", "conversation_id": f"conv_{{role}}_1"}}), flush=True)
print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": reply}}}}), flush=True)
with log_file.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"ev": "END", "role": role}}) + "\\n")
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


class CoreUpgradesTests(unittest.TestCase):
    def test_smart_router_and_adaptive_guard(self) -> None:
        self.assertTrue(is_quota_or_rate_limit_error("HTTP 429 Too Many Requests"))
        self.assertTrue(is_quota_or_rate_limit_error("RESOURCE_EXHAUSTED: weekly limit reached"))
        self.assertFalse(is_quota_or_rate_limit_error("SyntaxError: invalid token"))

        r_low = AccountRecord(
            role="architect",
            squad="Squad 1",
            email="a@example.com",
            tier="Free",
            state="active",
            gemini_weekly=QuotaSlot(available=True, percent=12, remaining_exact=12.0),
            gemini_5h=QuotaSlot(available=True, percent=20, remaining_exact=20.0),
        )
        r_high = AccountRecord(
            role="frontend",
            squad="Squad 2",
            email="f@example.com",
            tier="Pro",
            state="active",
            model_families=("Gemini", "Claude"),
            gemini_weekly=QuotaSlot(available=True, percent=94, remaining_exact=94.0),
            gemini_5h=QuotaSlot(available=True, percent=96, remaining_exact=96.0),
            claude_weekly=QuotaSlot(available=True, percent=85, remaining_exact=85.0),
        )
        best = pick_best_account([r_low, r_high], requested_model="Claude Sonnet 5.5")
        self.assertTrue(best["ok"])
        self.assertEqual(best["role"], "frontend")

        fallback = pick_best_account([r_low, r_high], requested_model="Gemini Hydrogen", exclude_roles=["frontend"])
        self.assertTrue(fallback["ok"])
        self.assertEqual(fallback["role"], "architect")
        self.assertTrue(fallback["fallback_used"])

        hw = sample_host_resources()
        self.assertIn("cpu_percent", hw)
        self.assertIn("mem_percent", hw)
        self.assertIn(hw["pressure"], ("ok", "warn", "high"))

        high_res = compute_adaptive_concurrency(
            6,
            {"cpu_percent": 92.0, "mem_percent": 50.0, "pressure": "high"},
            adaptive_enabled=True,
        )
        self.assertEqual(high_res["effective"], 1)
        self.assertTrue(high_res["throttled"])

        warn_res = compute_adaptive_concurrency(
            6,
            {"cpu_percent": 75.0, "mem_percent": 50.0, "pressure": "warn"},
            adaptive_enabled=True,
        )
        self.assertEqual(warn_res["effective"], 3)

    def test_git_worktree_create_diff_merge_and_discard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            wt_base = root / "worktrees"
            repo.mkdir()
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "t@local",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "t@local",
            }
            subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
            (repo / "README.md").write_text("hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), env=env, check=True, capture_output=True)

            self.assertTrue(is_git_repo(repo))
            wt = create_worktree(repo, wt_base, "job_01", "frontend")
            self.assertTrue(wt["ok"], wt)
            wt_dir = Path(wt["worktree_path"])
            (wt_dir / "added.txt").write_text("parallel feature\n", encoding="utf-8")

            diff_res = get_worktree_diff(wt_dir, repo, wt["branch"])
            self.assertTrue(diff_res["ok"])
            self.assertIn("added.txt", diff_res["diff"])

            merged = merge_worktree(repo, wt_dir, wt["branch"], cleanup=True, worktrees_base=wt_base)
            self.assertTrue(merged["ok"], merged)
            self.assertTrue((repo / "added.txt").is_file())
            self.assertFalse(wt_dir.exists())

            # Containment check on discard outside worktrees_base
            bad = discard_worktree(repo, repo, "tcc/frontend/evil", worktrees_base=wt_base)
            self.assertFalse(bad["ok"])

            browsed = browse_directories(root)
            self.assertTrue(browsed["ok"])
            self.assertTrue(any(e["name"] == "repo" and e["is_git"] for e in browsed["entries"]))

    def test_automations_playbooks_and_mcp_bridge_interactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = AutomationStore(root / "auto.db")
            created = store.create_automation("Daily Sync", "refresh_quotas", schedule_type="daily", daily_hhmm="08:30")
            self.assertEqual(created["kind"], "refresh_quotas")
            self.assertEqual(len(store.list_automations()), 1)

            triggered = []
            sched = AutomationScheduler(store, on_trigger=lambda a: (triggered.append(a["id"]) or {"ok": True}))
            r = sched.run_now(created["id"])
            self.assertTrue(r["ok"])
            self.assertEqual(triggered, [created["id"]])
            self.assertEqual(store.get_automation(created["id"])["run_count"], 1)

            expanded = store.expand_playbook("full_feature_dag", topic="Auth UI", working_dir=str(root))
            self.assertEqual(len(expanded["steps"]), 4)
            self.assertIn("plan", expanded["steps"][1]["depends_on"])

            # Interactive MCP config & rules security containment
            mcp_path = root / "mcp_config.json"
            up = upsert_mcp_server("demo-mcp", "python3", ["-m", "demo"], {"API_KEY": "secret123"}, mcp_path)
            self.assertTrue(up["ok"])
            self.assertIn("demo-mcp", inspect_mcp_config(mcp_path)["servers"])
            self.assertEqual(inspect_mcp_config(mcp_path)["servers"]["demo-mcp"]["env"]["API_KEY"], "[REDACTED]")

            tog_off = toggle_mcp_server("demo-mcp", False, mcp_path)
            self.assertTrue(tog_off["ok"])
            self.assertIn("demo-mcp", tog_off["mcp_config"]["disabled_servers"])
            tog_on = toggle_mcp_server("demo-mcp", True, mcp_path)
            self.assertIn("demo-mcp", tog_on["mcp_config"]["servers"])
            dl = delete_mcp_server("demo-mcp", mcp_path)
            self.assertTrue(dl["ok"])

            allowed_dir = root / "shared"
            allowed_dir.mkdir()
            ok_rule = save_rule_file(allowed_dir / "COMPANY_RULES.md", "# Rules\nBe fast.", allowed_roots=[allowed_dir])
            self.assertTrue(ok_rule["ok"])
            bad_name = save_rule_file(allowed_dir / "evil.sh", "rm -rf /", allowed_roots=[allowed_dir])
            self.assertFalse(bad_name["ok"])
            bad_escape = save_rule_file(root / "AGENTS.md", "escape", allowed_roots=[allowed_dir])
            self.assertFalse(bad_escape["ok"])

    def test_worker_queue_dag_failover_and_memory_transfer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / "profiles"
            data = root / "data"
            ws = root / "ws"
            ws.mkdir()
            for r in ("architect", "frontend", "media_qa"):
                (profiles / r / ".gemini" / "antigravity-cli").mkdir(parents=True)
            ev_log = root / "ev.jsonl"
            mock_agy = _make_upgrade_mock_agy(root / "mock_agy", ev_log)
            q = SequentialWorkerQueue(
                db_path=data / "wq.db",
                profiles_dir=profiles,
                data_dir=data,
                agy_bin=str(mock_agy),
                lock_path=root / "w.lock",
                meta_path=root / "w.meta",
                poll_interval=0.05,
                retry_delay=0.08,
                max_concurrent=3,
                auto_failover=True,
            )
            q.start()
            try:
                # 1. DAG: plan -> build -> qa
                dag_jobs = q.enqueue_dag(
                    [
                        {"key": "p", "role": "architect", "task": "Plan API"},
                        {"key": "b", "role": "frontend", "task": "Build UI", "depends_on": ["p"]},
                        {"key": "q", "role": "media_qa", "task": "Audit", "depends_on": ["b"]},
                    ],
                    working_dir=ws,
                )
                for j in dag_jobs:
                    done = q.wait_for_job(j["id"], timeout=10.0)
                    assert done is not None
                    self.assertEqual(done["status"], "done")

                events = [json.loads(ln) for ln in ev_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
                starts = [e["role"] for e in events if e["ev"] == "START"]
                self.assertEqual(starts, ["architect", "frontend", "media_qa"])

                # 2. Auto-failover when architect hits 429 quota error
                j_fo = q.enqueue(role="architect", task="QUOTA_FAIL_ARCHITECT build feature", working_dir=ws)
                done_fo = q.wait_for_job(j_fo["id"], timeout=10.0)
                assert done_fo is not None
                self.assertEqual(done_fo["status"], "done")
                self.assertNotEqual(done_fo["role"], "architect")
                self.assertIn("architect", done_fo["failover_from"])

                # 3. Memory edit + handoff transfer
                edited = q.store.update_memory_summary("architect", str(ws), "Contract finalized for v2.5")
                assert edited is not None
                self.assertIn("Contract finalized", edited["summary"])
                handed = q.store.transfer_memory("architect", "media_qa", str(ws))
                assert handed is not None
                self.assertIn("Handoff from @architect", handed["summary"])
            finally:
                q.shutdown()

    def test_token_tracker_branch_export_edit_search_analytics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with TokenTracker(root / "hist.db") as trk:
                conv = trk.create_conversation("Alpha Chat", working_dir=str(root))
                self.assertEqual(conv["working_dir"], str(root))
                m1 = trk.add_turn(
                    conv["id"],
                    "user",
                    "Check <script>alert(1)</script> deployment",
                    attachments=[{"filename": "shot.png", "is_image": True}],
                )
                m2 = trk.add_turn(conv["id"], "assistant", "Deployment looks solid.")
                trk.record_token_usage(
                    conv["id"],
                    m2["id"],
                    account_role="altoy",
                    model="Gemini Hydrogen",
                    input_tokens=100,
                    output_tokens=50,
                )

                # Search finds both user & assistant messages containing "deployment"
                found = trk.global_search("deployment")
                self.assertEqual(len(found["messages"]), 2)

                # Export HTML escapes script tag
                exp_html = trk.export_conversation(conv["id"], "html")
                assert exp_html is not None
                self.assertNotIn("<script>alert(1)</script>", exp_html[2])
                self.assertIn("&lt;script&gt;", exp_html[2])

                # Branch creates cloned conversation
                branched = trk.branch_conversation(conv["id"], m1["id"])
                assert branched is not None
                self.assertEqual(len(trk.get_messages(branched["id"])), 1)

                # Truncate from m2
                deleted = trk.delete_messages_from(conv["id"], m2["id"])
                self.assertEqual(deleted, 1)
                self.assertEqual(len(trk.get_messages(conv["id"])), 1)

                # Analytics returns 14 daily buckets
                an = trk.compute_daily_analytics([], days=14)
                self.assertEqual(len(an["days"]), 14)


class WebUpgradesIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        dirs = (
            "profiles/architect",
            "profiles/frontend",
            "profiles/media_qa",
            "profiles/shared",
            "data",
            "config",
            "chrome",
            "ws",
        )
        for d in dirs:
            (self.root / d).mkdir(parents=True, exist_ok=True)
        self.settings = settings_from_dict(
            {
                "profiles_dir": str(self.root / "profiles"),
                "data_dir": str(self.root / "data"),
                "config_dir": str(self.root / "config"),
                "chrome_config_dir": str(self.root / "chrome"),
            }
        )
        self.srv = WebServer(
            settings=self.settings,
            settings_path=self.root / "config" / "settings.json",
            session_token="upg_tok_777",
            enable_background_poll=False,
            enable_warmup=False,
            enable_persistent_sessions=False,
        )
        self.test_server = TestServer(self.srv.app)
        self.client = TestClient(self.test_server)
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.srv.shutdown()
        await self.client.close()
        self._tmp.cleanup()

    async def test_all_v25_http_endpoints(self) -> None:
        h = {SESSION_HEADER: "upg_tok_777"}

        # System resources & workspace browser
        r_hw = await self.client.get("/api/system/resources", headers=h)
        self.assertEqual(r_hw.status, 200)
        self.assertIn("cpu_percent", (await r_hw.json())["resources"])

        r_ws = await self.client.get(f"/api/workspaces/browse?path={self.root}", headers=h)
        self.assertEqual(r_ws.status, 200)
        self.assertTrue((await r_ws.json())["ok"])

        # Upload & secure retrieval (+ traversal block)
        b64 = base64.b64encode(b"hello image bytes").decode("ascii")
        r_up = await self.client.post(
            "/api/uploads",
            headers=h,
            json={"filename": "diagram.png", "content_base64": b64, "mime_type": "image/png"},
        )
        self.assertEqual(r_up.status, 201)
        att = (await r_up.json())["attachment"]
        self.assertTrue(att["is_image"])
        r_get_att = await self.client.get(att["url"], headers=h)
        self.assertEqual(r_get_att.status, 200)
        self.assertEqual(await r_get_att.read(), b"hello image bytes")

        r_bad_att = await self.client.get("/api/uploads/..%2Fsettings.json", headers=h)
        self.assertIn(r_bad_att.status, (400, 404))

        # Conversation working_dir, branch, export, search, analytics
        r_conv = await self.client.post(
            "/api/conversations",
            headers=h,
            json={"title": "Upgrade Spec", "working_dir": str(self.root / "ws")},
        )
        self.assertEqual(r_conv.status, 201)
        cid = (await r_conv.json())["conversation"]["id"]
        self.srv.token_tracker.add_turn(cid, "user", "UniqueKeywordXYZ explain architecture")

        r_srch = await self.client.get("/api/search?q=UniqueKeywordXYZ", headers=h)
        self.assertEqual(r_srch.status, 200)
        self.assertEqual(len((await r_srch.json())["messages"]), 1)

        r_br = await self.client.post(f"/api/conversations/{cid}/branch", headers=h, json={})
        self.assertEqual(r_br.status, 201)
        self.assertIn("(Branch)", (await r_br.json())["conversation"]["title"])

        r_exp = await self.client.get(f"/api/conversations/{cid}/export?format=md", headers=h)
        self.assertEqual(r_exp.status, 200)
        self.assertIn("UniqueKeywordXYZ", await r_exp.text())

        r_an = await self.client.get("/api/tokens/analytics?days=7", headers=h)
        self.assertEqual(r_an.status, 200)
        self.assertEqual(len((await r_an.json())["days"]), 7)

        # Playbooks & Automations CRUD
        r_pb = await self.client.get("/api/playbooks", headers=h)
        self.assertEqual(r_pb.status, 200)
        self.assertGreaterEqual(len((await r_pb.json())["playbooks"]), 4)

        r_au = await self.client.post(
            "/api/automations",
            headers=h,
            json={"name": "Hourly Check", "kind": "refresh_quotas", "interval_minutes": 30},
        )
        self.assertEqual(r_au.status, 201)
        aid = (await r_au.json())["automation"]["id"]
        r_pat = await self.client.patch(f"/api/automations/{aid}", headers=h, json={"enabled": False})
        self.assertEqual(r_pat.status, 200)
        self.assertEqual((await self.client.delete(f"/api/automations/{aid}", headers=h)).status, 200)

        # Memory update + transfer
        r_mu = await self.client.put(
            "/api/workers/memory/architect",
            headers=h,
            json={"working_dir": str(self.root / "ws"), "summary": "Schema v2 ready"},
        )
        self.assertEqual(r_mu.status, 200)
        r_mt = await self.client.post(
            "/api/workers/memory/transfer",
            headers=h,
            json={"from_role": "architect", "to_role": "frontend", "working_dir": str(self.root / "ws")},
        )
        self.assertEqual(r_mt.status, 200)

        # Rules editor containment check
        rule_path = self.root / "profiles" / "shared" / "COMPANY_RULES.md"
        r_rsave = await self.client.put("/api/rules/file", headers=h, json={"path": str(rule_path), "content": "# OK"})
        self.assertEqual(r_rsave.status, 200)
        r_rbad = await self.client.put("/api/rules/file", headers=h, json={"path": "/etc/passwd", "content": "nope"})
        self.assertEqual(r_rbad.status, 400)

        # Settings export / import (zero OAuth tokens)
        r_sexp = await self.client.get("/api/settings/export", headers=h)
        self.assertEqual(r_sexp.status, 200)
        bundle = (await r_sexp.json())["bundle"]
        self.assertNotIn("ya29.", json.dumps(bundle))
        r_simp = await self.client.post("/api/settings/import", headers=h, json={"bundle": bundle})
        self.assertEqual(r_simp.status, 200)
        self.assertTrue((await r_simp.json())["imported"]["settings"])
        await asyncio.sleep(0)


if __name__ == "__main__":
    unittest.main()
