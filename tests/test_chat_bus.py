"""Unit tests for ChatBus, models_store, orchestrator, and mcp_bridge."""

from __future__ import annotations

import fcntl
import json
import os
import stat
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.interfaces import MESSAGE_TYPES, ModelAssignment
from tonytak_cc.core.mcp_bridge import (
    McpBridge,
    build_team_mcp_entry,
    get_bridge_status,
    inspect_mcp_config,
)
from tonytak_cc.core.models_store import (
    load_models_conf,
    load_models_dict,
    remove_role_from_models_conf,
    save_models_conf,
    validate_model_entry,
)
from tonytak_cc.core.orchestrator import (
    ProcessRunner,
    build_agy_chat_command,
    build_agy_login_command,
    build_role_env,
    read_worker_status,
    run_agy_login,
    run_ai_prompt,
    run_worker_task,
)


def _write_exec_script(path: Path, body: str) -> Path:
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
    os.chmod(path, stat.S_IRWXU)
    return path


class TestChatBus(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "data" / "team_bus.db"
        self.log_path = self.root / "profiles" / "group_chat.log"
        self.lock_path = self.root / "locks" / "group.lock"
        self.bus = ChatBus(
            db_path=self.db_path,
            legacy_log_path=self.log_path,
            legacy_lock_path=self.lock_path,
        )

    def tearDown(self) -> None:
        self.bus.close()
        self._tmp.cleanup()

    def test_wal_mode_enabled(self) -> None:
        assert self.bus._conn is not None
        mode = self.bus._conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(str(mode).lower(), "wal")

    def test_post_all_message_types_and_validation(self) -> None:
        for idx, mtype in enumerate(MESSAGE_TYPES):
            msg = self.bus.post(
                sender="admin",
                recipient="all",
                content=f"message #{idx} of type {mtype}",
                msg_type=mtype,
            )
            self.assertGreater(msg.id, 0)
            self.assertEqual(msg.msg_type, mtype)
            self.assertEqual(msg.channel, "all")
            self.assertTrue(msg.is_outgoing)

        all_msgs = self.bus.query(channel="all")
        self.assertEqual(len(all_msgs), len(MESSAGE_TYPES))

        with self.assertRaises(ValueError):
            self.bus.post("admin", "all", "bad type", msg_type="unknown")
        with self.assertRaises(ValueError):
            self.bus.post("admin", "all", "   ")

    def test_threading_parent_id_and_get_thread(self) -> None:
        parent = self.bus.post("architect", "frontend", "API contract ready", msg_type="handoff")
        r1 = self.bus.post("frontend", "architect", "Received contract", parent_id=parent.id)
        r2 = self.bus.post("worker_2", "frontend", "Building view now", parent_id=parent.id)
        self.bus.post("media_qa", "all", "Unrelated message")

        thread = self.bus.get_thread(parent.id)
        self.assertEqual([m.id for m in thread], [parent.id, r1.id, r2.id])

        replies = self.bus.query(parent_id=parent.id)
        self.assertEqual([m.id for m in replies], [r1.id, r2.id])

    def test_channel_routing_squad_role_search_and_after_id(self) -> None:
        m1 = self.bus.post("admin", "architect", "Design schema 100%_ready", msg_type="task")
        m2 = self.bus.post("frontend", "worker_2", "Wire UI state", msg_type="chat")
        m3 = self.bus.post("admin", "squad_3", "Run QA audio check", msg_type="task")
        m4 = self.bus.post("worker_9", "media_qa", "Audio looks clean", msg_type="status")

        squad1 = self.bus.query(channel="squad_1")
        self.assertEqual([m.id for m in squad1], [m1.id])

        squad2 = self.bus.query(channel="squad_2")
        self.assertEqual([m.id for m in squad2], [m2.id])

        squad3 = self.bus.query(channel="squad_3")
        self.assertEqual([m.id for m in squad3], [m3.id, m4.id])

        at_arch = self.bus.query(channel="@architect")
        self.assertEqual([m.id for m in at_arch], [m1.id])

        arch_plain = self.bus.query(channel="architect")
        self.assertEqual([m.id for m in arch_plain], [m1.id])

        only_tasks = self.bus.query(channel="all", msg_type="task")
        self.assertEqual([m.id for m in only_tasks], [m1.id, m3.id])

        search_res = self.bus.query(channel="all", search="100%_READY")
        self.assertEqual([m.id for m in search_res], [m1.id])

        wildcard_miss = self.bus.query(channel="all", search="100X_ready")
        self.assertEqual(wildcard_miss, [])

        inc = self.bus.query(channel="all", after_id=m2.id)
        self.assertEqual([m.id for m in inc], [m3.id, m4.id])

    def test_ai_commander_isolation(self) -> None:
        ai_msg = self.bus.post(
            sender="altoy",
            recipient="altoy",
            content="Private prompt token ya29.supersecret12345",
            source="ai_commander",
        )
        self.assertEqual(ai_msg.channel, "ai_commander")
        self.assertNotIn("ya29.supersecret12345", ai_msg.content)
        self.assertIn("[REDACTED_OAUTH_TOKEN]", ai_msg.content)

        # Must not appear in team channels or legacy log
        self.assertEqual(self.bus.query(channel="all"), [])
        self.assertEqual(self.bus.query(channel="squad_1"), [])
        self.assertFalse(self.log_path.exists())

        ai_hist = self.bus.query(channel="ai_commander")
        self.assertEqual([m.id for m in ai_hist], [ai_msg.id])

    def test_legacy_mirroring_and_idempotent_sync(self) -> None:
        self.bus.post("admin", "architect", "Line one\nLine two", msg_type="chat")
        self.assertTrue(self.log_path.is_file())
        log_lines = self.log_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log_lines), 1)
        self.assertIn("[admin -> architect]: Line one Line two", log_lines[0])

        # Syncing must NOT re-import our own mirrored line
        self.assertEqual(self.bus.sync_legacy_log(), 0)
        self.assertEqual(len(self.bus.query(channel="all")), 1)

        # Append external legacy CLI entries (including duplicate same-second line + secret + types)
        extra_lines = [
            "[2026-12-28 10:00:01] [worker_1 -> architect]: [bug] found crash ya29.leakABC",
            "[2026-12-28 10:00:02] [architect -> frontend]: handoff schema done",
            "[2026-12-28 10:00:03] [frontend -> all]: ▶️ استلمت المهمة",
            "[2026-12-28 10:00:04] [frontend -> all]: ✅ انتهيت",
            "[2026-12-28 10:00:05] [worker_2 -> all]: ping",
            "[2026-12-28 10:00:05] [worker_2 -> all]: ping",
        ]
        with open(self.log_path, "a", encoding="utf-8") as fh:
            for line in extra_lines:
                fh.write(line + "\n")

        imported_first = self.bus.sync_legacy_log()
        self.assertEqual(imported_first, 6)
        imported_second = self.bus.sync_legacy_log()
        self.assertEqual(imported_second, 0)

        msgs = self.bus.query(channel="all")
        self.assertEqual(len(msgs), 7)
        by_text = {m.content: m for m in msgs}
        bug_msg = next(m for m in msgs if "found crash" in m.content)
        self.assertEqual(bug_msg.msg_type, "bug_report")
        self.assertNotIn("ya29.leakABC", bug_msg.content)
        self.assertIn("[REDACTED_OAUTH_TOKEN]", bug_msg.content)
        self.assertEqual(by_text["handoff schema done"].msg_type, "handoff")
        self.assertEqual(by_text["▶️ استلمت المهمة"].msg_type, "task")
        self.assertEqual(by_text["✅ انتهيت"].msg_type, "status")
        self.assertEqual(sum(1 for m in msgs if m.content == "ping"), 2)

    def test_group_bin_mirror_option(self) -> None:
        fake_group = _write_exec_script(
            self.root / "fake_group.py",
            f"""
            import sys
            from pathlib import Path
            sender, recipient, msg = sys.argv[1], sys.argv[2], sys.argv[3]
            line = f"[2026-12-28 12:34:56] [{{sender}} -> {{recipient}}]: {{msg}}"
            log_file = Path({str(self.log_path)!r})
            log_file.parent.mkdir(parents=True, exist_ok=True)
            with open(log_file, "a", encoding="utf-8") as fh:
                fh.write(line + "\\n")
            print(line)
            """,
        )
        bus = ChatBus(
            db_path=self.root / "data" / "group_bin_test.db",
            legacy_log_path=self.log_path,
            legacy_lock_path=self.lock_path,
            group_bin=fake_group,
        )
        try:
            posted = bus.post("admin", "docs", "via fake group", use_group_bin=True)
            self.assertEqual(posted.ts, "2026-12-28 12:34:56")
            self.assertEqual(bus.sync_legacy_log(), 0)
        finally:
            bus.close()

    def test_secret_redaction_on_post(self) -> None:
        raw_jwt = (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJzdWIiOiIxMjM0NTY3ODkwIn0."
            "signature_part_abcdef12345"
        )
        msg = self.bus.post(
            "admin",
            "all",
            f"a=ya29.tok1 b=1//ref1 c={raw_jwt} d=sk-1234567890abcdef1234 access_token=secretval",
            metadata={"nested": {"token": "ya29.meta_tok"}},
        )
        for leak in ("ya29.tok1", "1//ref1", raw_jwt, "sk-1234567890abcdef1234", "secretval", "ya29.meta_tok"):
            self.assertNotIn(leak, msg.content)
            self.assertNotIn(leak, json.dumps(msg.metadata))
        log_text = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("ya29.tok1", log_text)
        self.assertNotIn("secretval", log_text)

    def test_list_channels_counts(self) -> None:
        self.bus.post("altoy", "altoy", "private note", source="ai_commander")
        self.bus.post("admin", "architect", "arch task", msg_type="task")
        self.bus.post("frontend", "worker_2", "ui work", msg_type="chat")

        channels = {c["id"]: c for c in self.bus.list_channels()}
        self.assertEqual(channels["ai_commander"]["count"], 1)
        self.assertEqual(channels["all"]["count"], 2)
        self.assertEqual(channels["squad_1"]["count"], 1)
        self.assertEqual(channels["squad_2"]["count"], 1)
        self.assertEqual(channels["squad_3"]["count"], 0)
        self.assertEqual(channels["architect"]["count"], 1)
        self.assertEqual(channels["worker_2"]["count"], 1)

    def test_multithreaded_post_safety(self) -> None:
        errors: list[Exception] = []

        def _worker(tid: int) -> None:
            try:
                for i in range(10):
                    self.bus.post("worker_1", "all", f"t{tid}-m{i}", mirror_to_legacy=True)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(self.bus.query(channel="all", limit=100)), 40)
        self.assertEqual(len(self.log_path.read_text(encoding="utf-8").splitlines()), 40)


class TestModelsStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.conf_path = self.root / "models.conf"
        self.lock_path = self.root / "models.lock"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_parse_save_preserve_comments_and_order(self) -> None:
        self.conf_path.write_text(
            "# Team model assignments\n\narchitect=Gemini Carbon|High\nfrontend=Gemini Hydrogen|Medium\n",
            encoding="utf-8",
        )
        parsed = load_models_conf(self.conf_path)
        self.assertEqual(parsed["architect"].model, "Gemini Carbon")
        self.assertEqual(parsed["architect"].effort, "High")

        res = save_models_conf(
            {
                "architect": {"model": "Gemini Neon", "effort": "XHigh"},
                "media_qa": ("Gemini Helium", "Low"),
            },
            self.conf_path,
            self.lock_path,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 2)
        text = self.conf_path.read_text(encoding="utf-8")
        self.assertIn("# Team model assignments", text)
        self.assertIn("architect=Gemini Neon|XHigh", text)
        self.assertIn("frontend=Gemini Hydrogen|Medium", text)
        self.assertIn("media_qa=Gemini Helium|Low", text)
        self.assertEqual(stat.S_IMODE(self.conf_path.stat().st_mode), 0o644)

    def test_save_accepts_multiple_shapes(self) -> None:
        save_models_conf(
            [
                ("worker_1", "Gemini Hydrogen", "High"),
                ModelAssignment(role="worker_2", model="Gemini Helium", effort=""),
            ],
            self.conf_path,
            self.lock_path,
        )
        save_models_conf(
            {"worker_3": ModelAssignment(role="worker_3", model="Gemini Neon", effort="Medium")},
            self.conf_path,
            self.lock_path,
        )
        data = load_models_dict(self.conf_path)
        self.assertEqual(data["worker_1"]["raw"], "Gemini Hydrogen|High")
        self.assertEqual(data["worker_2"]["raw"], "Gemini Helium")
        self.assertEqual(data["worker_3"]["raw"], "Gemini Neon|Medium")

    def test_validation_errors(self) -> None:
        with self.assertRaises(ValueError):
            validate_model_entry("../bad", "Gemini Hydrogen", "High")
        with self.assertRaises(ValueError):
            validate_model_entry("worker_1", "Bad|Model", "High")
        with self.assertRaises(ValueError):
            validate_model_entry("worker_1", "Bad\nModel", "High")
        with self.assertRaises(ValueError):
            validate_model_entry("worker_1", "Gemini Hydrogen", "Turbo")

        with self.assertRaises(ValueError):
            save_models_conf({"worker_1": ("Bad|Name", "High")}, self.conf_path, self.lock_path)
        self.assertFalse(self.conf_path.exists())

    def test_remove_role(self) -> None:
        self.conf_path.write_text("# Header\nworker_1=Gemini Helium|Low\nworker_2=Gemini Neon|High\n", encoding="utf-8")
        self.assertTrue(remove_role_from_models_conf("worker_1", self.conf_path, self.lock_path))
        self.assertFalse(remove_role_from_models_conf("worker_1", self.conf_path, self.lock_path))
        text = self.conf_path.read_text(encoding="utf-8")
        self.assertIn("# Header", text)
        self.assertNotIn("worker_1=", text)
        self.assertIn("worker_2=Gemini Neon|High", text)

    def test_concurrent_flock_writes(self) -> None:
        errors: list[Exception] = []

        def _update(idx: int) -> None:
            try:
                save_models_conf(
                    {f"worker_{idx}": {"model": "Gemini Hydrogen", "effort": "High"}},
                    self.conf_path,
                    self.lock_path,
                )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_update, args=(i,)) for i in range(1, 13)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        loaded = load_models_conf(self.conf_path)
        self.assertEqual(len(loaded), 12)


class TestOrchestrator(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles_dir = self.root / "profiles"
        self.profiles_dir.mkdir()
        (self.profiles_dir / "worker_1").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_read_worker_status_unlocked_and_locked(self) -> None:
        lk = self.root / "worker.lock"
        mt = self.root / "worker.meta"

        self.assertFalse(read_worker_status(lk, mt).busy)

        with open(lk, "a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                mt.write_text(
                    json.dumps(
                        {
                            "role": "worker_2",
                            "model": "Gemini ya29.secret",
                            "working_dir": str(self.root),
                            "started_at": "2026-12-28 19:00:00",
                            "started_epoch": 1700000000.0,
                            "pid": 12345,
                        }
                    ),
                    encoding="utf-8",
                )
                busy = read_worker_status(lk, mt)
                self.assertTrue(busy.busy)
                self.assertEqual(busy.role, "worker_2")
                self.assertEqual(busy.pid, 12345)
                self.assertNotIn("ya29.secret", busy.model)
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

        self.assertTrue(lk.exists())
        self.assertFalse(read_worker_status(lk, mt).busy)

    def test_build_commands_and_role_env(self) -> None:
        cmd = build_agy_chat_command(
            "/bin/agy",
            "hello world",
            model="Gemini Hydrogen",
            effort="XHigh",
            continue_session=True,
        )
        self.assertEqual(
            cmd,
            ["/bin/agy", "--model", "Gemini Hydrogen (XHigh)", "--continue", "-p", "hello world"],
        )
        orch_cmd = build_agy_chat_command(
            "/bin/agy",
            "hi",
            model="Orchestrator (Neon)",
            effort="low",
        )
        self.assertEqual(orch_cmd, ["/bin/agy", "--model", "Orchestrator (Neon)", "-p", "hi"])
        self.assertNotIn("--effort", orch_cmd)
        clamped_cmd = build_agy_chat_command(
            "/bin/agy",
            "hi",
            model="Claude Sonnet 5.5",
            effort="XHigh",
        )
        self.assertEqual(clamped_cmd, ["/bin/agy", "--model", "Claude Sonnet 5.5 (High)", "-p", "hi"])
        conv_cmd = build_agy_chat_command("/bin/agy", "hi", conversation_id="conv-123", continue_session=True)
        self.assertIn("--conversation", conv_cmd)
        self.assertNotIn("--continue", conv_cmd)
        self.assertEqual(build_agy_login_command("/bin/agy"), ["/bin/agy", "login"])

        host_home = self.root / "host_home"
        host_env = build_role_env("altoy", self.profiles_dir, host_home=host_home)
        self.assertEqual(host_env["HOME"], str(host_home))

        worker_env = build_role_env("worker_1", self.profiles_dir, host_home=host_home)
        self.assertEqual(worker_env["HOME"], str(self.profiles_dir / "worker_1"))
        self.assertEqual(worker_env["XDG_CONFIG_HOME"], str(self.profiles_dir / "worker_1" / ".config"))
        self.assertEqual(worker_env["DBUS_SESSION_BUS_ADDRESS"], "disabled:")
        self.assertEqual(worker_env["GNOME_KEYRING_CONTROL"], "")

        with self.assertRaises(ValueError):
            build_role_env("../escape", self.profiles_dir)

    def test_process_runner_streaming_and_redaction(self) -> None:
        script = _write_exec_script(
            self.root / "stream_mock.py",
            """
            import sys
            print("hello line ya29.out_secret", flush=True)
            print("err line 1//ref_secret", file=sys.stderr, flush=True)
            """,
        )
        seen: list[str] = []
        res = ProcessRunner().run([sys.executable, str(script)], on_line=seen.append, timeout=10)
        self.assertTrue(res["ok"])
        self.assertEqual(res["returncode"], 0)
        self.assertNotIn("ya29.out_secret", res["stdout"])
        self.assertNotIn("1//ref_secret", res["stderr"])
        self.assertEqual(len(seen), 2)
        self.assertTrue(all("secret" not in line for line in seen))

    def test_process_runner_timeout_and_cancel(self) -> None:
        sleeper = _write_exec_script(
            self.root / "sleep_mock.py",
            """
            import subprocess, sys, time
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            time.sleep(30)
            """,
        )
        t0 = time.monotonic()
        timed = ProcessRunner().run([sys.executable, str(sleeper)], timeout=0.3)
        self.assertFalse(timed["ok"])
        self.assertTrue(timed["timed_out"])
        self.assertLess(time.monotonic() - t0, 5.0)

        cancel_ev = threading.Event()
        timer = threading.Timer(0.2, cancel_ev.set)
        timer.start()
        try:
            cancelled = ProcessRunner().run(
                [sys.executable, str(sleeper)],
                cancel_event=cancel_ev,
                timeout=15.0,
            )
        finally:
            timer.cancel()
        self.assertFalse(cancelled["ok"])
        self.assertTrue(cancelled["cancelled"])

    def test_run_ai_prompt_mock_script(self) -> None:
        mock_agy = _write_exec_script(
            self.root / "mock_agy.py",
            """
            import json, sys
            print("AI_OK " + json.dumps(sys.argv[1:]) + " ya29.prompt_leak")
            """,
        )
        res = run_ai_prompt(
            str(mock_agy),
            "Summarize status",
            model="Gemini Helium",
            effort="High",
            continue_session=True,
            role="altoy",
            profiles_dir=self.profiles_dir,
            timeout=10,
        )
        self.assertTrue(res["ok"])
        self.assertIn("--model", res["output"])
        self.assertIn("Gemini Helium (High)", res["output"])
        self.assertIn("--continue", res["output"])
        self.assertNotIn("ya29.prompt_leak", res["output"])

        with mock.patch("tonytak_cc.core.orchestrator.shutil.which", return_value=None):
            missing = run_ai_prompt("", "hi", timeout=5)
        self.assertFalse(missing["ok"])
        explicit_missing = run_ai_prompt("/nonexistent/agy_binary_xyz", "hi", timeout=5)
        self.assertFalse(explicit_missing["ok"])

    def test_run_agy_login_verification_url(self) -> None:
        verify = "https://accounts.google.com/v3/signin/continue?sarp=1&scc=1"
        mock_agy = _write_exec_script(
            self.root / "mock_login.py",
            f"""
            import os
            from pathlib import Path
            wrapper = Path(os.environ["BROWSER"])
            assert wrapper.is_file()
            print("Open this link: {verify}")
            """,
        )
        res = run_agy_login(
            str(mock_agy),
            role="worker_1",
            profiles_dir=self.profiles_dir,
            chrome_profile_dir="Profile 2",
            chrome_bin="/usr/bin/true",
            timeout=10,
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res["needs_verification"])
        self.assertEqual(res["verification_url"], verify)
        self.assertEqual(res["chrome_profile_dir"], "Profile 2")

        bad = run_agy_login(
            str(mock_agy),
            role="worker_1",
            profiles_dir=self.profiles_dir,
            chrome_profile_dir="../bad",
            timeout=5,
        )
        self.assertFalse(bad["ok"])

    def test_run_worker_task_lock_meta_lifecycle(self) -> None:
        lk = self.root / "team_worker.lock"
        mt = self.root / "team_worker.meta"
        mock_agy = _write_exec_script(
            self.root / "mock_worker.py",
            f"""
            import json, os
            from pathlib import Path
            assert os.environ.get("AGY_WORKER_ACTIVE") == "1"
            meta = json.loads(Path({str(mt)!r}).read_text(encoding="utf-8"))
            assert meta["role"] == "worker_1"
            print("worker done")
            """,
        )
        res = run_worker_task(
            role="worker_1",
            task="Execute test task",
            profiles_dir=self.profiles_dir,
            agy_bin=str(mock_agy),
            model="Gemini Hydrogen",
            effort="High",
            working_dir=self.root,
            timeout=10,
            lock_path=lk,
            meta_path=mt,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["output"], "worker done")
        self.assertTrue(lk.exists())  # Never unlink lock file
        self.assertFalse(mt.exists())  # Meta file cleaned up

        # Busy lock rejects concurrent run cleanly
        with open(lk, "a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                busy_res = run_worker_task(
                    role="worker_1",
                    task="Blocked task",
                    profiles_dir=self.profiles_dir,
                    agy_bin=str(mock_agy),
                    lock_path=lk,
                    meta_path=mt,
                )
                self.assertFalse(busy_res["ok"])
                self.assertTrue(busy_res["busy"])
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


class TestMcpBridge(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profiles_dir = self.root / "profiles"
        self.data_dir = self.root / "data"
        self.profiles_dir.mkdir()
        self.data_dir.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_inspect_mcp_config_redacts_secrets(self) -> None:
        cfg_path = self.root / "mcp_config.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "team-orchestrator": {
                            "command": "python3",
                            "args": ["/opt/server.py", "--api-key", "supersecret", "TOKEN=abc"],
                            "env": {
                                "GEMINI_API_KEY": "sk-1234567890abcdef1234",
                                "OTHER_ENV": "plain-secret-env",
                            },
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        res = inspect_mcp_config(cfg_path)
        self.assertTrue(res["ok"])
        self.assertTrue(res["has_team_orchestrator"])
        srv = res["servers"]["team-orchestrator"]
        self.assertEqual(srv["env"]["GEMINI_API_KEY"], "[REDACTED]")
        self.assertEqual(srv["env"]["OTHER_ENV"], "[REDACTED]")
        self.assertNotIn("supersecret", json.dumps(res))
        self.assertNotIn("abc", json.dumps(srv["args"]))
        self.assertNotIn("sk-1234567890abcdef1234", json.dumps(res))

        missing = inspect_mcp_config(self.root / "missing.json")
        self.assertFalse(missing["ok"])
        self.assertFalse(missing["exists"])

        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertFalse(inspect_mcp_config(bad)["ok"])

    def test_build_team_mcp_entry(self) -> None:
        server = self.profiles_dir / "team-mcp" / "server.py"
        entry = build_team_mcp_entry(server, python_bin="/usr/bin/python3")
        self.assertEqual(entry["command"], "/usr/bin/python3")
        self.assertEqual(entry["args"], [str(server)])
        self.assertEqual(entry["env"]["PYTHONUNBUFFERED"], "1")

    def test_get_bridge_status(self) -> None:
        (self.data_dir / "team_bus.db").write_text("", encoding="utf-8")
        (self.profiles_dir / "group_chat.log").write_text("", encoding="utf-8")
        (self.profiles_dir / "team-mcp").mkdir()
        (self.profiles_dir / "team-mcp" / "server.py").write_text("", encoding="utf-8")

        status = get_bridge_status(
            self.profiles_dir,
            self.data_dir,
            lock_path=self.root / "w.lock",
            meta_path=self.root / "w.meta",
        )
        self.assertTrue(status["ok"])
        self.assertTrue(status["files"]["team_bus_db"]["exists"])
        self.assertTrue(status["files"]["group_chat_log"]["exists"])
        self.assertFalse(status["files"]["models_conf"]["exists"])
        self.assertTrue(status["files"]["team_mcp_server"]["exists"])
        self.assertFalse(status["worker_status"]["busy"])

    def test_mcp_bridge_facade_end_to_end(self) -> None:
        bus = ChatBus(
            db_path=self.data_dir / "team_bus.db",
            legacy_log_path=self.profiles_dir / "group_chat.log",
            legacy_lock_path=self.root / "g.lock",
        )
        try:
            bridge = McpBridge(
                chat_bus=bus,
                models_conf_path=self.profiles_dir / "models.conf",
                models_lock_path=self.root / "m.lock",
                worker_lock_path=self.root / "w.lock",
                worker_meta_path=self.root / "w.meta",
            )
            posted = bridge.post_message("admin", "architect", "Check ya29.bridge_secret", msg_type="task")
            self.assertTrue(posted["ok"])
            self.assertNotIn("ya29.bridge_secret", posted["message"]["content"])

            msgs = bridge.read_messages(channel="architect")
            self.assertEqual(len(msgs), 1)
            self.assertNotIn("ya29.bridge_secret", msgs[0]["content"])

            upd = bridge.update_model("architect", "Gemini Neon", "XHigh")
            self.assertTrue(upd["ok"])
            self.assertEqual(bridge.list_models()["architect"]["raw"], "Gemini Neon|XHigh")

            ws = bridge.worker_status()
            self.assertFalse(ws["busy"])
        finally:
            bus.close()


if __name__ == "__main__":
    unittest.main()
