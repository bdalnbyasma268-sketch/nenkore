"""Persistent NDJSON `agy --no-server` subprocess pool with standby pre-warming."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets
from tonytak_cc.core.orchestrator import _terminate_process_group, build_role_env
from tonytak_cc.core.token_tracker import parse_stream_json_line

_MAX_STDERR_LINES = 40
_MAX_DURATION_SAMPLES = 50
_NON_INIT_TURN_KINDS = frozenset({"text", "result", "tool", "subagent"})
_HOST_ROLES = frozenset({"altoy", "host"})
_AUTH_TOKEN_FILES = (
    "antigravity-oauth-token",
    "antigravity-oauth-token-unified",
)


def _resolve_team_orchestrator_entry(
    profiles_dir: Path,
    host_home: Path,
) -> dict[str, Any] | None:
    """Locate lightweight local `team-orchestrator` MCP config without loading heavy MCPs."""
    for cfg_path in (
        host_home / ".gemini" / "config" / "mcp_config.json",
        host_home / ".gemini" / "antigravity" / "mcp_config.json",
        host_home / ".gemini" / "antigravity-cli" / "mcp_config.json",
    ):
        if not cfg_path.is_file():
            continue
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError, TypeError):
            continue
        servers = raw.get("mcpServers") if isinstance(raw, dict) else None
        if isinstance(servers, dict) and isinstance(servers.get("team-orchestrator"), dict):
            return dict(servers["team-orchestrator"])

    server_script = Path(profiles_dir) / "team-mcp" / "server.py"
    if server_script.is_file():
        venv_py = Path(profiles_dir) / "team-mcp" / ".venv" / "bin" / "python"
        py_bin = str(venv_py) if venv_py.is_file() and os.access(venv_py, os.X_OK) else sys.executable
        return {
            "command": py_bin,
            "args": [str(server_script)],
            "env": {"PYTHONUNBUFFERED": "1"},
        }
    return None


def _build_builtin_team_mcp_entry(
    *,
    settings_path: Path | None = None,
    web_base_url: str = "",
    session_token: str = "",
) -> dict[str, Any]:
    """Build portable stdio MCP entry pointing to `python3 -m tonytak_cc.mcp_team_server`."""
    src_root = str(Path(__file__).resolve().parents[2])
    env: dict[str, str] = {
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": src_root,
    }
    if settings_path is not None:
        env["TONYTAK_SETTINGS_PATH"] = str(Path(settings_path))
    if web_base_url:
        env["TONYTAK_WEB_URL"] = str(web_base_url)
    if session_token:
        env["TONYTAK_SESSION_TOKEN"] = str(session_token)
    return {
        "command": sys.executable,
        "args": ["-m", "tonytak_cc.mcp_team_server"],
        "env": env,
    }


def prepare_fast_chat_home(
    role: str,
    profiles_dir: Path,
    fast_home_base: Path,
    host_home: Path | None = None,
    *,
    settings_path: Path | None = None,
    web_base_url: str = "",
    session_token: str = "",
) -> tuple[Path, dict[str, str]]:
    """Build a lightweight isolated HOME with zero heavy MCP servers for fast chat/workers.

    Symlinks ONLY the role's OAuth token files, unified session marker, and
    conversation/brain stores from the real profile directory (never copying or
    exposing raw token contents). Keeps ONLY the ultra-light local
    `team-orchestrator` MCP server (preferring the portable built-in sequential
    queue & persistent memory MCP server when Control Center context is supplied)
    while skipping all heavy browser/media MCP servers.
    """
    clean_role = (role or "altoy").strip() or "altoy"
    resolved_host = Path(host_home) if host_home is not None else Path.home()
    source_home = resolved_host if clean_role in _HOST_ROLES else (Path(profiles_dir) / clean_role)

    safe_role = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in clean_role) or "altoy"
    fast_home = Path(fast_home_base) / safe_role
    cli_dir = fast_home / ".gemini" / "antigravity-cli"
    ag_dir = fast_home / ".gemini" / "antigravity"
    gem_cfg_dir = fast_home / ".gemini" / "config"
    cfg_dir = fast_home / ".config"

    for d in (fast_home, cli_dir, ag_dir, gem_cfg_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(fast_home, 0o700)
    except OSError:
        pass

    src_cli = source_home / ".gemini" / "antigravity-cli"
    for name in _AUTH_TOKEN_FILES:
        src = src_cli / name
        dst = cli_dir / name
        if src.exists():
            try:
                if dst.is_symlink() or dst.exists():
                    if dst.is_symlink() and dst.resolve() == src.resolve():
                        continue
                    dst.unlink()
                os.symlink(src, dst)
            except OSError:
                pass

    # Link unified session marker if present (required by accounts using unified OAuth tokens)
    src_unified = source_home / ".gemini" / "antigravity-unified-session"
    dst_unified = fast_home / ".gemini" / "antigravity-unified-session"
    if src_unified.exists():
        try:
            if dst_unified.is_symlink() or dst_unified.exists():
                if not (dst_unified.is_symlink() and dst_unified.resolve() == src_unified.resolve()):
                    dst_unified.unlink()
                    os.symlink(src_unified, dst_unified)
            else:
                os.symlink(src_unified, dst_unified)
        except OSError:
            pass

    # Link conversations & brain directories so `--conversation` resume and real token tracking stay unified
    for src_dir, dst_dir in (
        (source_home / ".gemini" / "antigravity" / "conversations", ag_dir / "conversations"),
        (src_cli / "conversations", cli_dir / "conversations"),
        (source_home / ".gemini" / "antigravity" / "brain", ag_dir / "brain"),
        (src_cli / "brain", cli_dir / "brain"),
    ):
        if src_dir.is_dir():
            try:
                if not dst_dir.exists() and not dst_dir.is_symlink():
                    os.symlink(src_dir, dst_dir)
            except OSError:
                pass

    # Keep ONLY the lightweight local `team-orchestrator` MCP (skips all heavy MCP servers)
    if settings_path is not None or web_base_url:
        team_entry: dict[str, Any] | None = _build_builtin_team_mcp_entry(
            settings_path=settings_path,
            web_base_url=web_base_url,
            session_token=session_token,
        )
    else:
        team_entry = _resolve_team_orchestrator_entry(Path(profiles_dir), resolved_host)

    mcp_payload = (
        {"mcpServers": {"team-orchestrator": team_entry}}
        if team_entry is not None
        else {"mcpServers": {}}
    )
    mcp_text = json.dumps(mcp_payload, indent=2) + "\n"
    for mcp_file in (
        gem_cfg_dir / "mcp_config.json",
        ag_dir / "mcp_config.json",
        cli_dir / "mcp_config.json",
    ):
        try:
            mcp_file.write_text(mcp_text, encoding="utf-8")
        except OSError:
            pass

    if team_entry is not None:
        settings_payload = {
            "permissions": {
                "allow": [
                    "mcp(team-orchestrator/*)",
                ]
            },
            "trustedWorkspaces": [str(fast_home), str(resolved_host)],
        }
        settings_text = json.dumps(settings_payload, indent=2) + "\n"
        for sp in (
            cli_dir / "settings.json",
            gem_cfg_dir / "settings.json",
            fast_home / ".gemini" / "settings.json",
        ):
            try:
                sp.write_text(settings_text, encoding="utf-8")
            except OSError:
                pass

        gemini_md = fast_home / ".gemini" / "GEMINI.md"
        try:
            gemini_md.write_text(
                "# tonytak Control Center — Multi-Account Team Commander\n\n"
                f"You are running inside **tonytak Control Center** as role `{clean_role}`.\n"
                "You have **full permissions** and direct live control over all signed-in team accounts "
                "and models via the `team-orchestrator` MCP server:\n"
                "- `list_team_roles`: lists all connected profile accounts, Gmail addresses, tiers, "
                "configured models, persistent memory run counts, and active worker queue state.\n"
                "- `get_team_status`: reads live/cached quotas (left% / used%) and real multi-account "
                "token consumption across all accounts (pass `refresh=True, role=<name>` for live check).\n"
                "- `inspect_account`: inspects any single account live.\n"
                "- `get_models_config` / `set_role_model`: reads or updates any account's model & thinking level.\n"
                "- `queue_worker` / `queue_pipeline`: enqueues one or more team worker accounts "
                "(`architect`, `frontend`, `media_qa`, `docs`, `worker_1..10`). By default, concurrency is "
                "**1 worker at a time** (CPU-safe sequential mode). Whenever the user has a powerful PC or "
                "explicitly asks to run multiple workers in parallel (e.g. 'شغل كذا وكيل مع بعض' / 'run in parallel'), "
                "call `set_worker_concurrency(max_concurrent=N)` or pass `parallel=True` / `max_concurrent=N` "
                "to run multiple distinct worker accounts simultaneously! Two jobs for the SAME role still "
                "serialize automatically so per-role memory never corrupts.\n"
                "- `set_worker_concurrency`: switches worker execution live between `1` (sequential default) "
                "and `2..12` (parallel distinct accounts).\n"
                "- `run_worker`: enqueues a worker into the queue and waits for completion.\n"
                "- `get_worker_queue` / `get_worker_memory`: monitors active/queued/finished workers, current "
                "`max_concurrent`, and each worker's persistent memory ledger.\n"
                "- `pick_best_account` / `get_host_resources`: picks the highest-quota active account for a model "
                "and checks live host CPU/RAM load.\n"
                "- `run_playbook`: launches a built-in DAG squad pipeline (`full_feature_dag`, `security_audit`, "
                "`bug_fix_verify`, `docs_and_readme`) with automatic `depends_on` ordering and Git worktrees.\n"
                "- `get_worktree_diff` / `merge_worktree`: inspects and merges isolated Git worktree branches.\n"
                "- `stop_worker` / `retry_worker`: stops a worker while **saving its conversation ID & memory** "
                "or resumes it later without losing prior work (`resume_memory=True` by default).\n"
                "- `group_read` / `group_post` / `group_inbox`: communicates on the shared team bus.\n\n"
                "**CRITICAL RULES:**\n"
                "1. When the user asks about connected accounts, quotas, models, or running the team, "
                "ALWAYS call `team-orchestrator` tools (`list_team_roles`, `get_team_status`, `queue_worker`, "
                "`queue_pipeline`, `set_worker_concurrency`, `run_worker`, `get_worker_queue`, `get_worker_memory`).\n"
                "2. Default to sequential 1-at-a-time execution when the user does not ask for parallel runs — "
                "AND if the user explicitly asks to run multiple workers concurrently in parallel, immediately "
                "honor that request using `parallel=True` / `max_concurrent=N` or `set_worker_concurrency(N)` "
                "(never refuse parallel execution when the user asks for it).\n"
                "3. Always keep `resume_memory=True` when restarting or following up with a worker so it "
                "resumes its saved conversation and remembers everything it did previously.\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    env = os.environ.copy()
    env["HOME"] = str(fast_home)
    env["XDG_CONFIG_HOME"] = str(cfg_dir)
    env["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
    env["GNOME_KEYRING_CONTROL"] = ""
    return fast_home, env


def build_persistent_agy_command(
    agy_bin: str,
    cli_model: str = "",
    agy_conv_id: str = "",
    *,
    fast_mode: bool = False,
    auto_approve: bool = False,
) -> list[str]:
    """Build argument list for persistent stream-json `agy` subprocess (never using `--effort`)."""
    cmd = [
        str(agy_bin),
        "--no-server",
    ]
    if auto_approve:
        cmd.append("--dangerously-skip-permissions")
    if fast_mode:
        cmd.append("--disable-slash-commands")
    cmd.extend(
        [
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
        ]
    )
    clean_model = (cli_model or "").strip()
    if clean_model:
        cmd.extend(["--model", clean_model])
    clean_conv = (agy_conv_id or "").strip()
    if clean_conv:
        cmd.extend(["--conversation", clean_conv])
    return cmd


class _PersistentSession:
    """Single persistent `agy --no-server` NDJSON subprocess with async pipe readers."""

    def __init__(
        self,
        *,
        proc: subprocess.Popen[str],
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        agy_conversation_id: str = "",
        conv_id: str = "",
        fast_mode: bool = False,
    ) -> None:
        self.proc = proc
        self.pid: int = proc.pid
        self.agy_bin = agy_bin
        self.role = role
        self.cli_model = cli_model
        self.profiles_dir = Path(profiles_dir)
        self.agy_conversation_id = agy_conversation_id
        self.conv_id = conv_id
        self.fast_mode = bool(fast_mode)

        now = time.monotonic()
        self.created_at: float = now
        self.last_used_at: float = now
        self.busy: bool = False

        self.stderr_lines: deque[str] = deque(maxlen=_MAX_STDERR_LINES)
        self._stdout_queue: queue.Queue[str | None] = queue.Queue()
        self._eof = threading.Event()
        self._cb_lock = threading.Lock()
        self._on_stderr_cb: Callable[[str], None] | None = None
        self._close_lock = threading.Lock()
        self._closed = False

        self._stdout_thread = threading.Thread(
            target=self._pump_stdout,
            name=f"agy-stdout-{self.pid}",
            daemon=True,
        )
        self._stderr_thread = threading.Thread(
            target=self._pump_stderr,
            name=f"agy-stderr-{self.pid}",
            daemon=True,
        )
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _pump_stdout(self) -> None:
        stream = self.proc.stdout
        try:
            if stream is not None:
                for raw_line in iter(stream.readline, ""):
                    self._stdout_queue.put(raw_line)
        except (OSError, ValueError):
            pass
        finally:
            self._eof.set()
            self._stdout_queue.put(None)
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    def _pump_stderr(self) -> None:
        stream = self.proc.stderr
        try:
            if stream is not None:
                for raw_line in iter(stream.readline, ""):
                    clean = redact_secrets(raw_line.rstrip("\r\n"))
                    if not clean:
                        continue
                    with self._cb_lock:
                        self.stderr_lines.append(clean)
                        cb = self._on_stderr_cb
                    if cb is not None:
                        try:
                            cb(clean)
                        except Exception:
                            pass
        except (OSError, ValueError):
            pass
        finally:
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    def set_stderr_callback(self, cb: Callable[[str], None] | None) -> None:
        with self._cb_lock:
            self._on_stderr_cb = cb

    def get_stderr_snapshot(self) -> list[str]:
        with self._cb_lock:
            return list(self.stderr_lines)

    def is_alive(self) -> bool:
        return (not self._closed) and (self.proc.poll() is None) and (not self._eof.is_set())

    def wait_for_init(
        self,
        timeout: float,
        cancel_event: threading.Event | None = None,
        shutdown_event: threading.Event | None = None,
    ) -> tuple[bool, str, str]:
        """Wait for the initial `{\"event\": \"init\", ...}` NDJSON line.

        Returns ``(ok, reason, agy_conversation_id)`` where reason is one of
        ``"ok" | "fallback" | "cancelled" | "timeout"``.
        """
        deadline = time.monotonic() + max(0.1, float(timeout))
        while True:
            if (cancel_event is not None and cancel_event.is_set()) or (
                shutdown_event is not None and shutdown_event.is_set()
            ):
                return False, "cancelled", ""
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False, "timeout", ""
            try:
                raw_line = self._stdout_queue.get(timeout=min(0.05, remaining))
            except queue.Empty:
                if self.proc.poll() is not None and self._eof.is_set():
                    return False, "fallback", ""
                continue

            if raw_line is None:
                return False, "fallback", ""

            parsed = parse_stream_json_line(raw_line)
            kind = parsed.get("kind")
            if kind == "init":
                learned = str(parsed.get("conversation_id") or "").strip()
                if learned:
                    self.agy_conversation_id = learned
                self.last_used_at = time.monotonic()
                return True, "ok", self.agy_conversation_id
            if kind in _NON_INIT_TURN_KINDS:
                # Subprocess immediately produced single-shot output without waiting for stdin
                return False, "fallback", ""

    def close(self, *, terminate: bool = True) -> None:
        """Terminate process group (if running), close all pipes, and reap child cleanly."""
        with self._close_lock:
            if self._closed:
                return
            self._closed = True

        self.set_stderr_callback(None)

        stdin = self.proc.stdin
        if stdin is not None:
            try:
                stdin.close()
            except (OSError, ValueError):
                pass

        if self.proc.poll() is None:
            if terminate:
                _terminate_process_group(self.proc, grace_seconds=2.0)
            else:
                try:
                    self.proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    _terminate_process_group(self.proc, grace_seconds=1.5)
        else:
            try:
                self.proc.wait(timeout=0.5)
            except (subprocess.TimeoutExpired, OSError):
                pass

        for thread in (self._stdout_thread, self._stderr_thread):
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=1.5)

        for stream in (self.proc.stdout, self.proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass


class PersistentAgySessionPool:
    """Manages persistent `agy --no-server` NDJSON sessions and 1 standby warm process."""

    def __init__(
        self,
        *,
        max_sessions: int = 2,
        idle_ttl: float = 600.0,
        init_timeout: float = 90.0,
        turn_timeout: float = 240.0,
        persistent_enabled: bool = True,
        fast_home_base: Path | None = None,
        auto_approve: bool = False,
        settings_path: Path | None = None,
        web_base_url: str = "",
        session_token: str = "",
    ) -> None:
        self.max_sessions = max(1, int(max_sessions))
        self.idle_ttl = max(1.0, float(idle_ttl))
        self.init_timeout = max(0.5, float(init_timeout))
        self.turn_timeout = max(0.5, float(turn_timeout))
        self.persistent_enabled = bool(persistent_enabled)
        self.fast_home_base = Path(fast_home_base) if fast_home_base is not None else None
        self.auto_approve = bool(auto_approve)
        self.settings_path = Path(settings_path) if settings_path is not None else None
        self.web_base_url = str(web_base_url or "")
        self.session_token = str(session_token or "")

        self._lock = threading.RLock()
        self._sessions: dict[str, _PersistentSession] = {}
        self._standby: _PersistentSession | None = None
        self._state: str = "idle"
        self._warming: bool = False
        self._warm_target: tuple[str, str, bool] = ("", "", False)
        self._warmup_gen: int = 0
        self._warmup_cancel: threading.Event | None = None
        self._warmup_done = threading.Event()
        self._warmup_done.set()
        self._warmup_threads: list[threading.Thread] = []
        self._shutdown: bool = False
        self._shutdown_event = threading.Event()

        self._durations: deque[float] = deque(maxlen=_MAX_DURATION_SAMPLES)
        self._last_turn_seconds: float | None = None

    def configure_context(
        self,
        *,
        auto_approve: bool | None = None,
        settings_path: Path | None = None,
        web_base_url: str | None = None,
        session_token: str | None = None,
    ) -> None:
        """Update runtime Commander permission & Control Center MCP bridge context."""
        with self._lock:
            if auto_approve is not None:
                self.auto_approve = bool(auto_approve)
            if settings_path is not None:
                self.settings_path = Path(settings_path)
            if web_base_url is not None:
                self.web_base_url = str(web_base_url)
            if session_token is not None:
                self.session_token = str(session_token)

    # ------------------------------------------------------------------
    # Status & Metrics
    # ------------------------------------------------------------------

    def record_turn_duration(self, duration_s: float) -> None:
        """Record elapsed turn duration (seconds) for status/health metrics."""
        clean = round(max(0.0, float(duration_s)), 3)
        with self._lock:
            self._durations.append(clean)
            self._last_turn_seconds = clean

    def get_standby_pid(self) -> int | None:
        """Return PID of the current alive warm standby session, if any."""
        with self._lock:
            if self._standby is not None and self._standby.is_alive():
                return self._standby.pid
            return None

    def status_snapshot(self) -> dict[str, Any]:
        """Return a thread-safe snapshot of session pool health and timing metrics."""
        with self._lock:
            alive_sessions = sum(1 for s in self._sessions.values() if s.is_alive())
            standby_alive = self._standby is not None and self._standby.is_alive()
            warm_model = self._standby.cli_model if standby_alive and self._standby else self._warm_target[1]
            warm_role = self._standby.role if standby_alive and self._standby else self._warm_target[0]
            warm_fast = self._standby.fast_mode if standby_alive and self._standby else self._warm_target[2]

            if self._shutdown:
                state = "stopped"
            elif not self.persistent_enabled:
                state = "fallback"
            elif standby_alive or alive_sessions > 0:
                state = "ready"
            elif self._warming:
                state = "warming"
            else:
                state = self._state

            avg_turn = (
                round(sum(self._durations) / len(self._durations), 3)
                if self._durations
                else None
            )
            return {
                "state": state,
                "active_sessions": alive_sessions,
                "warm_standby": standby_alive,
                "warm_model": warm_model,
                "warm_role": warm_role,
                "warm_fast_mode": warm_fast,
                "avg_turn_seconds": avg_turn,
                "last_turn_seconds": self._last_turn_seconds,
                "persistent_enabled": self.persistent_enabled,
            }

    # ------------------------------------------------------------------
    # Internal spawn & eviction helpers
    # ------------------------------------------------------------------

    def _notify_status(self, on_status: Callable[[dict[str, Any]], None] | None) -> None:
        if on_status is None:
            return
        try:
            on_status(self.status_snapshot())
        except Exception:
            pass

    def _spawn_session(
        self,
        *,
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        agy_conv_id: str = "",
        conv_id: str = "",
        fast_mode: bool = False,
    ) -> _PersistentSession:
        use_fast = bool(fast_mode and self.fast_home_base is not None)
        with self._lock:
            auto_approve = self.auto_approve
            settings_path = self.settings_path
            web_base_url = self.web_base_url
            session_token = self.session_token

        cmd = build_persistent_agy_command(
            agy_bin,
            cli_model=cli_model,
            agy_conv_id=agy_conv_id,
            fast_mode=use_fast,
            auto_approve=auto_approve,
        )
        cwd: str | None = None
        if use_fast and self.fast_home_base is not None:
            fast_home, env = prepare_fast_chat_home(
                role,
                Path(profiles_dir),
                self.fast_home_base,
                settings_path=settings_path,
                web_base_url=web_base_url,
                session_token=session_token,
            )
            cwd = str(fast_home)
        else:
            env = build_role_env(role, Path(profiles_dir))
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        return _PersistentSession(
            proc=proc,
            agy_bin=agy_bin,
            role=role,
            cli_model=cli_model,
            profiles_dir=Path(profiles_dir),
            agy_conversation_id=agy_conv_id,
            conv_id=conv_id,
            fast_mode=use_fast,
        )

    def _collect_evictions_locked(self, reserve_slots: int = 0) -> list[_PersistentSession]:
        """Collect dead sessions and LRU idle sessions exceeding max_sessions."""
        to_close: list[_PersistentSession] = []
        dead_keys = [cid for cid, sess in self._sessions.items() if not sess.is_alive()]
        for cid in dead_keys:
            to_close.append(self._sessions.pop(cid))

        target_limit = max(0, self.max_sessions - reserve_slots)
        while len(self._sessions) > target_limit:
            idle_candidates = [
                (sess.last_used_at, cid)
                for cid, sess in self._sessions.items()
                if not sess.busy
            ]
            if not idle_candidates:
                break
            idle_candidates.sort(key=lambda item: item[0])
            evict_cid = idle_candidates[0][1]
            to_close.append(self._sessions.pop(evict_cid))
        return to_close

    # ------------------------------------------------------------------
    # Standby Pre-Warming
    # ------------------------------------------------------------------

    def warmup(
        self,
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        *,
        fast_mode: bool = False,
    ) -> dict[str, Any]:
        """Spawn 1 warm standby process and wait for its `init` event (`state='ready'`).

        If the process fails or exits before `init`, records `state='fallback'` cleanly.
        """
        clean_bin = (agy_bin or "").strip()
        clean_role = (role or "altoy").strip() or "altoy"
        clean_model = (cli_model or "").strip()
        use_fast = bool(fast_mode and self.fast_home_base is not None)
        resolved_profiles = Path(profiles_dir)

        old_standby: _PersistentSession | None = None
        with self._lock:
            if self._shutdown or not self.persistent_enabled:
                return self.status_snapshot()
            if not clean_bin:
                self._state = "fallback"
                self._warming = False
                self._warmup_done.set()
                snap = self.status_snapshot()
                self._notify_status(on_status)
                return snap

            if (
                self._standby is not None
                and self._standby.is_alive()
                and self._standby.agy_bin == clean_bin
                and self._standby.role == clean_role
                and self._standby.cli_model == clean_model
                and self._standby.fast_mode == use_fast
            ):
                self._state = "ready"
                self._warming = False
                self._warmup_done.set()
                return self.status_snapshot()

            if self._standby is not None:
                old_standby = self._standby
                self._standby = None

            if self._warmup_cancel is not None:
                self._warmup_cancel.set()
            warmup_cancel = threading.Event()
            self._warmup_cancel = warmup_cancel

            self._warmup_gen += 1
            my_gen = self._warmup_gen
            self._warming = True
            self._warm_target = (clean_role, clean_model, use_fast)
            self._state = "warming"
            self._warmup_done.clear()

        if old_standby is not None:
            old_standby.close(terminate=True)
        self._notify_status(on_status)

        session: _PersistentSession | None = None
        try:
            session = self._spawn_session(
                agy_bin=clean_bin,
                role=clean_role,
                cli_model=clean_model,
                profiles_dir=resolved_profiles,
                fast_mode=use_fast,
            )
            ok_init, _reason, _conv = session.wait_for_init(
                timeout=self.init_timeout,
                cancel_event=warmup_cancel,
                shutdown_event=self._shutdown_event,
            )
            # Confirm process remained alive waiting for stdin after init
            alive_after = ok_init and session.is_alive()
        except Exception:
            alive_after = False

        discard_session: _PersistentSession | None = None
        with self._lock:
            if self._shutdown or my_gen != self._warmup_gen:
                discard_session = session
                if my_gen == self._warmup_gen:
                    self._warming = False
                    self._warmup_done.set()
            elif alive_after and session is not None:
                self._standby = session
                self._warming = False
                self._state = "ready"
                self._warmup_done.set()
            else:
                discard_session = session
                self._warming = False
                self._state = "fallback"
                self._warmup_done.set()

        if discard_session is not None:
            discard_session.close(terminate=True)

        snap = self.status_snapshot()
        self._notify_status(on_status)
        return snap

    def warmup_async(
        self,
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        *,
        fast_mode: bool = False,
    ) -> dict[str, Any]:
        """Trigger standby pre-warming on a background daemon thread without blocking."""
        clean_bin = (agy_bin or "").strip()
        clean_role = (role or "altoy").strip() or "altoy"
        clean_model = (cli_model or "").strip()
        use_fast = bool(fast_mode and self.fast_home_base is not None)

        with self._lock:
            if self._shutdown or not self.persistent_enabled:
                return self.status_snapshot()
            if not clean_bin:
                self._state = "fallback"
                return self.status_snapshot()
            if (
                self._standby is not None
                and self._standby.is_alive()
                and self._standby.agy_bin == clean_bin
                and self._standby.role == clean_role
                and self._standby.cli_model == clean_model
                and self._standby.fast_mode == use_fast
            ):
                return self.status_snapshot()
            if self._warming and self._warm_target == (clean_role, clean_model, use_fast):
                return self.status_snapshot()

            self._warming = True
            self._warm_target = (clean_role, clean_model, use_fast)
            self._state = "warming"
            self._warmup_done.clear()

            thread = threading.Thread(
                target=self.warmup,
                args=(clean_bin, clean_role, clean_model, Path(profiles_dir), on_status),
                kwargs={"fast_mode": use_fast},
                name="agy-warmup",
                daemon=True,
            )
            self._warmup_threads = [t for t in self._warmup_threads if t.is_alive()]
            self._warmup_threads.append(thread)

        thread.start()
        return self.status_snapshot()

    # ------------------------------------------------------------------
    # Per-Conversation Execution
    # ------------------------------------------------------------------

    def run_turn(
        self,
        *,
        conv_id: str,
        prompt: str,
        agy_bin: str,
        role: str = "altoy",
        cli_model: str = "",
        profiles_dir: Path,
        agy_conv_id: str = "",
        on_line: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        on_phase: Callable[[str, str], None] | None = None,
        cancel_event: threading.Event | None = None,
        turn_timeout: float | None = None,
        auto_rewarm: bool = False,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        record_duration: bool = True,
        fast_mode: bool = False,
    ) -> dict[str, Any]:
        """Execute one turn against a bound persistent session, standby, or new session.

        Returns ``{"fallback_single_shot": True, ...}`` cleanly if the CLI does not
        support persistent ``--input-format stream-json`` mode.
        """
        started = time.monotonic()
        clean_bin = (agy_bin or "").strip()
        clean_role = (role or "altoy").strip() or "altoy"
        clean_model = (cli_model or "").strip()
        clean_agy_conv = (agy_conv_id or "").strip()
        resolved_profiles = Path(profiles_dir)
        effective_timeout = self.turn_timeout if turn_timeout is None else max(0.1, float(turn_timeout))

        if cancel_event is not None and cancel_event.is_set():
            return {
                "ok": False,
                "cancelled": True,
                "timed_out": False,
                "fallback_single_shot": False,
                "pid": None,
                "reused": False,
                "claimed_standby": False,
                "agy_conversation_id": clean_agy_conv,
                "returncode": None,
                "duration_seconds": 0.0,
                "error": "Cancelled before start.",
                "stderr_lines": [],
            }

        if not self.persistent_enabled:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": False,
                "fallback_single_shot": True,
                "pid": None,
                "reused": False,
                "claimed_standby": False,
                "agy_conversation_id": clean_agy_conv,
                "returncode": None,
                "duration_seconds": 0.0,
                "error": "",
                "stderr_lines": [],
            }

        if not clean_bin:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": False,
                "fallback_single_shot": False,
                "pid": None,
                "reused": False,
                "claimed_standby": False,
                "agy_conversation_id": clean_agy_conv,
                "returncode": None,
                "duration_seconds": 0.0,
                "error": "agy CLI binary not found.",
                "stderr_lines": [],
            }

        for attempt in range(2):
            session, reused, claimed_standby, newly_spawned, acquire_res = self._acquire_session(
                conv_id=conv_id,
                agy_bin=clean_bin,
                role=clean_role,
                cli_model=clean_model,
                profiles_dir=resolved_profiles,
                agy_conv_id=clean_agy_conv,
                cancel_event=cancel_event,
                allow_reuse=(attempt == 0),
                allow_standby=(attempt == 0),
                fast_mode=fast_mode,
                on_phase=on_phase,
            )
            if acquire_res is not None:
                return acquire_res
            assert session is not None

            if on_phase is not None:
                if reused:
                    on_phase("generating", "⚡ Warm session active — generating reply…")
                elif claimed_standby:
                    on_phase("generating", "⚡ Pre-warmed session claimed — generating reply…")
                else:
                    on_phase("generating", "✨ Session ready — generating reply…")

            session.set_stderr_callback(on_stderr)
            payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"

            write_failed = False
            try:
                if session.proc.stdin is None:
                    write_failed = True
                else:
                    session.proc.stdin.write(payload)
                    session.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                write_failed = True

            if write_failed:
                stderr_snap = session.get_stderr_snapshot()
                prev_agy_conv = session.agy_conversation_id or clean_agy_conv
                self._remove_and_close_session(conv_id, session, terminate=True)
                if (reused or claimed_standby) and attempt == 0:
                    # Stale reused/standby session died right before write -> retry once fresh
                    clean_agy_conv = prev_agy_conv
                    continue
                return {
                    "ok": False,
                    "cancelled": False,
                    "timed_out": False,
                    "fallback_single_shot": True,
                    "pid": session.pid,
                    "reused": reused,
                    "claimed_standby": claimed_standby,
                    "agy_conversation_id": prev_agy_conv,
                    "returncode": session.proc.returncode,
                    "duration_seconds": round(time.monotonic() - started, 3),
                    "error": "",
                    "stderr_lines": stderr_snap,
                }

            return self._stream_turn(
                session=session,
                conv_id=conv_id,
                agy_bin=clean_bin,
                role=clean_role,
                cli_model=clean_model,
                profiles_dir=resolved_profiles,
                started=started,
                reused=reused,
                claimed_standby=claimed_standby,
                newly_spawned=newly_spawned,
                on_line=on_line,
                cancel_event=cancel_event,
                effective_timeout=effective_timeout,
                auto_rewarm=auto_rewarm,
                on_status=on_status,
                record_duration=record_duration,
                fast_mode=fast_mode,
            )

        return {
            "ok": False,
            "cancelled": False,
            "timed_out": False,
            "fallback_single_shot": True,
            "pid": None,
            "reused": False,
            "claimed_standby": False,
            "agy_conversation_id": clean_agy_conv,
            "returncode": None,
            "duration_seconds": round(time.monotonic() - started, 3),
            "error": "",
            "stderr_lines": [],
        }

    def _acquire_session(
        self,
        *,
        conv_id: str,
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        agy_conv_id: str,
        cancel_event: threading.Event | None,
        allow_reuse: bool,
        allow_standby: bool,
        fast_mode: bool = False,
        on_phase: Callable[[str, str], None] | None = None,
    ) -> tuple[_PersistentSession | None, bool, bool, bool, dict[str, Any] | None]:
        use_fast = bool(fast_mode and self.fast_home_base is not None)
        to_close: list[_PersistentSession] = []
        session: _PersistentSession | None = None
        reused = False
        claimed_standby = False
        newly_spawned = False
        should_wait_warmup = False

        with self._lock:
            if self._shutdown:
                return (
                    None,
                    False,
                    False,
                    False,
                    {
                        "ok": False,
                        "cancelled": True,
                        "timed_out": False,
                        "fallback_single_shot": False,
                        "pid": None,
                        "reused": False,
                        "claimed_standby": False,
                        "agy_conversation_id": agy_conv_id,
                        "returncode": None,
                        "duration_seconds": 0.0,
                        "error": "Session pool is shutting down.",
                        "stderr_lines": [],
                    },
                )

            # 1. Try existing alive session bound to this conversation
            existing = self._sessions.get(conv_id)
            if existing is not None:
                matches_target = (
                    existing.is_alive()
                    and existing.agy_bin == agy_bin
                    and existing.role == role
                    and existing.cli_model == cli_model
                    and existing.fast_mode == use_fast
                    and (
                        not agy_conv_id
                        or not existing.agy_conversation_id
                        or existing.agy_conversation_id == agy_conv_id
                    )
                )
                if allow_reuse and matches_target and not existing.busy:
                    existing.busy = True
                    existing.last_used_at = time.monotonic()
                    session = existing
                    reused = True
                elif not existing.busy:
                    self._sessions.pop(conv_id, None)
                    to_close.append(existing)

            # 2. Otherwise atomically claim a matching warm standby (when starting fresh)
            if session is None and allow_standby and not agy_conv_id:
                standby = self._standby
                if standby is not None:
                    if not standby.is_alive():
                        self._standby = None
                        to_close.append(standby)
                    elif (
                        standby.agy_bin == agy_bin
                        and standby.role == role
                        and standby.cli_model == cli_model
                        and standby.fast_mode == use_fast
                    ):
                        self._standby = None
                        to_close.extend(self._collect_evictions_locked(reserve_slots=1))
                        standby.conv_id = conv_id
                        standby.busy = True
                        standby.last_used_at = time.monotonic()
                        self._sessions[conv_id] = standby
                        session = standby
                        claimed_standby = True
                elif self._warming and self._warm_target == (role, cli_model, use_fast):
                    # Join already-running warmup instead of spawning a competing cold process!
                    should_wait_warmup = True
                elif self._warming and self._warmup_cancel is not None:
                    # Cancel mismatched background warmup so CPU focuses 100% on user's turn
                    self._warmup_cancel.set()

        for stale in to_close:
            stale.close(terminate=True)

        if session is not None:
            return session, reused, claimed_standby, False, None

        # 2b. Wait for an already-in-progress matching warmup and claim it cleanly
        if should_wait_warmup:
            if on_phase is not None:
                on_phase("warming", "🔥 Joining pre-warming fast session…")
            deadline = time.monotonic() + self.init_timeout
            while not self._warmup_done.is_set():
                if (cancel_event is not None and cancel_event.is_set()) or self._shutdown:
                    return (
                        None,
                        False,
                        False,
                        False,
                        {
                            "ok": False,
                            "cancelled": True,
                            "timed_out": False,
                            "fallback_single_shot": False,
                            "pid": None,
                            "reused": False,
                            "claimed_standby": False,
                            "agy_conversation_id": agy_conv_id,
                            "returncode": None,
                            "duration_seconds": 0.0,
                            "error": "Cancelled while waiting for session warmup.",
                            "stderr_lines": [],
                        },
                    )
                if time.monotonic() >= deadline:
                    break
                self._warmup_done.wait(timeout=0.05)

            to_close_after: list[_PersistentSession] = []
            with self._lock:
                standby = self._standby
                if (
                    standby is not None
                    and standby.is_alive()
                    and standby.agy_bin == agy_bin
                    and standby.role == role
                    and standby.cli_model == cli_model
                    and standby.fast_mode == use_fast
                ):
                    self._standby = None
                    to_close_after.extend(self._collect_evictions_locked(reserve_slots=1))
                    standby.conv_id = conv_id
                    standby.busy = True
                    standby.last_used_at = time.monotonic()
                    self._sessions[conv_id] = standby
                    session = standby
                    claimed_standby = True
            for stale in to_close_after:
                stale.close(terminate=True)
            if session is not None:
                return session, False, claimed_standby, False, None

        # 3. Spawn a fresh persistent session and wait for `init`
        if on_phase is not None:
            boot_msg = (
                "🔥 Starting fast AI session (~20s, first message only)…"
                if use_fast
                else "🛠 Starting full MCP agent session…"
            )
            on_phase("booting", boot_msg)

        with self._lock:
            evicted = self._collect_evictions_locked(reserve_slots=1)
        for stale in evicted:
            stale.close(terminate=True)

        try:
            new_sess = self._spawn_session(
                agy_bin=agy_bin,
                role=role,
                cli_model=cli_model,
                profiles_dir=profiles_dir,
                agy_conv_id=agy_conv_id,
                conv_id=conv_id,
                fast_mode=use_fast,
            )
        except OSError as exc:
            return (
                None,
                False,
                False,
                False,
                {
                    "ok": False,
                    "cancelled": False,
                    "timed_out": False,
                    "fallback_single_shot": False,
                    "pid": None,
                    "reused": False,
                    "claimed_standby": False,
                    "agy_conversation_id": agy_conv_id,
                    "returncode": None,
                    "duration_seconds": 0.0,
                    "error": redact_secrets(f"Failed to start agy: {exc}"),
                    "stderr_lines": [],
                },
            )

        ok_init, reason, _learned = new_sess.wait_for_init(
            timeout=self.init_timeout,
            cancel_event=cancel_event,
            shutdown_event=self._shutdown_event,
        )
        if not ok_init:
            stderr_snap = new_sess.get_stderr_snapshot()
            rc = new_sess.proc.returncode
            new_sess.close(terminate=True)
            if reason == "cancelled":
                return (
                    None,
                    False,
                    False,
                    False,
                    {
                        "ok": False,
                        "cancelled": True,
                        "timed_out": False,
                        "fallback_single_shot": False,
                        "pid": new_sess.pid,
                        "reused": False,
                        "claimed_standby": False,
                        "agy_conversation_id": agy_conv_id,
                        "returncode": rc,
                        "duration_seconds": 0.0,
                        "error": "Cancelled during session initialization.",
                        "stderr_lines": stderr_snap,
                    },
                )
            if reason == "timeout":
                return (
                    None,
                    False,
                    False,
                    False,
                    {
                        "ok": False,
                        "cancelled": False,
                        "timed_out": True,
                        "fallback_single_shot": False,
                        "pid": new_sess.pid,
                        "reused": False,
                        "claimed_standby": False,
                        "agy_conversation_id": agy_conv_id,
                        "returncode": rc,
                        "duration_seconds": round(self.init_timeout, 3),
                        "error": f"Timed out waiting for agy session init ({int(self.init_timeout)}s).",
                        "stderr_lines": stderr_snap,
                    },
                )
            with self._lock:
                if not self._sessions and self._standby is None:
                    self._state = "fallback"
            return (
                None,
                False,
                False,
                False,
                {
                    "ok": False,
                    "cancelled": False,
                    "timed_out": False,
                    "fallback_single_shot": True,
                    "pid": new_sess.pid,
                    "reused": False,
                    "claimed_standby": False,
                    "agy_conversation_id": agy_conv_id,
                    "returncode": rc,
                    "duration_seconds": 0.0,
                    "error": "",
                    "stderr_lines": stderr_snap,
                },
            )

        with self._lock:
            if self._shutdown:
                new_sess.close(terminate=True)
                return (
                    None,
                    False,
                    False,
                    False,
                    {
                        "ok": False,
                        "cancelled": True,
                        "timed_out": False,
                        "fallback_single_shot": False,
                        "pid": new_sess.pid,
                        "reused": False,
                        "claimed_standby": False,
                        "agy_conversation_id": agy_conv_id,
                        "returncode": None,
                        "duration_seconds": 0.0,
                        "error": "Session pool is shutting down.",
                        "stderr_lines": [],
                    },
                )
            new_sess.busy = True
            new_sess.last_used_at = time.monotonic()
            self._sessions[conv_id] = new_sess
            self._state = "ready"
            newly_spawned = True

        return new_sess, False, False, newly_spawned, None

    def _stream_turn(
        self,
        *,
        session: _PersistentSession,
        conv_id: str,
        agy_bin: str,
        role: str,
        cli_model: str,
        profiles_dir: Path,
        started: float,
        reused: bool,
        claimed_standby: bool,
        newly_spawned: bool,
        on_line: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
        effective_timeout: float,
        auto_rewarm: bool,
        on_status: Callable[[dict[str, Any]], None] | None,
        record_duration: bool = True,
        fast_mode: bool = False,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + effective_timeout
        cancelled = False
        timed_out = False
        saw_result = False
        saw_any_line = False
        result_error = ""
        learned_agy_conv = session.agy_conversation_id

        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    break

                try:
                    raw_line = session._stdout_queue.get(timeout=min(0.05, remaining))
                except queue.Empty:
                    if self._shutdown:
                        cancelled = True
                        break
                    continue

                if raw_line is None:
                    break

                saw_any_line = True
                parsed = parse_stream_json_line(raw_line)
                if parsed.get("conversation_id"):
                    learned_agy_conv = str(parsed["conversation_id"])
                    session.agy_conversation_id = learned_agy_conv

                if on_line is not None:
                    on_line(raw_line)

                if parsed.get("kind") == "result":
                    saw_result = True
                    if parsed.get("is_error"):
                        result_error = redact_secrets(str(parsed.get("error") or "AI turn failed."))
                    break
        finally:
            session.set_stderr_callback(None)

        duration_s = round(time.monotonic() - started, 3)
        stderr_snap = session.get_stderr_snapshot()
        returncode: int | None = session.proc.poll()

        if cancelled or timed_out or not session.is_alive():
            self._remove_and_close_session(conv_id, session, terminate=True)
            returncode = session.proc.returncode
        else:
            evicted: list[_PersistentSession] = []
            with self._lock:
                session.busy = False
                session.last_used_at = time.monotonic()
                evicted = self._collect_evictions_locked(reserve_slots=0)
            for stale in evicted:
                stale.close(terminate=True)

        if record_duration:
            self.record_turn_duration(duration_s)

        if claimed_standby and auto_rewarm and not self._shutdown and not cancelled:
            self.warmup_async(
                agy_bin,
                role,
                cli_model,
                profiles_dir,
                on_status=on_status,
                fast_mode=fast_mode,
            )

        if cancelled:
            return {
                "ok": False,
                "cancelled": True,
                "timed_out": False,
                "fallback_single_shot": False,
                "pid": session.pid,
                "reused": reused,
                "claimed_standby": claimed_standby,
                "agy_conversation_id": learned_agy_conv,
                "returncode": returncode,
                "duration_seconds": duration_s,
                "error": "AI turn cancelled.",
                "stderr_lines": stderr_snap,
            }

        if timed_out:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": True,
                "fallback_single_shot": False,
                "pid": session.pid,
                "reused": reused,
                "claimed_standby": claimed_standby,
                "agy_conversation_id": learned_agy_conv,
                "returncode": returncode,
                "duration_seconds": duration_s,
                "error": f"AI turn timed out after {int(effective_timeout)}s.",
                "stderr_lines": stderr_snap,
            }

        # Handle sudden EOF before any turn output on a fresh session that rejected stream-json
        if (not saw_any_line) and newly_spawned and returncode not in (0, None):
            stderr_joined = "\n".join(stderr_snap).lower()
            if "input-format" in stderr_joined or "unknown flag" in stderr_joined:
                return {
                    "ok": False,
                    "cancelled": False,
                    "timed_out": False,
                    "fallback_single_shot": True,
                    "pid": session.pid,
                    "reused": reused,
                    "claimed_standby": claimed_standby,
                    "agy_conversation_id": learned_agy_conv,
                    "returncode": returncode,
                    "duration_seconds": duration_s,
                    "error": "",
                    "stderr_lines": stderr_snap,
                }

        ok = saw_result and not result_error
        err = result_error
        if not ok and not err:
            if returncode not in (0, None):
                err = redact_secrets(
                    "\n".join(stderr_snap).strip() or f"agy exited with code {returncode}."
                )
            elif not saw_result:
                err = redact_secrets(
                    "\n".join(stderr_snap).strip() or "agy session ended before returning a result."
                )

        return {
            "ok": ok,
            "cancelled": False,
            "timed_out": False,
            "fallback_single_shot": False,
            "pid": session.pid,
            "reused": reused,
            "claimed_standby": claimed_standby,
            "agy_conversation_id": learned_agy_conv,
            "returncode": returncode,
            "duration_seconds": duration_s,
            "error": err,
            "stderr_lines": stderr_snap,
        }

    def _remove_and_close_session(
        self,
        conv_id: str,
        session: _PersistentSession,
        *,
        terminate: bool = True,
    ) -> None:
        with self._lock:
            if self._sessions.get(conv_id) is session:
                self._sessions.pop(conv_id, None)
        session.close(terminate=terminate)

    def cancel_conversation(self, conv_id: str) -> bool:
        """Terminate and evict the persistent session bound to `conv_id`, if present."""
        with self._lock:
            session = self._sessions.pop(conv_id, None)
        if session is None:
            return False
        session.close(terminate=True)
        return True

    # ------------------------------------------------------------------
    # Idle Reaping & Shutdown
    # ------------------------------------------------------------------

    def reap_idle(self) -> int:
        """Close dead sessions and any idle sessions older than `idle_ttl`."""
        now = time.monotonic()
        to_close: list[_PersistentSession] = []
        with self._lock:
            if self._standby is not None and not self._standby.is_alive():
                to_close.append(self._standby)
                self._standby = None

            for cid, sess in list(self._sessions.items()):
                if not sess.is_alive():
                    to_close.append(self._sessions.pop(cid))
                elif not sess.busy and (now - sess.last_used_at) >= self.idle_ttl:
                    to_close.append(self._sessions.pop(cid))

        for sess in to_close:
            sess.close(terminate=True)
        return len(to_close)

    def shutdown(self) -> None:
        """Terminate all active and standby persistent sessions and close all pipes cleanly."""
        with self._lock:
            self._shutdown = True
            self._shutdown_event.set()
            if self._warmup_cancel is not None:
                self._warmup_cancel.set()
            self._warming = False
            self._warmup_gen += 1
            self._state = "stopped"
            sessions = list(self._sessions.values())
            self._sessions.clear()
            standby = self._standby
            self._standby = None
            warmup_threads = list(self._warmup_threads)
            self._warmup_threads.clear()

        if standby is not None:
            standby.close(terminate=True)
        for sess in sessions:
            sess.close(terminate=True)

        for thread in warmup_threads:
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=2.0)

        # Final sweep in case a warmup thread finished right before shutdown
        with self._lock:
            leftover_standby = self._standby
            self._standby = None
            leftovers = list(self._sessions.values())
            self._sessions.clear()
        if leftover_standby is not None:
            leftover_standby.close(terminate=True)
        for sess in leftovers:
            sess.close(terminate=True)
