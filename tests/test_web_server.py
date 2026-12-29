"""Comprehensive unit & integration tests for TokenTracker, WebServer, and launcher."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from tonytak_cc.core.config import settings_from_dict
from tonytak_cc.core.interfaces import AccountRecord, QuotaSlot
from tonytak_cc.core.session_pool import PersistentAgySessionPool, prepare_fast_chat_home
from tonytak_cc.core.token_tracker import TokenTracker, parse_stream_json_line
from tonytak_cc.web import launcher
from tonytak_cc.web.server import SESSION_COOKIE, SESSION_HEADER, WebServer


def _make_fake_agy_stream_script(path: Path) -> Path:
    code = f"""#!{sys.executable}
import json, sys

events = [
    {{"type": "assistant", "conversation_id": "agy_sess_42", "delta": {{"text": "Hello "}}}},
    {{"type": "text", "text": "world! Secret ya29.supersecret_token_999999"}},
    {{"type": "tool_use", "id": "call_1", "name": "read_file",
      "input": {{"path": "/tmp/a.txt", "key": "sk-abcdefghijklmnop1234"}}}},
    {{"type": "tool_result", "id": "call_1", "name": "read_file",
      "status": "done", "output": "ok token=ya29.hidden_abc", "duration_ms": 17}},
    {{"type": "subagent", "id": "sub_1", "role": "worker_2",
      "status": "running", "focus": "Build API", "steps": ["step 1"]}},
    {{"type": "subagent", "id": "sub_1", "role": "worker_2",
      "status": "done", "focus": "Build API", "output_tail": "done sk-zzzzzzzzzzzzzzzzzzzz"}},
    {{"type": "usage", "usage": {{"input_tokens": 120, "output_tokens": 45, "cached_tokens": 30}}}},
    {{"type": "result", "status": "done", "conversation_id": "agy_sess_42"}},
]
for ev in events:
    sys.stdout.write(json.dumps(ev) + "\\n")
    sys.stdout.flush()
sys.stderr.write("debug note ya29.stderr_secret_123\\n")
sys.stderr.flush()
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _make_fake_agy_plain_script(path: Path) -> Path:
    code = f"""#!{sys.executable}
import sys
print("Plain line one")
print("Plain line two with ya29.plain_secret_777")
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _make_fake_agy_slow_script(path: Path) -> Path:
    code = f"""#!{sys.executable}
import json, sys, time
print(json.dumps({{"type": "text", "text": "starting..."}}), flush=True)
time.sleep(30)
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _make_fake_persistent_agy_script(path: Path) -> Path:
    code = f"""#!{sys.executable}
import json, os, sys, time

if "--effort" in sys.argv:
    sys.stderr.write("error: --effort is not supported\\n")
    sys.exit(2)
if "--no-server" not in sys.argv or "--input-format" not in sys.argv:
    sys.stderr.write("error: expected persistent stream-json flags\\n")
    sys.exit(2)

model = ""
if "--model" in sys.argv:
    idx = sys.argv.index("--model")
    if idx + 1 < len(sys.argv):
        model = sys.argv[idx + 1]

pid = os.getpid()
conv_id = f"agy_persist_{{pid}}"
print(json.dumps({{"event": "init", "conversation_id": conv_id, "init": {{"model": model}}}}), flush=True)

turn_num = 0
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    content = str((msg.get("message") or {{}}).get("content") or "")
    turn_num += 1
    if content.startswith("SLEEP"):
        print(
            json.dumps(
                {{
                    "event": "step_update",
                    "step_update": {{
                        "conversation_id": conv_id,
                        "step_index": turn_num,
                        "state": "ACTIVE",
                        "step_type": "agent_response",
                        "text_delta": f"PID={{pid}} sleeping...",
                    }},
                }}
            ),
            flush=True,
        )
        time.sleep(30)
        break

    sys.stderr.write("stderr trace ya29.persist_stderr_secret_111\\n")
    sys.stderr.flush()
    reply = f"PID={{pid}} TURN={{turn_num}} ECHO={{content}}"
    usage = {{"input_tokens": 20, "output_tokens": 10, "cached_tokens": 5, "total_tokens": 30}}
    print(
        json.dumps(
            {{
                "event": "step_update",
                "step_update": {{
                    "conversation_id": conv_id,
                    "step_index": turn_num,
                    "state": "ACTIVE",
                    "step_type": "agent_response",
                    "text_delta": reply,
                }},
            }}
        ),
        flush=True,
    )
    print(
        json.dumps(
            {{
                "event": "result",
                "result": {{
                    "conversation_id": conv_id,
                    "status": "SUCCESS",
                    "response": reply,
                    "usage": usage,
                }},
            }}
        ),
        flush=True,
    )
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _make_fake_reject_input_format_script(path: Path) -> Path:
    code = f"""#!{sys.executable}
import json, sys

if "--input-format" in sys.argv:
    sys.stderr.write("error: unknown flag --input-format\\n")
    sys.stderr.flush()
    sys.exit(2)

prompt = ""
if "-p" in sys.argv:
    idx = sys.argv.index("-p")
    if idx + 1 < len(sys.argv):
        prompt = sys.argv[idx + 1]
has_no_server = "--no-server" in sys.argv
print(json.dumps({{"type": "text", "text": f"SINGLE_SHOT:{{has_no_server}}:{{prompt}}"}}), flush=True)
print(json.dumps({{"type": "result", "status": "done"}}), flush=True)
"""
    path.write_text(code, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class TokenTrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "studio_history.db"
        self.tracker = TokenTracker(self.db_path)

    def tearDown(self) -> None:
        self.tracker.close()
        self._tmp.cleanup()

    def test_wal_mode_and_empty_fresh_db(self) -> None:
        conn = sqlite3.connect(str(self.db_path))
        try:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")
            usage_cnt = conn.execute("SELECT COUNT(*) FROM token_usage").fetchone()[0]
            snap_cnt = conn.execute("SELECT COUNT(*) FROM quota_snapshots").fetchone()[0]
            self.assertEqual(usage_cnt, 0)
            self.assertEqual(snap_cnt, 0)
        finally:
            conn.close()

    def test_conversation_crud_search_pin_archive_delete(self) -> None:
        c1 = self.tracker.create_conversation(
            title="Alpha Plan", project="core", model="Gemini Hydrogen", effort="High"
        )
        c2 = self.tracker.create_conversation(
            title="Beta UI", project="web", model="Claude Sonnet 5.5", effort="Medium"
        )

        self.tracker.update_conversation(c1["id"], pinned=True, title="Alpha Pinned")
        items = self.tracker.list_conversations()
        self.assertEqual([c["id"] for c in items], [c1["id"], c2["id"]])
        self.assertTrue(items[0]["pinned"])
        self.assertEqual(items[0]["title"], "Alpha Pinned")

        found = self.tracker.list_conversations(q="beta")
        self.assertEqual([c["id"] for c in found], [c2["id"]])

        self.tracker.update_conversation(c2["id"], archived=True)
        self.assertEqual(len(self.tracker.list_conversations(include_archived=False)), 1)
        self.assertEqual(len(self.tracker.list_conversations(include_archived=True)), 2)

        t1 = self.tracker.add_turn(
            c1["id"],
            role="assistant",
            content="reply ya29.secret_turn",
            tool_events=[{"id": "t1", "title": "rg", "output": "sk-1234567890abcdefgh"}],
            subagents=[{"id": "s1", "role": "worker_1", "status": "done"}],
        )
        self.assertNotIn("ya29.", t1["content"])
        self.assertNotIn("sk-1234567890", json.dumps(t1["tool_events"]))

        msgs = self.tracker.get_messages(c1["id"])
        self.assertEqual(len(msgs), 1)
        self.assertEqual(len(msgs[0]["tool_events"]), 1)
        self.assertEqual(len(msgs[0]["subagents"]), 1)

        self.assertTrue(self.tracker.delete_conversation(c1["id"]))
        self.assertIsNone(self.tracker.get_conversation(c1["id"]))
        self.assertEqual(self.tracker.get_messages(c1["id"]), [])

    def test_parse_stream_json_line_variants_and_redaction(self) -> None:
        ev_text = parse_stream_json_line(
            json.dumps({"type": "content_block_delta", "delta": {"text": "hi ya29.abc123"}})
        )
        self.assertEqual(ev_text["kind"], "text")
        self.assertIn("[REDACTED_OAUTH_TOKEN]", ev_text["text"])

        ev_asst = parse_stream_json_line(
            json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "hello"}]}})
        )
        self.assertEqual(ev_asst["kind"], "text")
        self.assertEqual(ev_asst["text"], "hello")

        ev_tool = parse_stream_json_line(
            json.dumps({"type": "tool_use", "id": "tc1", "name": "bash", "input": {"cmd": "ls"}})
        )
        self.assertEqual(ev_tool["kind"], "tool")
        self.assertEqual(ev_tool["title"], "bash")
        self.assertEqual(ev_tool["status"], "running")

        ev_tool_res = parse_stream_json_line(
            json.dumps({"type": "tool_result", "id": "tc1", "output": "ok sk-abcdefghijklmnop1234", "duration_ms": 9})
        )
        self.assertEqual(ev_tool_res["kind"], "tool")
        self.assertEqual(ev_tool_res["status"], "done")
        self.assertNotIn("sk-abcdef", ev_tool_res["output"])

        ev_agent = parse_stream_json_line(
            json.dumps({"type": "subagent", "id": "a1", "role": "frontend", "status": "running", "focus": "UI"})
        )
        self.assertEqual(ev_agent["kind"], "subagent")
        self.assertEqual(ev_agent["squad"], "Squad 2: Engineering & Build")

        ev_usage = parse_stream_json_line(
            json.dumps({"type": "usage", "usage": {"input_tokens": 10, "output_tokens": 20}})
        )
        self.assertEqual(ev_usage["kind"], "usage")
        self.assertEqual(ev_usage["usage"]["total_tokens"], 30)

        ev_res = parse_stream_json_line(
            json.dumps({"type": "result", "result": "done", "conversation_id": "c99", "total_tokens": 50})
        )
        self.assertEqual(ev_res["kind"], "result")
        self.assertEqual(ev_res["conversation_id"], "c99")
        self.assertEqual(ev_res["usage"]["total_tokens"], 50)

        ev_raw = parse_stream_json_line("plain text line with 1//refresh_secret_token")
        self.assertEqual(ev_raw["kind"], "raw")
        self.assertNotIn("1//refresh", ev_raw["text"])

    def test_token_usage_honesty_and_quota_summary_math(self) -> None:
        conv = self.tracker.create_conversation(title="Usage Test", model="Gemini Hydrogen")
        u_meas = self.tracker.record_token_usage(
            conv["id"],
            "turn_1",
            account_role="altoy",
            account_email="boss@example.com",
            model="Gemini Hydrogen",
            effort="High",
            input_tokens=100,
            output_tokens=25,
            cached_tokens=10,
        )
        self.assertEqual(u_meas["measurement_kind"], "measured")
        self.assertEqual(u_meas["total_tokens"], 125)

        u_unavail = self.tracker.record_token_usage(
            conv["id"],
            "turn_2",
            account_role="worker_1",
            model="Gemini Hydrogen",
        )
        self.assertEqual(u_unavail["measurement_kind"], "unavailable")
        self.assertIsNone(u_unavail["input_tokens"])
        self.assertIsNone(u_unavail["output_tokens"])
        self.assertIsNone(u_unavail["total_tokens"])

        accounts = [
            AccountRecord(
                role="altoy",
                email="boss@example.com",
                state="active",
                tier="Paid: Pro / Ultra",
                gemini_weekly=QuotaSlot(available=True, percent=80, text="80%", reset="2026-12-30T00:00Z"),
                gemini_5h=QuotaSlot(available=True, percent=60, text="60%", reset="2026-12-28T23:00Z"),
                claude_weekly=QuotaSlot(available=True, percent=50, text="50%", reset="2026-12-30T00:00Z"),
            ),
            AccountRecord(
                role="worker_1",
                email="w1@example.com",
                state="active",
                tier="Free / Google AI Plus",
                gemini_weekly=QuotaSlot(available=True, percent=40, text="40%", reset="2026-12-31T00:00Z"),
            ),
            AccountRecord(
                role="worker_2",
                state="not_signed_in",
                tier="Not Signed In",
                placeholder=True,
            ),
        ]
        snapped = self.tracker.record_quota_snapshot(accounts)
        self.assertEqual(snapped, 2)

        summary = self.tracker.compute_token_summary(accounts)
        gt = summary["grand_total"]
        self.assertEqual(gt["input_tokens"], 100)
        self.assertEqual(gt["output_tokens"], 25)
        self.assertEqual(gt["cached_tokens"], 10)
        self.assertEqual(gt["total_tokens"], 125)
        self.assertEqual(gt["measured_turns"], 1)
        self.assertEqual(gt["estimated_turns"], 0)
        self.assertEqual(gt["unavailable_turns"], 1)
        self.assertEqual(len(summary["by_account"]), 2)
        self.assertEqual(len(summary["by_model"]), 1)
        self.assertEqual(len(summary["by_conversation"]), 1)

        qs = summary["quota_summary"]
        self.assertEqual(qs["total_accounts"], 3)
        self.assertEqual(qs["connected_accounts"], 2)
        self.assertEqual(qs["paid_accounts"], 1)
        self.assertEqual(qs["free_accounts"], 1)
        self.assertEqual(qs["avg_gemini_weekly_pct"], 60.0)
        self.assertEqual(qs["min_gemini_weekly_pct"], 40)
        self.assertEqual(qs["combined_gemini_weekly_pct_points"], 120)
        self.assertEqual(qs["total_gemini_weekly_capacity_points"], 200)
        self.assertEqual(qs["avg_gemini_5h_pct"], 60.0)
        self.assertEqual(qs["avg_claude_weekly_pct"], 50.0)
        self.assertEqual(len(summary["history"]), 2)


class WebServerIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles_dir = self.root / "profiles"
        self.data_dir = self.root / "data"
        self.config_dir = self.root / "config"
        self.chrome_dir = self.root / "chrome"
        self.static_dir = self.root / "static"
        self.profiles_dir.mkdir(parents=True)
        self.data_dir.mkdir(parents=True)
        self.config_dir.mkdir(parents=True)
        self.chrome_dir.mkdir(parents=True)
        (self.static_dir / "css").mkdir(parents=True)
        (self.static_dir / "index.html").write_text("<html><body>TCC UI</body></html>", encoding="utf-8")
        (self.static_dir / "css" / "app.css").write_text("body { color: #fff; }", encoding="utf-8")

        report = {
            "ok": True,
            "updated_at": 1700000000,
            "updated_at_iso": "2026-12-28 12:00:00",
            "total_profiles": 1,
            "unique_emails": 1,
            "accounts": [
                {
                    "ok": True,
                    "role": "altoy",
                    "email": "lead@example.com",
                    "status": "active",
                    "tier": "Paid: Pro / Ultra",
                    "usage": {
                        "gemini_weekly": {"pct": "75%", "reset": "2026-12-30T00:00Z"},
                        "gemini_5h": {"pct": "90%", "reset": "2026-12-28T23:00Z"},
                        "claude_weekly": {"pct": "65%", "reset": "2026-12-30T00:00Z"},
                        "has_5h_limit": True,
                        "has_claude_section": True,
                    },
                    "models": [{"id": "gemini-hydrogen-high", "label": "Gemini Hydrogen (High)"}],
                }
            ],
        }
        (self.profiles_dir / "accounts_report.json").write_text(json.dumps(report), encoding="utf-8")

        self.settings_path = self.config_dir / "settings.json"
        self.settings = settings_from_dict(
            {
                "profiles_dir": str(self.profiles_dir),
                "data_dir": str(self.data_dir),
                "config_dir": str(self.config_dir),
                "chrome_config_dir": str(self.chrome_dir),
                "worker_lock_path": str(self.root / "worker.lock"),
                "worker_meta_path": str(self.root / "worker.meta"),
                "models_lock_path": str(self.root / "models.lock"),
                "group_lock_path": str(self.root / "group.lock"),
            }
        )
        self.token = "test_session_token_value_1234567890"
        self.web_server = WebServer(
            settings=self.settings,
            settings_path=self.settings_path,
            session_token=self.token,
            static_dir=self.static_dir,
            enable_background_poll=False,
        )
        self.test_server = TestServer(self.web_server.app, host="127.0.0.1")
        self.client = TestClient(self.test_server)
        await self.client.start_server()
        self.web_server._loop = asyncio.get_running_loop()
        self.web_server.bound_port = self.test_server.port

    async def asyncTearDown(self) -> None:
        await self.client.close()
        self.web_server.chat_bus.close()
        self.web_server.token_tracker.close()
        self._tmp.cleanup()

    def _auth_headers(self) -> dict[str, str]:
        return {SESSION_HEADER: self.token}

    async def test_security_gates_auth_cookie_origin_and_host(self) -> None:
        # Unauthenticated API & root & WS -> 401
        r_api = await self.client.get("/api/bootstrap")
        self.assertEqual(r_api.status, 401)
        r_root = await self.client.get("/")
        self.assertEqual(r_root.status, 401)
        r_ws = await self.client.get("/ws")
        self.assertEqual(r_ws.status, 401)

        # Invalid token query -> 401
        r_bad = await self.client.get("/?token=wrong", allow_redirects=False)
        self.assertEqual(r_bad.status, 401)

        # Valid token query -> 302 to / with HttpOnly; SameSite=Strict cookie
        r_ok = await self.client.get(f"/?token={self.token}", allow_redirects=False)
        self.assertEqual(r_ok.status, 302)
        self.assertEqual(r_ok.headers["Location"], "/")
        set_cookie = r_ok.headers["Set-Cookie"]
        self.assertIn(f"{SESSION_COOKIE}={self.token}", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Strict", set_cookie)

        # Authenticated root serves HTML + CSP + no-store
        r_html = await self.client.get("/")
        self.assertEqual(r_html.status, 200)
        self.assertEqual(r_html.headers.get("Cache-Control"), "no-store")
        self.assertIn("default-src 'self'", r_html.headers.get("Content-Security-Policy", ""))
        self.assertEqual(r_html.headers.get("X-Content-Type-Options"), "nosniff")

        # Static file works & traversal rejected
        r_css = await self.client.get("/css/app.css")
        self.assertEqual(r_css.status, 200)
        r_trav = await self.client.get("/css/../../config/settings.json")
        self.assertIn(r_trav.status, (400, 403, 404))

        # Bad Host -> 403
        r_host = await self.client.get("/api/bootstrap", headers={"Host": "evil.example.com"})
        self.assertEqual(r_host.status, 403)

        # Bad Origin on POST & WS -> 403
        r_orig = await self.client.post(
            "/api/conversations",
            json={"title": "blocked"},
            headers={**self._auth_headers(), "Origin": "http://evil.example.com"},
        )
        self.assertEqual(r_orig.status, 403)
        r_null = await self.client.post(
            "/api/conversations",
            json={"title": "blocked"},
            headers={**self._auth_headers(), "Origin": "null"},
        )
        self.assertEqual(r_null.status, 403)
        r_ws_orig = await self.client.get(
            "/ws",
            headers={**self._auth_headers(), "Origin": "http://evil.example.com"},
        )
        self.assertEqual(r_ws_orig.status, 403)

    async def test_bootstrap_conversations_settings_models_team_and_security(self) -> None:
        hdrs = self._auth_headers()

        # Bootstrap
        rb = await self.client.get("/api/bootstrap", headers=hdrs)
        self.assertEqual(rb.status, 200)
        boot = await rb.json()
        self.assertTrue(boot["ok"])
        self.assertEqual(boot["kpis"]["active"], 1)
        self.assertEqual(boot["token_summary"]["quota_summary"]["avg_gemini_weekly_pct"], 75.0)
        self.assertEqual(boot["settings"]["chat_width"], 820)

        # Conversations CRUD
        rc = await self.client.post(
            "/api/conversations",
            json={"title": "Sprint 1", "project": "web", "model": "Gemini Hydrogen", "effort": "High"},
            headers=hdrs,
        )
        self.assertEqual(rc.status, 201)
        conv = (await rc.json())["conversation"]

        rl = await self.client.get("/api/conversations?q=sprint", headers=hdrs)
        self.assertEqual(len((await rl.json())["conversations"]), 1)

        rp = await self.client.patch(
            f"/api/conversations/{conv['id']}",
            json={"pinned": True, "title": "Sprint 1 Pinned"},
            headers=hdrs,
        )
        self.assertEqual(rp.status, 200)
        self.assertTrue((await rp.json())["conversation"]["pinned"])

        rd = await self.client.delete(f"/api/conversations/{conv['id']}", headers=hdrs)
        self.assertEqual(rd.status, 200)

        # Settings PUT persists extra UI prefs with 0o600
        rs = await self.client.put(
            "/api/settings",
            json={"theme": "light", "chat_width": 960, "font_size": 15, "execution_policy": "auto"},
            headers=hdrs,
        )
        self.assertEqual(rs.status, 200)
        saved = (await rs.json())["settings"]
        self.assertEqual(saved["theme"], "light")
        self.assertEqual(saved["chat_width"], 960)
        self.assertEqual(saved["font_size"], 15)
        self.assertEqual(saved["execution_policy"], "auto")
        mode = stat.S_IMODE(self.settings_path.stat().st_mode)
        self.assertEqual(mode, 0o600)

        # Models PUT atomic save
        rm = await self.client.put(
            "/api/models",
            json={"updates": [{"role": "frontend", "model": "Gemini Hydrogen", "effort": "High"}]},
            headers=hdrs,
        )
        self.assertEqual(rm.status, 200)
        self.assertEqual((await rm.json())["assignments"]["frontend"]["model"], "Gemini Hydrogen")

        rm_get = await self.client.get("/api/models", headers=hdrs)
        self.assertEqual(rm_get.status, 200)
        self.assertIn("frontend", (await rm_get.json())["assignments"])

        # Team messages post + mirror + idempotent sync
        rt = await self.client.post(
            "/api/team/messages",
            json={
                "sender": "admin",
                "recipient": "frontend",
                "channel": "squad_2",
                "msg_type": "task",
                "content": "Ship UI with ya29.leaked_token_555",
            },
            headers=hdrs,
        )
        self.assertEqual(rt.status, 201)
        posted = (await rt.json())["message"]
        self.assertNotIn("ya29.", posted["content"])

        rt_get1 = await self.client.get("/api/team/messages?channel=squad_2", headers=hdrs)
        msgs1 = (await rt_get1.json())["messages"]
        rt_get2 = await self.client.get("/api/team/messages?channel=squad_2", headers=hdrs)
        msgs2 = (await rt_get2.json())["messages"]
        self.assertEqual(len(msgs1), 1)
        self.assertEqual(len(msgs2), 1)

        # MCP & Rules redaction
        fake_mcp = {
            "ok": True,
            "path": "/tmp/mcp.json",
            "exists": True,
            "servers": {
                "demo": {
                    "command": "node",
                    "args": [],
                    "env_keys": ["API_KEY"],
                    "env": {"API_KEY": "[REDACTED]"},
                }
            },
            "has_team_orchestrator": False,
            "error": "",
        }
        (self.profiles_dir / "COMPANY_RULES.md").write_text("Rule 1: never leak ya29.rules_secret_88", encoding="utf-8")
        with mock.patch("tonytak_cc.web.server.inspect_mcp_config", return_value=fake_mcp):
            rmcp = await self.client.get("/api/mcp-and-rules", headers=hdrs)
            self.assertEqual(rmcp.status, 200)
            mcp_data = await rmcp.json()
            self.assertEqual(mcp_data["mcp_config"]["servers"]["demo"]["env"]["API_KEY"], "[REDACTED]")
            joined_rules = json.dumps(mcp_data["rules_files"])
            self.assertNotIn("ya29.rules_secret_88", joined_rules)

        # File open scheme validation
        for bad_url in ("javascript:alert(1)", "http://example.com/a", "file:///nonexistent/path/xyz"):
            rf = await self.client.post("/api/files/open", json={"url": bad_url}, headers=hdrs)
            self.assertIn(rf.status, (400, 404))

        # Verify-open rejects javascript:/file:
        for bad_url in ("javascript:alert(1)", "file:///etc/passwd"):
            rv = await self.client.post(
                "/api/accounts/verify-open",
                json={"url": bad_url, "chrome_profile_dir": "Default"},
                headers=hdrs,
            )
            self.assertEqual(rv.status, 400)

    async def test_websocket_ping_and_streaming_mock_agy_with_redaction(self) -> None:
        fake_agy = _make_fake_agy_stream_script(self.root / "fake_agy_stream")
        self.web_server.settings.agy_bin = str(fake_agy)
        hdrs = self._auth_headers()

        rc = await self.client.post("/api/conversations", json={"title": "New Chat"}, headers=hdrs)
        conv_id = (await rc.json())["conversation"]["id"]

        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            snap = await ws.receive_json(timeout=5)
            self.assertEqual(snap["type"], "snapshot")
            self.assertTrue(snap["data"]["wsConnected"])

            await ws.send_json({"type": "ping"})
            pong = await ws.receive_json(timeout=5)
            self.assertEqual(pong["type"], "pong")

            rm = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "Run test turn", "model": "Gemini Hydrogen", "effort": "High"},
                headers=hdrs,
            )
            self.assertEqual(rm.status, 200)
            turn_id = (await rm.json())["turn_id"]

            events: list[dict] = []
            while True:
                msg = await ws.receive(timeout=10)
                self.assertEqual(msg.type, WSMsgType.TEXT)
                ev = json.loads(msg.data)
                events.append(ev)
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn_id:
                    break

        ev_types = {e["type"] for e in events}
        self.assertIn("chat_message", ev_types)
        self.assertIn("chat_chunk", ev_types)
        self.assertIn("tool_event", ev_types)
        self.assertIn("subagent_update", ev_types)
        self.assertIn("token_update", ev_types)
        self.assertIn("turn_complete", ev_types)

        # Verify zero secret leakage in WS events
        all_ws_json = json.dumps(events)
        self.assertNotIn("ya29.supersecret", all_ws_json)
        self.assertNotIn("ya29.hidden_abc", all_ws_json)
        self.assertNotIn("ya29.stderr_secret", all_ws_json)
        self.assertNotIn("sk-abcdefghijklmnop", all_ws_json)
        self.assertNotIn("sk-zzzzzzzzzzzz", all_ws_json)

        # Verify persisted conversation turn & real measured tokens
        rg = await self.client.get(f"/api/conversations/{conv_id}", headers=hdrs)
        data = await rg.json()
        self.assertEqual(data["conversation"]["agy_conversation_id"], "agy_sess_42")
        assistant_msg = data["messages"][-1]
        self.assertEqual(assistant_msg["status"], "done")
        self.assertIn("Hello world!", assistant_msg["content"])
        self.assertIn("[REDACTED_OAUTH_TOKEN]", assistant_msg["content"])
        self.assertEqual(assistant_msg["token_usage"]["measurement_kind"], "measured")
        self.assertEqual(assistant_msg["token_usage"]["input_tokens"], 120)
        self.assertEqual(assistant_msg["token_usage"]["output_tokens"], 45)
        self.assertEqual(assistant_msg["token_usage"]["cached_tokens"], 30)
        self.assertEqual(assistant_msg["token_usage"]["total_tokens"], 165)
        self.assertEqual(len(assistant_msg["tool_events"]), 1)
        self.assertEqual(assistant_msg["tool_events"][0]["status"], "done")
        self.assertEqual(len(assistant_msg["subagents"]), 1)

    async def test_plain_text_fallback_and_cancel_turn(self) -> None:
        hdrs = self._auth_headers()
        plain_agy = _make_fake_agy_plain_script(self.root / "fake_agy_plain")
        self.web_server.settings.agy_bin = str(plain_agy)

        rc = await self.client.post("/api/conversations", json={"title": "Plain"}, headers=hdrs)
        conv_id = (await rc.json())["conversation"]["id"]

        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            await ws.receive_json(timeout=5)  # snapshot
            rm = await self.client.post(f"/api/conversations/{conv_id}/messages", json={"content": "hi"}, headers=hdrs)
            turn_id = (await rm.json())["turn_id"]
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn_id:
                    break

        rg = await self.client.get(f"/api/conversations/{conv_id}", headers=hdrs)
        assistant_msg = (await rg.json())["messages"][-1]
        self.assertIn("Plain line one", assistant_msg["content"])
        self.assertNotIn("ya29.plain_secret", assistant_msg["content"])
        self.assertEqual(assistant_msg["token_usage"]["measurement_kind"], "unavailable")
        self.assertIsNone(assistant_msg["token_usage"]["total_tokens"])

        # Cancel slow turn
        slow_agy = _make_fake_agy_slow_script(self.root / "fake_agy_slow")
        self.web_server.settings.agy_bin = str(slow_agy)
        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            await ws.receive_json(timeout=5)
            rm2 = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "wait forever"},
                headers=hdrs,
            )
            turn_id2 = (await rm2.json())["turn_id"]
            # Wait for first chunk so subprocess is running
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "chat_chunk":
                    break
            rcan = await self.client.post(f"/api/conversations/{conv_id}/cancel", headers=hdrs)
            self.assertTrue((await rcan.json())["cancelled"])
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn_id2:
                    self.assertEqual(ev["data"]["status"], "cancelled")
                    break

    async def test_missing_agy_binary_returns_clean_error_turn(self) -> None:
        hdrs = self._auth_headers()
        self.web_server.settings.agy_bin = ""
        rc = await self.client.post("/api/conversations", json={"title": "Missing"}, headers=hdrs)
        conv_id = (await rc.json())["conversation"]["id"]

        with mock.patch("tonytak_cc.web.server.detect_agy_bin", return_value=""):
            async with self.client.ws_connect("/ws", headers=hdrs) as ws:
                await ws.receive_json(timeout=5)
                rm = await self.client.post(
                    f"/api/conversations/{conv_id}/messages",
                    json={"content": "hello"},
                    headers=hdrs,
                )
                turn_id = (await rm.json())["turn_id"]
                while True:
                    ev = await ws.receive_json(timeout=10)
                    if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn_id:
                        self.assertEqual(ev["data"]["status"], "error")
                        self.assertTrue(ev["data"]["error"])
                        # Error should not be duplicated into both content and error banner
                        self.assertEqual(ev["data"]["message"]["content"], "")
                        break

    async def test_orchestrator_neon_omits_effort_and_parses_real_agy_stream_json(self) -> None:
        """Verify Orchestrator (Neon) never receives --effort and real agy stream-json parses cleanly."""
        args_log = self.root / "captured_args.json"
        script = self.root / "fake_real_agy"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            f"with open({str(args_log)!r}, 'w', encoding='utf-8') as fh:\n"
            "    json.dump(sys.argv[1:], fh)\n"
            "if '--effort' in sys.argv:\n"
            "    sys.stderr.write('error: --effort is not supported\\n')\n"
            "    err_ev = {'event': 'result', 'result': {'status': 'ERROR', 'error': '--effort unsupported'}}\n"
            "    print(json.dumps(err_ev), flush=True)\n"
            "    sys.exit(1)\n"
            "usage = {'input_tokens': 1200, 'output_tokens': 45, 'cache_read_tokens': 300, 'total_tokens': 1245}\n"
            "events = [\n"
            "    {'event': 'init', 'conversation_id': 'conv-real-99', 'init': {'model': 'Orchestrator (Neon)'}},\n"
            "    {'event': 'step_update', 'step_update': {'conversation_id': 'conv-real-99',\n"
            "        'step_index': 0, 'state': 'DONE', 'step_type': 'user_input'}},\n"
            "    {'event': 'step_update', 'step_update': {'conversation_id': 'conv-real-99',\n"
            "        'step_index': 1, 'state': 'ACTIVE', 'step_type': 'agent_response', 'text_delta': 'أهلاً بك!'}},\n"
            "    {'event': 'step_update', 'step_update': {'conversation_id': 'conv-real-99',\n"
            "        'step_index': 1, 'state': 'DONE', 'step_type': 'agent_response',\n"
            "        'text_delta': '\\n', 'duration_seconds': 1.2, 'usage': usage}},\n"
            "    {'event': 'result', 'result': {'conversation_id': 'conv-real-99', 'status': 'SUCCESS',\n"
            "        'response': 'أهلاً بك!\\n', 'duration_seconds': 2.0, 'num_turns': 1, 'usage': usage}},\n"
            "]\n"
            "for ev in events:\n"
            "    print(json.dumps(ev), flush=True)\n",
            encoding="utf-8",
        )
        os.chmod(script, 0o755)
        self.web_server.settings.agy_bin = str(script)
        hdrs = self._auth_headers()

        rc = await self.client.post("/api/conversations", json={"title": "Orch Test"}, headers=hdrs)
        conv_id = (await rc.json())["conversation"]["id"]

        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            await ws.receive_json(timeout=5)
            rm = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "اهلان", "model": "Orchestrator (Neon)", "effort": "low"},
                headers=hdrs,
            )
            self.assertEqual(rm.status, 200)
            turn_id = (await rm.json())["turn_id"]

            chunks: list[str] = []
            tok_ev: dict[str, Any] | None = None
            complete_ev: dict[str, Any] | None = None
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "chat_chunk":
                    chunks.append(ev["data"]["delta"])
                elif ev.get("type") == "token_update" and ev["data"].get("turn_id") == turn_id:
                    tok_ev = ev["data"]
                elif ev.get("type") == "turn_complete" and ev["data"].get("turn_id") == turn_id:
                    complete_ev = ev["data"]
                    break

        argv = json.loads(args_log.read_text(encoding="utf-8"))
        self.assertNotIn("--effort", argv)
        self.assertIn("--model", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "Orchestrator (Neon)")
        self.assertEqual("".join(chunks).strip(), "أهلاً بك!")
        self.assertIsNotNone(complete_ev)
        assert complete_ev is not None
        self.assertEqual(complete_ev["status"], "done")
        self.assertEqual(complete_ev["message"]["effort"], "")
        self.assertEqual(complete_ev["message"]["content"].strip(), "أهلاً بك!")
        self.assertIsNotNone(tok_ev)
        assert tok_ev is not None
        self.assertEqual(tok_ev["usage"]["measurement_kind"], "measured")
        self.assertEqual(tok_ev["usage"]["total_tokens"], 1245)
        self.assertEqual(tok_ev["usage"]["cached_tokens"], 300)

    async def test_health_cache_and_server_warmup_endpoints(self) -> None:
        hdrs = self._auth_headers()
        persist_agy = _make_fake_persistent_agy_script(self.root / "fake_agy_persist")
        self.web_server.settings.agy_bin = str(persist_agy)

        # Initial bootstrap includes engine snapshot
        rb = await self.client.get("/api/bootstrap", headers=hdrs)
        self.assertEqual(rb.status, 200)
        boot = await rb.json()
        self.assertIn("engine", boot)
        self.assertTrue(boot["engine"]["persistent_enabled"])

        # Repeated /api/accounts hits mtime-validated cache
        ra1 = await self.client.get("/api/accounts", headers=hdrs)
        self.assertEqual(ra1.status, 200)
        rh1 = await self.client.get("/api/health", headers=hdrs)
        self.assertEqual(rh1.status, 200)
        h1 = await rh1.json()
        self.assertTrue(h1["ok"])
        self.assertGreaterEqual(h1["cache"]["hits"], 1)
        self.assertGreaterEqual(h1["cache"]["misses"], 1)

        prev_misses = h1["cache"]["misses"]
        self.web_server.invalidate_caches()
        ra2 = await self.client.get("/api/accounts", headers=hdrs)
        self.assertEqual(ra2.status, 200)
        rh2 = await self.client.get("/api/health", headers=hdrs)
        h2 = await rh2.json()
        self.assertEqual(h2["cache"]["misses"], prev_misses + 1)

        # POST /api/server/warmup triggers async warmup to ready standby
        rw = await self.client.post(
            "/api/server/warmup",
            json={"role": "altoy", "model": "Gemini Hydrogen", "effort": "High"},
            headers=hdrs,
        )
        self.assertEqual(rw.status, 200)
        wdata = await rw.json()
        self.assertTrue(wdata["ok"])
        self.assertIn("engine", wdata)

        ready = False
        for _ in range(40):
            rh = await self.client.get("/api/health", headers=hdrs)
            hd = await rh.json()
            if hd["engine"]["warm_standby"] and hd["engine"]["state"] == "ready":
                ready = True
                break
            await asyncio.sleep(0.05)
        self.assertTrue(ready)

        # WS initial snapshot also carries engine state
        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            snap = await ws.receive_json(timeout=5)
            self.assertEqual(snap["type"], "snapshot")
            self.assertIn("engine", snap["data"])
            self.assertEqual(snap["data"]["engine"]["state"], "ready")

    async def test_malformed_json_returns_400_not_500(self) -> None:
        hdrs = {**self._auth_headers(), "Content-Type": "application/json"}

        r1 = await self.client.post("/api/conversations", data="{not-valid-json", headers=hdrs)
        self.assertEqual(r1.status, 400)
        d1 = await r1.json()
        self.assertFalse(d1["ok"])

        r2 = await self.client.put("/api/settings", data="[1, 2, 3]", headers=hdrs)
        self.assertEqual(r2.status, 400)
        d2 = await r2.json()
        self.assertFalse(d2["ok"])

        r3 = await self.client.patch("/api/conversations/conv_x", data="garbage", headers=hdrs)
        self.assertEqual(r3.status, 400)

        # Empty body on POST is safely parsed as {}
        r4 = await self.client.post("/api/server/warmup", data="", headers=hdrs)
        self.assertEqual(r4.status, 200)

    async def test_add_and_delete_custom_account_role_and_reject_host(self) -> None:
        hdrs = self._auth_headers()

        # Invalid & host role names are rejected cleanly with 400
        for bad_role in ("altoy", "host", "../escape", "bad/role", "has space", "role\nnewline"):
            rbad = await self.client.post(
                "/api/accounts/add",
                json={"role": bad_role},
                headers=hdrs,
            )
            self.assertEqual(rbad.status, 400, f"Expected 400 for role={bad_role!r}")

        # Add custom role 'researcher'
        radd = await self.client.post(
            "/api/accounts/add",
            json={
                "role": "researcher",
                "squad": "Squad 1: Architecture & Docs",
                "chrome_profile_dir": "Profile 9",
                "start_login": False,
            },
            headers=hdrs,
        )
        self.assertEqual(radd.status, 200)
        added = await radd.json()
        self.assertTrue(added["ok"])
        self.assertEqual(added["role"], "researcher")
        self.assertFalse(added["login_started"])
        self.assertTrue((self.profiles_dir / "researcher").is_dir())
        self.assertEqual(self.web_server.settings.role_chrome_map.get("researcher"), "Profile 9")
        self.assertIn("researcher", {a["role"] for a in added["accounts"]})

        # Assign a model in models.conf for researcher so DELETE verifies removal from models.conf too
        rm = await self.client.put(
            "/api/models",
            json={"updates": [{"role": "researcher", "model": "Gemini Hydrogen", "effort": "High"}]},
            headers=hdrs,
        )
        self.assertEqual(rm.status, 200)
        self.assertIn("researcher", (await rm.json())["assignments"])

        # Refuse deleting host accounts with 400
        for host_role in ("altoy", "host"):
            rhost = await self.client.delete(f"/api/accounts/{host_role}", headers=hdrs)
            self.assertEqual(rhost.status, 400)

        # Delete custom role 'researcher'
        rdel = await self.client.delete("/api/accounts/researcher?delete_files=1", headers=hdrs)
        self.assertEqual(rdel.status, 200)
        deleted = await rdel.json()
        self.assertTrue(deleted["ok"])
        self.assertEqual(deleted["role"], "researcher")
        self.assertEqual(deleted["result"]["action"], "deleted")
        self.assertFalse((self.profiles_dir / "researcher").exists())
        self.assertNotIn("researcher", self.web_server.settings.role_chrome_map)
        self.assertNotIn("researcher", {a["role"] for a in deleted["accounts"]})

        rm_after = await self.client.get("/api/models", headers=hdrs)
        self.assertNotIn("researcher", (await rm_after.json())["assignments"])

    async def test_show_landing_preference_default_and_roundtrip(self) -> None:
        hdrs = self._auth_headers()

        rget = await self.client.get("/api/settings", headers=hdrs)
        self.assertEqual(rget.status, 200)
        self.assertTrue((await rget.json())["settings"]["show_landing"])

        rput = await self.client.put(
            "/api/settings",
            json={"show_landing": False},
            headers=hdrs,
        )
        self.assertEqual(rput.status, 200)
        self.assertFalse((await rput.json())["settings"]["show_landing"])

        disk_cfg = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertIs(disk_cfg["show_landing"], False)

        # Fresh WebServer instance reloads show_landing=False cleanly from disk
        reloaded = WebServer(
            settings_path=self.settings_path,
            static_dir=self.static_dir,
            enable_background_poll=False,
        )
        try:
            self.assertIs(reloaded.ui_prefs["show_landing"], False)
        finally:
            reloaded.session_pool.shutdown()
            reloaded.chat_bus.close()
            reloaded.token_tracker.close()

    async def test_persistent_multi_turn_and_single_shot_fallback_end_to_end(self) -> None:
        hdrs = self._auth_headers()
        persist_agy = _make_fake_persistent_agy_script(self.root / "fake_agy_persist_e2e")
        self.web_server.settings.agy_bin = str(persist_agy)

        rc = await self.client.post("/api/conversations", json={"title": "Persist E2E"}, headers=hdrs)
        conv_id = (await rc.json())["conversation"]["id"]

        async with self.client.ws_connect("/ws", headers=hdrs) as ws:
            await ws.receive_json(timeout=5)  # snapshot

            # Turn 1
            r1 = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "first", "model": "Gemini Hydrogen", "effort": "High"},
                headers=hdrs,
            )
            turn1_id = (await r1.json())["turn_id"]
            health_seen = False
            msg1_content = ""
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "server_health":
                    health_seen = True
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn1_id:
                    msg1_content = ev["data"]["message"]["content"]
                    break
            self.assertTrue(health_seen)
            self.assertIn("TURN=1 ECHO=first", msg1_content)

            # Turn 2 reuses the exact same subprocess PID!
            r2 = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "second", "model": "Gemini Hydrogen", "effort": "High"},
                headers=hdrs,
            )
            turn2_id = (await r2.json())["turn_id"]
            msg2_content = ""
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn2_id:
                    msg2_content = ev["data"]["message"]["content"]
                    break
            self.assertIn("TURN=2 ECHO=second", msg2_content)
            pid1 = msg1_content.split()[0]
            pid2 = msg2_content.split()[0]
            self.assertEqual(pid1, pid2)

            # Fallback to single-shot when CLI rejects --input-format
            legacy_agy = _make_fake_reject_input_format_script(self.root / "fake_agy_legacy")
            self.web_server.settings.agy_bin = str(legacy_agy)
            rc2 = await self.client.post("/api/conversations", json={"title": "Legacy"}, headers=hdrs)
            conv2_id = (await rc2.json())["conversation"]["id"]
            r3 = await self.client.post(
                f"/api/conversations/{conv2_id}/messages",
                json={"content": "hello fallback", "model": "Gemini Hydrogen", "effort": "High"},
                headers=hdrs,
            )
            turn3_id = (await r3.json())["turn_id"]
            while True:
                ev = await ws.receive_json(timeout=10)
                if ev.get("type") == "turn_complete" and ev["data"]["turn_id"] == turn3_id:
                    self.assertEqual(ev["data"]["status"], "done")
                    self.assertEqual(ev["data"]["message"]["content"], "SINGLE_SHOT:True:hello fallback")
                    break


class PersistentSessionPoolTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles_dir = self.root / "profiles"
        self.profiles_dir.mkdir(parents=True)
        self.persist_script = _make_fake_persistent_agy_script(self.root / "fake_persist_agy")
        self.reject_script = _make_fake_reject_input_format_script(self.root / "fake_reject_agy")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_multi_turn_reuses_same_pid_and_redacts_stderr(self) -> None:
        pool = PersistentAgySessionPool(max_sessions=2, idle_ttl=60.0)
        try:
            lines1: list[str] = []
            stderr1: list[str] = []
            res1 = pool.run_turn(
                conv_id="c1",
                prompt="alpha",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
                on_line=lines1.append,
                on_stderr=stderr1.append,
            )
            self.assertTrue(res1["ok"])
            self.assertFalse(res1["reused"])
            self.assertFalse(res1["fallback_single_shot"])
            self.assertIsNotNone(res1["pid"])
            self.assertNotIn("ya29.persist_stderr_secret_111", "\n".join(stderr1))

            lines2: list[str] = []
            res2 = pool.run_turn(
                conv_id="c1",
                prompt="beta",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
                agy_conv_id=res1["agy_conversation_id"],
                on_line=lines2.append,
            )
            self.assertTrue(res2["ok"])
            self.assertTrue(res2["reused"])
            self.assertEqual(res1["pid"], res2["pid"])
            self.assertIn("TURN=2 ECHO=beta", "\n".join(lines2))

            snap = pool.status_snapshot()
            self.assertEqual(snap["state"], "ready")
            self.assertEqual(snap["active_sessions"], 1)
            self.assertIsNotNone(snap["avg_turn_seconds"])
            self.assertIsNotNone(snap["last_turn_seconds"])
            self.assertTrue(snap["persistent_enabled"])
            pid = int(res1["pid"])
        finally:
            pool.shutdown()

        self.assertFalse(_pid_alive(pid))
        self.assertEqual(pool.status_snapshot()["active_sessions"], 0)

    def test_standby_prewarm_claim_zero_cold_boot(self) -> None:
        pool = PersistentAgySessionPool(max_sessions=2, idle_ttl=60.0)
        try:
            statuses: list[dict[str, Any]] = []
            snap = pool.warmup(
                str(self.persist_script),
                "altoy",
                "Gemini Hydrogen (High)",
                self.profiles_dir,
                on_status=statuses.append,
            )
            self.assertEqual(snap["state"], "ready")
            self.assertTrue(snap["warm_standby"])
            self.assertEqual(snap["warm_role"], "altoy")
            self.assertEqual(snap["warm_model"], "Gemini Hydrogen (High)")
            standby_pid = pool.get_standby_pid()
            self.assertIsNotNone(standby_pid)

            res = pool.run_turn(
                conv_id="conv_warm",
                prompt="instant turn",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
                auto_rewarm=False,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["claimed_standby"])
            self.assertEqual(res["pid"], standby_pid)
        finally:
            pool.shutdown()

        assert standby_pid is not None
        self.assertFalse(_pid_alive(standby_pid))

    def test_cancel_and_timeout_terminate_process_group(self) -> None:
        pool = PersistentAgySessionPool(max_sessions=2, idle_ttl=60.0)
        try:
            # 1. Cancel active turn
            cancel_ev = threading.Event()
            saw_chunk = threading.Event()
            holder: dict[str, Any] = {}

            def _on_line(line: str) -> None:
                if "sleeping..." in line:
                    saw_chunk.set()

            def _runner() -> None:
                holder["res"] = pool.run_turn(
                    conv_id="conv_cancel",
                    prompt="SLEEP forever",
                    agy_bin=str(self.persist_script),
                    role="altoy",
                    cli_model="Gemini Hydrogen (High)",
                    profiles_dir=self.profiles_dir,
                    on_line=_on_line,
                    cancel_event=cancel_ev,
                )

            t = threading.Thread(target=_runner)
            t.start()
            self.assertTrue(saw_chunk.wait(timeout=5.0))
            cancel_ev.set()
            t.join(timeout=5.0)
            self.assertFalse(t.is_alive())
            res = holder["res"]
            self.assertTrue(res["cancelled"])
            self.assertIsNotNone(res["pid"])
            self.assertFalse(_pid_alive(int(res["pid"])))
            self.assertEqual(pool.status_snapshot()["active_sessions"], 0)

            # 2. Watchdog turn_timeout kills hung process group
            res_to = pool.run_turn(
                conv_id="conv_timeout",
                prompt="SLEEP timeout",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
                turn_timeout=0.35,
            )
            self.assertTrue(res_to["timed_out"])
            self.assertIsNotNone(res_to["pid"])
            self.assertFalse(_pid_alive(int(res_to["pid"])))
            self.assertEqual(pool.status_snapshot()["active_sessions"], 0)
        finally:
            pool.shutdown()

    def test_fallback_when_script_rejects_input_format(self) -> None:
        pool = PersistentAgySessionPool(max_sessions=2, idle_ttl=60.0)
        try:
            snap = pool.warmup(
                str(self.reject_script),
                "altoy",
                "Gemini Hydrogen (High)",
                self.profiles_dir,
            )
            self.assertEqual(snap["state"], "fallback")
            self.assertFalse(snap["warm_standby"])

            res = pool.run_turn(
                conv_id="conv_fb",
                prompt="hello",
                agy_bin=str(self.reject_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
            )
            self.assertTrue(res["fallback_single_shot"])
            self.assertFalse(res["ok"])
        finally:
            pool.shutdown()

    def test_max_sessions_bounds_and_reap_idle(self) -> None:
        pool = PersistentAgySessionPool(max_sessions=2, idle_ttl=1.0)
        try:
            r1 = pool.run_turn(
                conv_id="c1",
                prompt="one",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
            )
            r2 = pool.run_turn(
                conv_id="c2",
                prompt="two",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
            )
            r3 = pool.run_turn(
                conv_id="c3",
                prompt="three",
                agy_bin=str(self.persist_script),
                role="altoy",
                cli_model="Gemini Hydrogen (High)",
                profiles_dir=self.profiles_dir,
            )
            self.assertTrue(r1["ok"] and r2["ok"] and r3["ok"])
            self.assertEqual(pool.status_snapshot()["active_sessions"], 2)
            # Oldest session (c1) was evicted and terminated
            self.assertFalse(_pid_alive(int(r1["pid"])))
            self.assertTrue(_pid_alive(int(r2["pid"])))
            self.assertTrue(_pid_alive(int(r3["pid"])))

            # Force idle expiration and verify reap_idle cleans both up
            for sess in pool._sessions.values():
                sess.last_used_at -= 5.0
            reaped = pool.reap_idle()
            self.assertEqual(reaped, 2)
            self.assertEqual(pool.status_snapshot()["active_sessions"], 0)
            self.assertFalse(_pid_alive(int(r2["pid"])))
            self.assertFalse(_pid_alive(int(r3["pid"])))
        finally:
            pool.shutdown()

    def test_prepare_fast_chat_home_and_join_in_progress_warmup(self) -> None:
        fake_host = self.root / "fake_host"
        tok_dir = fake_host / ".gemini" / "antigravity-cli"
        tok_dir.mkdir(parents=True)
        tok_file = tok_dir / "antigravity-oauth-token-unified"
        tok_file.write_text('{"email":"fast@example.com"}\n', encoding="utf-8")

        fast_base = self.root / "fast_homes"
        fast_home, env = prepare_fast_chat_home("altoy", self.profiles_dir, fast_base, host_home=fake_host)
        self.assertEqual(env["HOME"], str(fast_home))
        mcp_cfg = json.loads((fast_home / ".gemini" / "antigravity" / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertEqual(mcp_cfg, {"mcpServers": {}})
        linked_tok = fast_home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token-unified"
        self.assertTrue(linked_tok.is_symlink())
        self.assertEqual(linked_tok.resolve(), tok_file.resolve())

        # Slow-init mock script proving run_turn joins an in-progress warmup instead of spawning twice
        spawn_log = self.root / "warmup_spawns.log"
        slow_init = self.root / "fake_slow_init_agy"
        slow_init.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            f"with open({str(spawn_log)!r}, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(f'{os.getpid()}\\n')\n"
            "time.sleep(0.45)\n"
            "print(json.dumps({'event': 'init', 'conversation_id': 'agy_join_1', 'init': {}}), flush=True)\n"
            "for raw in sys.stdin:\n"
            "    if not raw.strip(): continue\n"
            "    msg = json.loads(raw)\n"
            "    txt = (msg.get('message') or {}).get('content', '')\n"
            "    print(json.dumps({'event': 'step_update', 'step_update': {'step_index': 1, 'state': 'ACTIVE',\n"
            "        'step_type': 'agent_response', 'text_delta': f'FAST:{txt}'}}), flush=True)\n"
            "    print(json.dumps({'event': 'result', 'result': {'conversation_id': 'agy_join_1',\n"
            "        'status': 'SUCCESS', 'response': f'FAST:{txt}'}}), flush=True)\n",
            encoding="utf-8",
        )
        os.chmod(slow_init, 0o755)

        pool = PersistentAgySessionPool(
            max_sessions=2,
            init_timeout=10.0,
            turn_timeout=10.0,
            fast_home_base=fast_base,
        )
        try:
            pool.warmup_async(
                str(slow_init),
                "altoy",
                "Gemini Hydrogen (Low)",
                self.profiles_dir,
                fast_mode=True,
            )
            time.sleep(0.08)
            phases: list[str] = []
            res = pool.run_turn(
                conv_id="join_conv",
                prompt="hello",
                agy_bin=str(slow_init),
                role="altoy",
                cli_model="Gemini Hydrogen (Low)",
                profiles_dir=self.profiles_dir,
                fast_mode=True,
                on_phase=lambda p, _lbl: phases.append(p),
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["claimed_standby"])
            self.assertIn("warming", phases)
            pids = [ln.strip() for ln in spawn_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(pids), 1, f"Expected single joined warmup spawn, got {pids}")
        finally:
            pool.shutdown()

    def test_fast_chat_home_links_unified_session_and_team_orchestrator_only(self) -> None:
        fake_host = self.root / "fake_host_team"
        (fake_host / ".gemini" / "antigravity-cli").mkdir(parents=True)
        (fake_host / ".gemini" / "config").mkdir(parents=True)
        (fake_host / ".gemini" / "antigravity-cli" / "antigravity-oauth-token-unified").write_text(
            '{"email":"team@example.com"}\n', encoding="utf-8"
        )
        unified = fake_host / ".gemini" / "antigravity-unified-session"
        unified.write_text("session-marker\n", encoding="utf-8")
        (fake_host / ".gemini" / "config" / "mcp_config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "team-orchestrator": {"command": sys.executable, "args": ["/tmp/fake_team.py"]},
                        "playwright": {"command": "npx", "args": ["playwright-mcp"]},
                        "chrome-devtools": {"command": "npx", "args": ["chrome-devtools-mcp"]},
                    }
                }
            ),
            encoding="utf-8",
        )

        fast_home, _env = prepare_fast_chat_home(
            "altoy",
            self.profiles_dir,
            self.root / "fast_homes_team",
            host_home=fake_host,
        )
        self.assertTrue((fast_home / ".gemini" / "antigravity-unified-session").is_symlink())
        cfg = json.loads((fast_home / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertEqual(list(cfg["mcpServers"].keys()), ["team-orchestrator"])
        settings_cfg = json.loads(
            (fast_home / ".gemini" / "antigravity-cli" / "settings.json").read_text(encoding="utf-8")
        )
        self.assertIn("mcp(team-orchestrator/*)", settings_cfg["permissions"]["allow"])
        self.assertTrue((fast_home / ".gemini" / "GEMINI.md").is_file())

    def test_multi_account_transcript_aggregation_dedup_and_windows(self) -> None:
        now = 1_800_000_000.0
        fake_host = self.root / "scan_host"
        profiles = self.root / "scan_profiles"

        def _write_transcript(path: Path, lines: list[dict[str, Any]]) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(json.dumps(obj) for obj in lines) + "\n", encoding="utf-8")

        def _iso(ts: float) -> str:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))

        # altoy: 1 recent turn (1h ago) + duplicate step_index (must NOT double-count) + 1 old turn (15d ago)
        altoy_tf = (
            fake_host
            / ".gemini"
            / "antigravity"
            / "brain"
            / "conv_overlap"
            / ".system_generated"
            / "logs"
            / "transcript.jsonl"
        )
        _write_transcript(
            altoy_tf,
            [
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-xhigh",
                    "created_at": _iso(now - 3600),
                    "input_tokens": 1000,
                    "cache_read_tokens": 4000,
                    "output_tokens": 200,
                },
                {
                    # Duplicate step_index=1 with identical/updated numbers replaces prior step_index=1
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-xhigh",
                    "created_at": _iso(now - 3600),
                    "input_tokens": 1000,
                    "cache_read_tokens": 4000,
                    "output_tokens": 200,
                },
                {
                    "step_index": 2,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-helium-high",
                    "created_at": _iso(now - 15 * 86400),
                    "input_tokens": 500,
                    "cache_read_tokens": 0,
                    "output_tokens": 100,
                },
            ],
        )
        # architect: 1 turn 20h ago (inside 24h & 7d, outside 5h)
        arch_tf = (
            profiles
            / "architect"
            / ".gemini"
            / "antigravity-cli"
            / "brain"
            / "arch_c1"
            / ".system_generated"
            / "logs"
            / "transcript.jsonl"
        )
        _write_transcript(
            arch_tf,
            [
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "claude-opus-5-5-medium",
                    "created_at": _iso(now - 20 * 3600),
                    "input_tokens": 2000,
                    "cache_read_tokens": 3000,
                    "output_tokens": 500,
                }
            ],
        )

        tracker = TokenTracker(self.root / "multi_scan.db")
        try:
            # Conversation overlapping with `conv_overlap` must be deduplicated cleanly
            c_ov = tracker.create_conversation(title="Overlap", agy_conversation_id="conv_overlap")
            tracker.record_token_usage(
                c_ov["id"],
                "t_ov",
                account_role="altoy",
                model="Gemini Hydrogen",
                input_tokens=5000,
                output_tokens=200,
                cached_tokens=4000,
                total_tokens=5200,
            )
            # Separate studio-only conversation (3d ago) MUST be included
            c_only = tracker.create_conversation(title="StudioOnly", agy_conversation_id="conv_studio_only")
            tracker.record_token_usage(
                c_only["id"],
                "t_only",
                account_role="frontend",
                model="Gemini Carbon",
                input_tokens=800,
                output_tokens=200,
                cached_tokens=300,
                total_tokens=1000,
            )
            # Backdate studio-only row to 3 days ago
            tracker._conn_req().execute(
                "UPDATE token_usage SET recorded_at = ? WHERE turn_id = ?",
                (now - 3 * 86400, "t_only"),
            )
            tracker._conn_req().commit()

            accounts = [
                AccountRecord(
                    role="altoy",
                    email="boss@example.com",
                    state="active",
                    tier="Paid: Pro / Ultra",
                    gemini_weekly=QuotaSlot.from_raw({"pct": "97%", "remaining_exact": 96.7, "reset": ""}),
                    gemini_5h=QuotaSlot.from_raw({"pct": "3%", "remaining_exact": 3.3, "reset": ""}),
                ),
                AccountRecord(role="architect", email="arch@example.com", state="active", tier="Free"),
                AccountRecord(role="frontend", email="fe@example.com", state="active", tier="Free"),
            ]
            summary = tracker.compute_token_summary(
                accounts,
                profiles_dir=profiles,
                host_home=fake_host,
                report_updated_at=int(now - 3600),
                now_ts=now,
            )

            # All-time = altoy(5200 + 600) + architect(5500) + frontend(1000) = 12300 (NO double count of 5200!)
            self.assertEqual(summary["grand_total"]["total_tokens"], 12300)
            self.assertEqual(summary["grand_total"]["non_cached_tokens"], 5000)
            self.assertEqual(summary["windows"]["5h"]["grand_total"]["total_tokens"], 5200)
            self.assertEqual(summary["windows"]["24h"]["grand_total"]["total_tokens"], 10700)
            self.assertEqual(summary["windows"]["7d"]["grand_total"]["total_tokens"], 11700)

            models_map = {m["model"]: m["total_tokens"] for m in summary["by_model"]}
            self.assertEqual(models_map["Gemini Hydrogen"], 5200)
            self.assertEqual(models_map["Claude Opus 5.5"], 5500)
            self.assertEqual(models_map["Gemini Carbon"], 1000)
            self.assertEqual(models_map["Gemini Helium"], 600)

            qs = summary["quota_summary"]
            self.assertTrue(qs["is_stale"])
            self.assertEqual(qs["report_age_seconds"], 3600)
            self.assertEqual(qs["avg_gemini_5h_used_pct"], 97.0)
        finally:
            tracker.close()


class LauncherTests(unittest.TestCase):
    def test_find_browser_isolated_profile_and_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_chrome = root / "google-chrome-stable"
            fake_chrome.write_text("#!/bin/sh\n", encoding="utf-8")
            os.chmod(fake_chrome, 0o755)

            self.assertEqual(launcher.find_app_browser(str(fake_chrome)), str(fake_chrome))
            profile_dir = launcher.ensure_isolated_browser_profile(root / "data")
            self.assertTrue(profile_dir.is_dir())
            self.assertEqual(stat.S_IMODE(profile_dir.stat().st_mode), 0o700)

            cmd = launcher.build_app_browser_command(
                str(fake_chrome),
                "http://127.0.0.1:12345/?token=abc",
                profile_dir,
            )
            self.assertEqual(cmd[0], str(fake_chrome))
            self.assertIn("--app=http://127.0.0.1:12345/?token=abc", cmd)
            self.assertIn(f"--user-data-dir={profile_dir}", cmd)
            self.assertIn("--class=tonytak-control-center", cmd)
            self.assertIn("--no-first-run", cmd)
            self.assertIn("--no-default-browser-check", cmd)


if __name__ == "__main__":
    unittest.main()
