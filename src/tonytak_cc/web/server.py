"""Local aiohttp + WebSocket desktop backend for tonytak Control Center."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hmac
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from aiohttp import WSMsgType, web

from tonytak_cc import __version__
from tonytak_cc.core.accounts import (
    load_accounts_report,
    merge_single_account,
    run_check_accounts,
)
from tonytak_cc.core.automations import (
    AutomationScheduler,
    AutomationStore,
    send_desktop_notification,
)
from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.chrome_discovery import (
    discover_chrome_profiles,
    link_role_profile,
    open_url_in_chrome,
    unlink_role_profile,
)
from tonytak_cc.core.cloud_portal import CloudPortalManager
from tonytak_cc.core.config import (
    detect_agy_bin,
    detect_chrome_bin,
    detect_group_bin,
    load_settings,
    settings_from_dict,
    settings_to_dict,
)
from tonytak_cc.core.dependency_doctor import install_dependency, scan_dependencies
from tonytak_cc.core.git_worktree import browse_directories
from tonytak_cc.core.interfaces import (
    ALLOWED_EFFORTS,
    CANONICAL_MODELS,
    EFFORT_HINTS,
    SQUAD_CHANNELS,
    SQUADS,
    AccountRecord,
    AppSettings,
    ChromeProfile,
    redact_secrets,
    resolve_agy_model_arg,
)
from tonytak_cc.core.mcp_bridge import (
    delete_mcp_server,
    get_bridge_status,
    inspect_mcp_config,
    save_rule_file,
    toggle_mcp_server,
    upsert_mcp_server,
)
from tonytak_cc.core.models_store import (
    load_models_dict,
    remove_role_from_models_conf,
    save_models_conf,
)
from tonytak_cc.core.orchestrator import (
    _terminate_process_group,
    build_role_env,
    read_worker_status,
    run_agy_login,
)
from tonytak_cc.core.remote_control import RemoteControlManager
from tonytak_cc.core.safety_guard import SafetyGuard
from tonytak_cc.core.session_pool import PersistentAgySessionPool, prepare_fast_chat_home
from tonytak_cc.core.smart_router import (
    compute_adaptive_concurrency,
    is_quota_or_rate_limit_error,
    pick_best_account,
    sample_host_resources,
)
from tonytak_cc.core.token_tracker import TokenTracker, parse_stream_json_line
from tonytak_cc.core.voice_stt import transcribe_audio_file
from tonytak_cc.core.worker_queue import SequentialWorkerQueue, clamp_worker_concurrency

SESSION_COOKIE = "tcc_session"
SESSION_HEADER = "X-TCC-Token"


def _resolve_default_static_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "tonytak_cc" / "web" / "static"
        if bundled.is_dir():
            return bundled
    return Path(__file__).resolve().parent / "static"


DEFAULT_STATIC_DIR = _resolve_default_static_dir()
_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost"})
_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_VALID_EXEC_POLICIES = frozenset({"confirm", "auto", "ask", "plan", "readonly"})
_ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_HOST_ROLE_NAMES = frozenset({"altoy", "host"})
_RESERVED_ROLE_NAMES = frozenset(
    {
        "archive",
        "__pycache__",
        "shared",
        "team-mcp",
        "chat-hub",
        "gemini-omni-venv",
        "media-venv",
        "moviepy-venv",
    }
)
_SINGLE_SHOT_TURN_TIMEOUT = 240.0
_MAX_RULES_BYTES = 24_576
_MAX_TASK_LOG_LINES = 200
_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https:; "
    "connect-src 'self' ws://127.0.0.1:* ws://localhost:*; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)
_STATIC_PREFIXES = ("/css/", "/js/", "/assets/")
_SERVER_KEY: web.AppKey[WebServer] = web.AppKey("tcc_server")
_DEFAULT_UI_PREFS: dict[str, Any] = {
    "chat_width": 820,
    "font_size": 14,
    "execution_policy": "auto",
    "show_landing": True,
    "fast_chat_mode": True,
    "max_concurrent_workers": 1,
    "ui_lang": "en",
    "adaptive_concurrency": False,
    "auto_failover": True,
    "desktop_notifications": True,
    "sound_notifications": False,
}
_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
_MAX_VOICE_BYTES = 15 * 1024 * 1024
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"})
_AUDIO_EXTS = frozenset({".webm", ".ogg", ".wav", ".mp3", ".m4a", ".opus"})
_SAFE_UPLOAD_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _parse_bool_pref(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    if isinstance(val, (int, float)):
        return bool(val)
    return default


def _default_ui_prefs() -> dict[str, Any]:
    return dict(_DEFAULT_UI_PREFS)


def _clean_ui_prefs(raw: dict[str, Any] | None) -> dict[str, Any]:
    prefs = _default_ui_prefs()
    if not isinstance(raw, dict):
        return prefs
    if "chat_width" in raw:
        try:
            prefs["chat_width"] = max(560, min(1400, int(raw["chat_width"])))
        except (TypeError, ValueError):
            pass
    if "font_size" in raw:
        try:
            prefs["font_size"] = max(11, min(20, int(raw["font_size"])))
        except (TypeError, ValueError):
            pass
    if "execution_policy" in raw:
        pol = str(raw["execution_policy"] or "").strip().lower()
        if pol in _VALID_EXEC_POLICIES:
            prefs["execution_policy"] = pol
    if "show_landing" in raw:
        prefs["show_landing"] = _parse_bool_pref(raw["show_landing"], True)
    if "fast_chat_mode" in raw:
        prefs["fast_chat_mode"] = _parse_bool_pref(raw["fast_chat_mode"], True)
    if "max_concurrent_workers" in raw:
        prefs["max_concurrent_workers"] = clamp_worker_concurrency(raw["max_concurrent_workers"], default=1)
    if "ui_lang" in raw:
        lang = str(raw["ui_lang"] or "en").strip().lower()
        if lang in ("en", "ar"):
            prefs["ui_lang"] = lang
    if "adaptive_concurrency" in raw:
        prefs["adaptive_concurrency"] = _parse_bool_pref(raw["adaptive_concurrency"], False)
    if "auto_failover" in raw:
        prefs["auto_failover"] = _parse_bool_pref(raw["auto_failover"], True)
    if "desktop_notifications" in raw:
        prefs["desktop_notifications"] = _parse_bool_pref(raw["desktop_notifications"], True)
    if "sound_notifications" in raw:
        prefs["sound_notifications"] = _parse_bool_pref(raw["sound_notifications"], False)
    return prefs


def _validate_role_param(role: str, *, allow_host: bool = False) -> tuple[bool, str]:
    raw = str(role or "")
    if not raw or raw != raw.strip() or _CTRL_CHARS_RE.search(raw):
        return False, "Invalid role name."
    clean = raw.strip()
    if "/" in clean or "\\" in clean or ".." in clean or " " in clean:
        return False, "Role name cannot contain paths, '..' or spaces."
    if not _ROLE_NAME_RE.fullmatch(clean):
        return False, "Role name must start with a letter or digit and contain only letters, digits, '_' or '-'."
    low = clean.lower()
    if not allow_host and low in _HOST_ROLE_NAMES:
        return False, f"Cannot add or remove host account '{clean}'."
    if low in _RESERVED_ROLE_NAMES:
        return False, f"Role name '{clean}' is reserved."
    return True, clean


def _is_valid_chrome_profile_dir(name: str) -> bool:
    clean = (name or "").strip()
    if not clean or clean in (".", ".."):
        return False
    if "/" in clean or "\\" in clean or ".." in clean or _CTRL_CHARS_RE.search(clean):
        return False
    return True


def _stat_sig(path: Path) -> tuple[bool, int, int]:
    try:
        st = path.stat()
        return True, st.st_mtime_ns, st.st_size
    except OSError:
        return False, 0, 0


def _dir_mtime_sig(path: Path) -> tuple[bool, int]:
    try:
        st = path.stat()
        return True, st.st_mtime_ns
    except OSError:
        return False, 0


def _read_raw_settings_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def _write_settings_atomic(settings: AppSettings, ui_prefs: dict[str, Any], target: Path) -> Path:
    """Atomically save AppSettings + extra UI preferences with 0o600 permissions."""
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = settings_to_dict(settings)
    payload.update(_clean_ui_prefs(ui_prefs))
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def _parse_host_header(host_header: str) -> tuple[str, int | None]:
    raw = (host_header or "").strip().lower()
    if not raw or any(ch in raw for ch in ("/", "\\", "@", " ")):
        return "", None
    parsed = urlparse(f"http://{raw}")
    hostname = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError:
        return "", None
    return hostname, port


def _get_bound_port(request: web.Request) -> int | None:
    transport = request.transport
    if transport is None:
        return None
    sockname = transport.get_extra_info("sockname")
    if isinstance(sockname, tuple) and len(sockname) >= 2 and isinstance(sockname[1], int):
        return sockname[1]
    return None


def _is_valid_host(request: web.Request) -> bool:
    host_hdr = request.headers.get("Host", "")
    hostname, port = _parse_host_header(host_hdr)
    if hostname not in _ALLOWED_HOSTS:
        return False
    bound_port = _get_bound_port(request)
    if bound_port is not None and bound_port != 0:
        effective_port = port if port is not None else 80
        if effective_port != bound_port:
            return False
    return True


def _is_valid_origin(request: web.Request) -> bool:
    origin = request.headers.get("Origin")
    if origin is None or origin == "":
        return True
    if origin.strip().lower() == "null":
        return False
    parsed = urlparse(origin.strip())
    if parsed.scheme.lower() != "http":
        return False
    hostname = (parsed.hostname or "").lower()
    if hostname not in _ALLOWED_HOSTS:
        return False
    try:
        origin_port = parsed.port
    except ValueError:
        return False
    bound_port = _get_bound_port(request)
    if bound_port is not None and bound_port != 0:
        effective_origin_port = origin_port if origin_port is not None else 80
        if effective_origin_port != bound_port:
            return False
    return True


def _extract_model_arg(
    model: str,
    effort: str,
    available_models: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Resolve valid `agy --model` argument and effective effort (never passing invalid `--effort`)."""
    return resolve_agy_model_arg(model, effort, available_models=available_models)


def _safe_json_error(message: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": redact_secrets(message)}, status=status)


def _apply_security_headers(resp: web.StreamResponse, *, html: bool = False) -> None:
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if html:
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Content-Security-Policy"] = _CSP_HEADER


class WebServer:
    """Local 127.0.0.1 aiohttp + WebSocket server wrapping tonytak_cc.core."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        settings_path: Path | None = None,
        session_token: str | None = None,
        static_dir: Path | None = None,
        enable_background_poll: bool = True,
        enable_warmup: bool = False,
        enable_persistent_sessions: bool = True,
    ) -> None:
        self.settings_path = (
            Path(settings_path).expanduser()
            if settings_path is not None
            else (settings.settings_file_path if settings is not None else load_settings().settings_file_path)
        )
        raw_cfg = _read_raw_settings_file(self.settings_path)
        self.settings = settings if settings is not None else (
            settings_from_dict(raw_cfg) if raw_cfg else load_settings(self.settings_path)
        )
        self.ui_prefs = _clean_ui_prefs(raw_cfg)
        self.session_token = session_token or secrets.token_urlsafe(32)
        self.static_dir = Path(static_dir).resolve() if static_dir is not None else DEFAULT_STATIC_DIR.resolve()
        self.enable_background_poll = bool(enable_background_poll)
        self.enable_warmup = bool(enable_warmup)
        self.enable_persistent_sessions = bool(enable_persistent_sessions)

        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.token_tracker = TokenTracker(self.settings.data_dir / "studio_history.db")
        group_path = Path(self.settings.group_bin) if self.settings.group_bin else None
        self.chat_bus = ChatBus(
            db_path=self.settings.chat_db_path,
            legacy_log_path=self.settings.group_chat_log_path,
            legacy_lock_path=self.settings.group_lock_path,
            group_bin=group_path,
        )
        self.session_pool = PersistentAgySessionPool(
            persistent_enabled=self.enable_persistent_sessions,
            fast_home_base=self.settings.data_dir / "fast-homes",
            auto_approve=(self.ui_prefs.get("execution_policy", "auto") == "auto"),
            settings_path=self.settings_path,
            session_token=self.session_token,
        )
        self.worker_queue = SequentialWorkerQueue(
            db_path=self.settings.data_dir / "worker_orchestrator.db",
            profiles_dir=self.settings.profiles_dir,
            data_dir=self.settings.data_dir,
            agy_bin=self.settings.agy_bin,
            models_conf_path=self.settings.models_conf_path,
            accounts_report_path=self.settings.accounts_report_path,
            lock_path=self.settings.worker_lock_path,
            meta_path=self.settings.worker_meta_path,
            chat_bus=self.chat_bus,
            on_event=self._emit_from_thread,
            max_concurrent=int(self.ui_prefs.get("max_concurrent_workers", 1)),
            adaptive_concurrency=bool(self.ui_prefs.get("adaptive_concurrency", False)),
            auto_failover=bool(self.ui_prefs.get("auto_failover", True)),
            desktop_notifications=(
                bool(self.ui_prefs.get("desktop_notifications", True)) and self.enable_background_poll
            ),
            worktrees_dir=self.settings.data_dir / "worktrees",
        )
        self.uploads_dir = self.settings.data_dir / "uploads"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.automation_store = AutomationStore(self.settings.data_dir / "automations.db")
        self.automation_scheduler = AutomationScheduler(
            self.automation_store,
            on_trigger=self._execute_automation_sync,
            poll_interval=20.0,
        )
        self.cloud_portal = CloudPortalManager(
            self.settings.config_dir,
            portal_url=str(raw_cfg.get("portal_url") or ""),
            firebase_api_key=str(raw_cfg.get("firebase_api_key") or ""),
            firebase_project_id=str(raw_cfg.get("firebase_project_id") or ""),
        )
        self.safety_guard = SafetyGuard(self.settings.data_dir)
        self.remote_control = RemoteControlManager(
            self.settings.config_dir,
            on_status_change=lambda st: self._emit_from_thread("remote_status", st),
            get_fixed_tunnel=self.cloud_portal.get_fixed_tunnel,
            get_screen_limits=self.cloud_portal.get_screen_limits,
            chat_bridge={
                "get_status": self._remote_bridge_status,
                "list_conversations": lambda: self.token_tracker.list_conversations(include_archived=False)[:40],
                "create_conversation": lambda title: self.token_tracker.create_conversation(
                    title=title or "Mobile Chat",
                    role="altoy",
                    model=self.settings.default_ai_model,
                    effort=self.settings.default_ai_effort,
                ),
                "get_conversation": self._get_conversation_with_messages_sync,
                "send_chat": self._remote_bridge_send_chat,
                "stop_chat": self._cancel_active_turn,
                "upload_file": self._handle_upload_file,
                "transcribe_voice": self._handle_voice_transcribe,
            },
        )
        self._last_cloud_sync_ts: float = 0.0
        self._poll_tick = 0

        self._loop: asyncio.AbstractEventLoop | None = None
        self._ws_clients: set[web.WebSocketResponse] = set()
        self._poll_task: asyncio.Task[None] | None = None
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self.bound_port: int = 0
        self.shutdown_event = asyncio.Event()
        self._shutdown_requested = False

        self._cache_lock = threading.Lock()
        self._accounts_cache_key: tuple[Any, ...] | None = None
        self._accounts_cache_ts: float = 0.0
        self._accounts_cache_val: tuple[dict[str, Any], list[AccountRecord], list[ChromeProfile]] | None = None
        self._cache_hits: int = 0
        self._cache_misses: int = 0
        self._cache_max_age: float = 5.0

        self._state_lock = threading.RLock()
        self._active_turns: dict[str, dict[str, Any]] = {}
        self._active_subagent_procs: dict[str, subprocess.Popen[str]] = {}
        self._refresh_cancel: threading.Event | None = None
        self._login_cancel: threading.Event | None = None
        self._tasks: dict[str, dict[str, Any]] = {}
        self._last_worker_payload: dict[str, Any] | None = None
        existing_msgs = self.chat_bus.query(channel="all", limit=1)
        self._last_bus_id: int = existing_msgs[-1].id if existing_msgs else 0

        self.app = self._build_app()

    # ------------------------------------------------------------------
    # Lifecycle & URL helpers
    # ------------------------------------------------------------------

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.bound_port}"

    @property
    def launch_url(self) -> str:
        return f"{self.base_url}/?token={self.session_token}"

    async def start(self, port: int = 0) -> int:
        """Bind strictly to 127.0.0.1 and start serving HTTP + WebSocket."""
        self._loop = asyncio.get_running_loop()
        self._runner = web.AppRunner(self.app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, host="127.0.0.1", port=int(port))
        await self._site.start()
        sockets = getattr(self._site._server, "sockets", None) or []
        if sockets:
            self.bound_port = int(sockets[0].getsockname()[1])
        else:
            self.bound_port = int(port)
        self.session_pool.configure_context(
            auto_approve=(self.ui_prefs.get("execution_policy", "auto") == "auto"),
            settings_path=self.settings_path,
            web_base_url=self.base_url,
            session_token=self.session_token,
        )
        if self.enable_background_poll and self.remote_control.should_auto_resume():
            asyncio.create_task(self._auto_resume_remote_control())
        return self.bound_port

    async def _auto_resume_remote_control(self) -> None:
        """Automatically restart Remote Control on startup if the user left it enabled."""
        try:
            st = await self.remote_control.enable(start_tunnel=False)
            await self._broadcast("remote_status", st)
        except Exception:
            pass

    async def shutdown(self) -> None:
        """Cancel background work, close WebSockets, and close SQLite stores cleanly."""
        if self._poll_task is not None and not self._poll_task.done():
            self._poll_task.cancel()
            try:
                await self._poll_task
            except (asyncio.CancelledError, Exception):
                pass
            self._poll_task = None

        with self._state_lock:
            if self._refresh_cancel is not None:
                self._refresh_cancel.set()
            if self._login_cancel is not None:
                self._login_cancel.set()
            turn_entries = list(self._active_turns.values())
            agent_procs = list(self._active_subagent_procs.values())

        for entry in turn_entries:
            ev = entry.get("cancel_event")
            if isinstance(ev, threading.Event):
                ev.set()
            proc = entry.get("proc")
            if proc is not None:
                await asyncio.to_thread(_terminate_process_group, proc)
        for proc in agent_procs:
            await asyncio.to_thread(_terminate_process_group, proc)

        await self.remote_control.shutdown()
        await asyncio.to_thread(self.automation_scheduler.shutdown)
        await asyncio.to_thread(self.worker_queue.shutdown)
        await asyncio.to_thread(self.session_pool.shutdown)

        for ws in list(self._ws_clients):
            try:
                await ws.close()
            except Exception:
                pass
        self._ws_clients.clear()

        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None

        self.chat_bus.close()
        self.token_tracker.close()

    # ------------------------------------------------------------------
    # App & Middleware
    # ------------------------------------------------------------------

    def _build_app(self) -> web.Application:
        app = web.Application(
            middlewares=[self._security_middleware],
            client_max_size=16 * 1024 * 1024,
        )
        app[_SERVER_KEY] = self
        app.on_startup.append(self._on_startup)
        app.on_cleanup.append(self._on_cleanup)

        app.router.add_get("/", self._handle_index)
        app.router.add_get("/pair", self._handle_google_pair_page)
        app.router.add_get("/ws", self._handle_ws)

        # Static assets
        app.router.add_get("/css/{filename:.+}", self._handle_static_factory("css"))
        app.router.add_get("/js/{filename:.+}", self._handle_static_factory("js"))
        app.router.add_get("/assets/{filename:.+}", self._handle_static_factory("assets"))

        # REST API
        app.router.add_get("/api/health", self._handle_health)
        app.router.add_get("/api/system/resources", self._handle_system_resources)
        app.router.add_get("/api/doctor/scan", self._handle_doctor_scan)
        app.router.add_post("/api/doctor/install", self._handle_doctor_install)
        app.router.add_get("/api/accounts/pick-best", self._handle_pick_best_account)
        app.router.add_get("/api/workspaces/browse", self._handle_workspaces_browse)
        app.router.add_post("/api/uploads", self._handle_upload_file)
        app.router.add_get("/api/uploads/{name}", self._handle_get_upload)
        app.router.add_post("/api/voice/transcribe", self._handle_voice_transcribe)

        # Auth Gate, Profile, Cloud Portal & Admin Portal
        app.router.add_get("/api/auth/status", self._handle_auth_status)
        app.router.add_post("/api/auth/login", self._handle_auth_login)
        app.router.add_post("/api/auth/signup", self._handle_auth_signup)
        app.router.add_post("/api/auth/google-pair/start", self._handle_auth_google_pair_start)
        app.router.add_post("/api/auth/pair-complete", self._handle_auth_pair_complete)
        app.router.add_post("/api/auth/reset-password", self._handle_auth_reset_password)
        app.router.add_post("/api/auth/accept-terms", self._handle_auth_accept_terms)
        app.router.add_post("/api/auth/logout", self._handle_auth_logout)
        app.router.add_patch("/api/profile", self._handle_profile_update)
        app.router.add_post("/api/profile/sync", self._handle_profile_sync)
        app.router.add_post("/api/profile/redeem-coupon", self._handle_profile_redeem_coupon)
        app.router.add_post("/api/profile/payment-request", self._handle_profile_payment_request)
        app.router.add_get("/api/admin/overview", self._handle_admin_overview)

        # Opt-in Remote Control Gateway (/remote-control)
        app.router.add_get("/api/remote/status", self._handle_remote_status)
        app.router.add_post("/api/remote/enable", self._handle_remote_enable)
        app.router.add_post("/api/remote/disable", self._handle_remote_disable)
        app.router.add_post("/api/remote/rotate-link", self._handle_remote_rotate_link)
        app.router.add_post("/api/remote/password", self._handle_remote_password)
        app.router.add_post("/api/remote/logout-all", self._handle_remote_logout_all)
        app.router.add_put("/api/remote/config", self._handle_remote_config)
        app.router.add_post("/api/server/warmup", self._handle_server_warmup)
        app.router.add_get("/api/bootstrap", self._handle_bootstrap)
        app.router.add_get("/api/search", self._handle_global_search)
        app.router.add_get("/api/conversations", self._handle_list_conversations)
        app.router.add_post("/api/conversations", self._handle_create_conversation)
        app.router.add_get("/api/conversations/{id}", self._handle_get_conversation)
        app.router.add_patch("/api/conversations/{id}", self._handle_update_conversation)
        app.router.add_delete("/api/conversations/{id}", self._handle_delete_conversation)
        app.router.add_post("/api/conversations/{id}/messages", self._handle_send_message)
        app.router.add_post("/api/conversations/{id}/messages/{msg_id}/edit", self._handle_edit_message)
        app.router.add_post("/api/conversations/{id}/branch", self._handle_branch_conversation)
        app.router.add_get("/api/conversations/{id}/export", self._handle_export_conversation)
        app.router.add_post("/api/conversations/{id}/cancel", self._handle_cancel_turn)

        app.router.add_get("/api/subagents", self._handle_list_subagents)
        app.router.add_post("/api/subagents/{id}/stop", self._handle_stop_subagent)
        app.router.add_get("/api/workers/queue", self._handle_workers_queue)
        app.router.add_post("/api/workers/concurrency", self._handle_workers_concurrency)
        app.router.add_post("/api/workers/enqueue", self._handle_workers_enqueue)
        app.router.add_post("/api/workers/{id}/stop", self._handle_workers_stop)
        app.router.add_post("/api/workers/{id}/retry", self._handle_workers_retry)
        app.router.add_get("/api/workers/{id}/diff", self._handle_workers_diff)
        app.router.add_post("/api/workers/{id}/merge", self._handle_workers_merge)
        app.router.add_post("/api/workers/{id}/discard", self._handle_workers_discard)
        app.router.add_get("/api/workers/memory", self._handle_workers_memory)
        app.router.add_put("/api/workers/memory/{role}", self._handle_workers_memory_update)
        app.router.add_post("/api/workers/memory/transfer", self._handle_workers_memory_transfer)
        app.router.add_delete("/api/workers/memory/{role}", self._handle_workers_memory_clear)
        app.router.add_get("/api/playbooks", self._handle_get_playbooks)
        app.router.add_post("/api/playbooks/{id}/run", self._handle_run_playbook)
        app.router.add_get("/api/automations", self._handle_list_automations)
        app.router.add_post("/api/automations", self._handle_create_automation)
        app.router.add_patch("/api/automations/{id}", self._handle_update_automation)
        app.router.add_delete("/api/automations/{id}", self._handle_delete_automation)
        app.router.add_post("/api/automations/{id}/run", self._handle_run_automation)
        app.router.add_get("/api/tasks", self._handle_list_tasks)
        app.router.add_get("/api/tokens/summary", self._handle_tokens_summary)
        app.router.add_get("/api/tokens/analytics", self._handle_tokens_analytics)

        app.router.add_get("/api/accounts", self._handle_get_accounts)
        app.router.add_post("/api/accounts/add", self._handle_add_account)
        app.router.add_delete("/api/accounts/{role}", self._handle_delete_account)
        app.router.add_post("/api/accounts/refresh", self._handle_refresh_accounts)
        app.router.add_post("/api/accounts/refresh/cancel", self._handle_cancel_refresh)
        app.router.add_get("/api/chrome/profiles", self._handle_chrome_profiles)
        app.router.add_post("/api/accounts/link", self._handle_link_account)
        app.router.add_post("/api/accounts/verify-open", self._handle_verify_open)
        app.router.add_post("/api/accounts/retry-login", self._handle_retry_login)
        app.router.add_post("/api/accounts/login/cancel", self._handle_cancel_login)
        app.router.add_post("/api/accounts/unlink", self._handle_unlink_account)

        app.router.add_get("/api/models", self._handle_get_models)
        app.router.add_put("/api/models", self._handle_put_models)

        app.router.add_get("/api/team/channels", self._handle_team_channels)
        app.router.add_get("/api/team/messages", self._handle_get_team_messages)
        app.router.add_post("/api/team/messages", self._handle_post_team_message)

        app.router.add_get("/api/settings", self._handle_get_settings)
        app.router.add_put("/api/settings", self._handle_put_settings)
        app.router.add_get("/api/settings/export", self._handle_export_settings)
        app.router.add_post("/api/settings/import", self._handle_import_settings)
        app.router.add_post("/api/settings/auto-detect", self._handle_auto_detect)

        app.router.add_get("/api/mcp-and-rules", self._handle_mcp_and_rules)
        app.router.add_post("/api/mcp/servers/toggle", self._handle_mcp_toggle)
        app.router.add_post("/api/mcp/servers/upsert", self._handle_mcp_upsert)
        app.router.add_delete("/api/mcp/servers/{name}", self._handle_mcp_delete)
        app.router.add_put("/api/rules/file", self._handle_save_rule_file)
        app.router.add_post("/api/files/open", self._handle_open_file)
        app.router.add_post("/api/shutdown", self._handle_shutdown)
        return app

    async def _on_startup(self, app: web.Application) -> None:
        if self._loop is None:
            self._loop = asyncio.get_running_loop()
        if self.enable_background_poll and self._poll_task is None:
            self._poll_task = asyncio.create_task(self._background_poll_loop())
        if self.enable_warmup and self.enable_persistent_sessions:
            await asyncio.to_thread(
                self._trigger_warmup_sync,
                "altoy",
                self.settings.default_ai_model,
                self.settings.default_ai_effort,
                bool(self.ui_prefs.get("fast_chat_mode", True)),
            )
        if self.enable_background_poll:
            self.worker_queue.start()
            self.automation_scheduler.start()
            await asyncio.to_thread(self._maybe_auto_refresh_stale_quotas)

    async def _on_cleanup(self, app: web.Application) -> None:
        if self._poll_task is not None and not self._poll_task.done():
            self._poll_task.cancel()
            try:
                await self._poll_task
            except (asyncio.CancelledError, Exception):
                pass
            self._poll_task = None
        await self.remote_control.shutdown()
        await asyncio.to_thread(self.automation_scheduler.shutdown)
        await asyncio.to_thread(self.worker_queue.shutdown)
        await asyncio.to_thread(self.session_pool.shutdown)
        for ws in list(self._ws_clients):
            try:
                await ws.close()
            except Exception:
                pass
        self._ws_clients.clear()

    def _token_matches(self, candidate: str | None) -> bool:
        if not candidate:
            return False
        return hmac.compare_digest(candidate, self.session_token)

    def _is_authenticated(self, request: web.Request) -> bool:
        if self._token_matches(request.cookies.get(SESSION_COOKIE)):
            return True
        if self._token_matches(request.headers.get(SESSION_HEADER)):
            return True
        if self._token_matches(request.query.get("token")):
            return True
        return False

    @web.middleware
    async def _security_middleware(self, request: web.Request, handler: Any) -> web.StreamResponse:
        if not _is_valid_host(request):
            resp = _safe_json_error("Invalid Host header.", status=403)
            _apply_security_headers(resp)
            return resp

        path = request.path
        if (request.method in _STATE_CHANGING_METHODS or path == "/ws") and not _is_valid_origin(request):
            resp = _safe_json_error("Cross-origin request rejected.", status=403)
            _apply_security_headers(resp)
            return resp

        if path.startswith("/api/") or path == "/ws":
            # `/api/auth/pair-complete` is called from localhost `/pair` after AgRemote Google redirect
            # and authenticates strictly via its one-time CSPRNG `state` token + Host/Origin check.
            if path != "/api/auth/pair-complete" and not self._is_authenticated(request):
                resp = _safe_json_error("Authentication required.", status=401)
                _apply_security_headers(resp)
                return resp

        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            _apply_security_headers(exc)
            raise
        except Exception as exc:
            resp = _safe_json_error(f"Internal server error: {exc}", status=500)
            _apply_security_headers(resp)
            return resp

        is_html = resp.content_type == "text/html" or (
            isinstance(resp, web.FileResponse) and str(resp._path).lower().endswith(".html")
        )
        _apply_security_headers(resp, html=is_html)
        return resp

    # ------------------------------------------------------------------
    # WebSocket & Broadcast
    # ------------------------------------------------------------------

    async def _broadcast(self, event_type: str, data: Any) -> None:
        if not self._ws_clients:
            return
        payload = json.dumps(
            {"type": event_type, "ts": time.time(), "data": data},
            ensure_ascii=False,
        )
        stale: list[web.WebSocketResponse] = []
        for ws in list(self._ws_clients):
            if ws.closed:
                stale.append(ws)
                continue
            try:
                await asyncio.wait_for(ws.send_str(payload), timeout=2.0)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._ws_clients.discard(ws)
            if not ws.closed:
                try:
                    await asyncio.wait_for(ws.close(), timeout=0.5)
                except Exception:
                    pass

    def _emit_from_thread(self, event_type: str, data: Any) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(loop.create_task, self._broadcast(event_type, data))
        except RuntimeError:
            pass

    def _compute_tokens_summary_for(
        self,
        report: dict[str, Any],
        records: list[AccountRecord],
    ) -> dict[str, Any]:
        default_profiles = (Path.home() / ".agy-profiles").resolve()
        try:
            is_real_profiles = self.settings.profiles_dir.expanduser().resolve() == default_profiles
        except OSError:
            is_real_profiles = False
        return self.token_tracker.compute_token_summary(
            records,
            profiles_dir=self.settings.profiles_dir,
            host_home=Path.home() if is_real_profiles else None,
            fast_home_base=self.settings.data_dir / "fast-homes",
            report_updated_at=int(report.get("updated_at") or 0) or None,
            report_updated_at_iso=str(report.get("updated_at_iso") or ""),
        )

    def _system_resources_payload(self) -> dict[str, Any]:
        res = sample_host_resources()
        adaptive = compute_adaptive_concurrency(
            self.worker_queue.get_max_concurrent(),
            res,
            adaptive_enabled=bool(self.ui_prefs.get("adaptive_concurrency", False)),
        )
        return {"resources": res, "adaptive": adaptive}

    def _gather_ws_snapshot(self) -> dict[str, Any]:
        report, records = self._load_accounts_state()
        return {
            "wsConnected": True,
            "engine": self.session_pool.status_snapshot(),
            "worker_status": self._worker_status_dict(),
            "worker_queue": self.worker_queue.snapshot(limit=30),
            "active_subagents": self.token_tracker.list_subagent_runs(active_only=True, limit=30),
            "token_summary": self._compute_tokens_summary_for(report, records),
            "system_resources": self._system_resources_payload(),
            "auth": self.cloud_portal.public_status(),
            "safety_ban": self.safety_guard.get_active_ban(),
            "remote": self.remote_control.status(),
        }

    async def _handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=30.0)
        await ws.prepare(request)
        self._ws_clients.add(ws)

        try:
            snapshot = await asyncio.to_thread(self._gather_ws_snapshot)
            await asyncio.wait_for(
                ws.send_str(
                    json.dumps({"type": "snapshot", "ts": time.time(), "data": snapshot}, ensure_ascii=False)
                ),
                timeout=2.0,
            )

            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        body = json.loads(msg.data)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(body, dict) and body.get("type") == "ping":
                        await asyncio.wait_for(
                            ws.send_str(
                                json.dumps({"type": "pong", "ts": time.time(), "data": {}}, ensure_ascii=False)
                            ),
                            timeout=2.0,
                        )
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        except Exception:
            pass
        finally:
            self._ws_clients.discard(ws)
        return ws

    async def _background_poll_loop(self) -> None:
        while True:
            interval_s = max(0.5, float(self.settings.poll_interval_ms) / 1000.0)
            try:
                await asyncio.sleep(interval_s)
            except asyncio.CancelledError:
                return

            try:
                worker = await asyncio.to_thread(self._worker_status_dict)
                if worker != self._last_worker_payload:
                    self._last_worker_payload = worker
                    await self._broadcast("worker_status", worker)

                imported = await asyncio.to_thread(self.chat_bus.sync_legacy_log)
                if imported > 0:
                    new_msgs = await asyncio.to_thread(
                        self.chat_bus.query,
                        channel="all",
                        after_id=self._last_bus_id,
                        limit=50,
                    )
                    for msg in new_msgs:
                        self._last_bus_id = max(self._last_bus_id, msg.id)
                        await self._broadcast("team_message", msg.to_dict())

                active_agents = await asyncio.to_thread(
                    self.token_tracker.list_subagent_runs,
                    active_only=True,
                    limit=30,
                )
                if active_agents:
                    for run in active_agents:
                        await self._broadcast("subagent_update", run)

                reaped = await asyncio.to_thread(self.session_pool.reap_idle)
                if reaped > 0:
                    await self._broadcast("server_health", self._health_payload())

                self._poll_tick += 1
                if self._ws_clients and self._poll_tick % 3 == 0:
                    hw = await asyncio.to_thread(self._system_resources_payload)
                    await self._broadcast("system_resources", hw)

                if self.cloud_portal.is_authenticated() and (time.time() - self._last_cloud_sync_ts) >= 180.0:
                    self._last_cloud_sync_ts = time.time()
                    try:
                        rem = self.remote_control.status()
                        telem = await asyncio.to_thread(self._build_cloud_telemetry, rem)
                        auth_st = await asyncio.to_thread(
                            self.cloud_portal.sync,
                            public_link=str(rem.get("public_url") or ""),
                            lan_link=str(rem.get("lan_url") or ""),
                            remote_port=int(rem.get("port") or 8785),
                            app_version=__version__,
                            cloudflared_ok=bool(rem.get("cloudflared_found")),
                            telemetry=telem,
                        )
                        self._sync_safety_from_auth(auth_st)
                        await self._broadcast("auth_updated", auth_st)
                    except Exception:
                        pass
            except asyncio.CancelledError:
                return
            except Exception:
                continue

    # ------------------------------------------------------------------
    # Static & Entry HTML
    # ------------------------------------------------------------------

    async def _handle_index(self, request: web.Request) -> web.StreamResponse:
        token_param = request.query.get("token")
        if token_param is not None:
            if not self._token_matches(token_param):
                return web.Response(
                    text=(
                        "<!doctype html><html><body><h1>401 Unauthorized</h1>"
                        "<p>Invalid session token.</p></body></html>"
                    ),
                    status=401,
                    content_type="text/html",
                )
            resp = web.HTTPFound("/")
            resp.set_cookie(
                SESSION_COOKIE,
                self.session_token,
                httponly=True,
                samesite="Strict",
                path="/",
            )
            resp.headers["Cache-Control"] = "no-store"
            raise resp

        if not self._is_authenticated(request):
            return web.Response(
                text=(
                    "<!doctype html><html><body style='font-family:sans-serif;background:#0f1014;"
                    "color:#eceef2;padding:32px'><h1>401 Unauthorized</h1>"
                    "<p>Open tonytak Control Center using the per-launch authenticated URL.</p></body></html>"
                ),
                status=401,
                content_type="text/html",
            )

        index_file = self.static_dir / "index.html"
        if not index_file.is_file():
            return web.Response(
                text=(
                    "<!doctype html><html><body><h1>tonytak Control Center</h1>"
                    "<p>Frontend assets not found.</p></body></html>"
                ),
                status=200,
                content_type="text/html",
            )
        return web.FileResponse(
            index_file,
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": _CSP_HEADER,
                "X-Content-Type-Options": "nosniff",
            },
        )

    def _handle_static_factory(self, subdir: str):
        base_dir = (self.static_dir / subdir).resolve()

        async def _serve(request: web.Request) -> web.StreamResponse:
            rel = request.match_info.get("filename", "")
            if not rel or "\x00" in rel:
                return _safe_json_error("Invalid asset path.", status=400)
            target = (base_dir / rel).resolve()
            if not target.is_relative_to(base_dir) or not target.is_file():
                return web.Response(status=404, text="Not found")
            return web.FileResponse(target)

        return _serve

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------

    def _worker_status_dict(self) -> dict[str, Any]:
        status = read_worker_status(self.settings.worker_lock_path, self.settings.worker_meta_path)
        return {
            "busy": status.busy,
            "role": redact_secrets(status.role),
            "model": redact_secrets(status.model),
            "working_dir": redact_secrets(status.working_dir),
            "started_at": status.started_at,
            "started_epoch": status.started_epoch,
            "pid": status.pid,
            "meta": status.meta,
        }

    def _accounts_cache_fingerprint(self) -> tuple[Any, ...]:
        return (
            str(self.settings.accounts_report_path),
            _stat_sig(self.settings.accounts_report_path),
            str(self.settings.chrome_config_dir),
            _stat_sig(self.settings.chrome_config_dir / "Local State"),
            str(self.settings.profiles_dir),
            _dir_mtime_sig(self.settings.profiles_dir),
            tuple(sorted(self.settings.role_chrome_map.items())),
        )

    def invalidate_caches(self) -> None:
        """Invalidate mtime-validated accounts and Chrome profiles cache immediately."""
        with self._cache_lock:
            self._accounts_cache_key = None
            self._accounts_cache_ts = 0.0
            self._accounts_cache_val = None

    def _load_accounts_state(self) -> tuple[dict[str, Any], list[AccountRecord]]:
        key = self._accounts_cache_fingerprint()
        now = time.monotonic()
        with self._cache_lock:
            if (
                self._accounts_cache_val is not None
                and self._accounts_cache_key == key
                and (now - self._accounts_cache_ts) < self._cache_max_age
            ):
                self._cache_hits += 1
                cached_report, cached_records, _ = self._accounts_cache_val
                return cached_report, list(cached_records)

        chrome_profiles = discover_chrome_profiles(
            chrome_config_dir=self.settings.chrome_config_dir,
            profiles_dir=self.settings.profiles_dir,
            role_chrome_map=self.settings.role_chrome_map,
        )
        report = load_accounts_report(
            self.settings.accounts_report_path,
            profiles_dir=self.settings.profiles_dir,
            chrome_profiles=chrome_profiles,
        )
        records: list[AccountRecord] = list(report.get("records") or [])
        report["chrome_profiles"] = chrome_profiles

        with self._cache_lock:
            self._cache_misses += 1
            self._accounts_cache_key = key
            self._accounts_cache_ts = time.monotonic()
            self._accounts_cache_val = (report, list(records), list(chrome_profiles))
        return report, records

    def _load_chrome_profiles(self) -> list[ChromeProfile]:
        report, _ = self._load_accounts_state()
        return list(report.get("chrome_profiles") or [])

    def _health_payload(self) -> dict[str, Any]:
        with self._cache_lock:
            hits = self._cache_hits
            misses = self._cache_misses
        with self._state_lock:
            active_turns = len(self._active_turns)
        return {
            "ok": True,
            "engine": self.session_pool.status_snapshot(),
            "cache": {"hits": hits, "misses": misses},
            "ws_clients": len(self._ws_clients),
            "active_turns": active_turns,
        }

    def _emit_server_health(self, _engine_snapshot: dict[str, Any] | None = None) -> None:
        self._emit_from_thread("server_health", self._health_payload())

    def _trigger_warmup_sync(
        self,
        role: str,
        model: str,
        effort: str,
        fast_mode: bool | None = None,
    ) -> dict[str, Any]:
        agy_bin = detect_agy_bin(self.settings.agy_bin)
        _, records = self._load_accounts_state()
        role_models = next((r.models for r in records if r.role == role and r.models), None)
        if not role_models:
            role_models = [m for r in records for m in r.models]
        cli_model, _ = _extract_model_arg(model, effort, available_models=role_models)
        use_fast = bool(self.ui_prefs.get("fast_chat_mode", True)) if fast_mode is None else bool(fast_mode)
        return self.session_pool.warmup_async(
            agy_bin=agy_bin,
            role=role,
            cli_model=cli_model,
            profiles_dir=self.settings.profiles_dir,
            on_status=self._emit_server_health,
            fast_mode=use_fast,
        )

    def _settings_payload(self) -> dict[str, Any]:
        data = settings_to_dict(self.settings)
        data.update(self.ui_prefs)
        return data

    def _register_task(
        self,
        task_id: str,
        kind: str,
        title: str,
        *,
        role: str = "",
        conversation_id: str = "",
        status: str = "running",
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": task_id,
            "kind": kind,
            "title": redact_secrets(title),
            "role": redact_secrets(role),
            "conversation_id": conversation_id,
            "status": status,
            "started_at": time.time(),
            "finished_at": None,
            "error": "",
            "logs": deque(maxlen=_MAX_TASK_LOG_LINES),
        }
        with self._state_lock:
            self._tasks[task_id] = entry
            if len(self._tasks) > 100:
                oldest = sorted(
                    (tid for tid, t in self._tasks.items() if t["status"] != "running"),
                    key=lambda tid: self._tasks[tid]["started_at"],
                )
                for tid in oldest[: max(0, len(self._tasks) - 100)]:
                    self._tasks.pop(tid, None)
        return entry

    def _append_task_log(self, task_id: str, line: str) -> None:
        clean = redact_secrets(str(line or "").strip())
        if not clean:
            return
        with self._state_lock:
            task = self._tasks.get(task_id)
            if task is not None:
                task["logs"].append(clean)

    def _finish_task(self, task_id: str, status: str, error: str = "") -> None:
        with self._state_lock:
            task = self._tasks.get(task_id)
            if task is not None:
                task["status"] = status
                task["finished_at"] = time.time()
                task["error"] = redact_secrets(error)

    def _serialize_tasks(self) -> list[dict[str, Any]]:
        with self._state_lock:
            items = list(self._tasks.values())
        items.sort(key=lambda t: t["started_at"], reverse=True)
        out: list[dict[str, Any]] = []
        for t in items:
            out.append(
                {
                    "id": t["id"],
                    "kind": t["kind"],
                    "title": t["title"],
                    "role": t["role"],
                    "conversation_id": t["conversation_id"],
                    "status": t["status"],
                    "started_at": t["started_at"],
                    "finished_at": t["finished_at"],
                    "error": t["error"],
                    "logs": list(t["logs"]),
                }
            )
        return out

    def _collect_rules_files(self) -> list[dict[str, Any]]:
        candidates = [
            self.settings.profiles_dir / "shared" / "COMPANY_RULES.md",
            self.settings.profiles_dir / "shared" / "AGENTS.md",
            self.settings.profiles_dir / "COMPANY_RULES.md",
            self.settings.profiles_dir / "AGENTS.md",
            self.settings.data_dir / "fast-homes" / "altoy" / ".gemini" / "GEMINI.md",
            Path.cwd() / "COMPANY_RULES.md",
            Path.cwd() / "AGENTS.md",
        ]
        seen: set[Path] = set()
        results: list[dict[str, Any]] = []
        for cand in candidates:
            try:
                resolved = cand.resolve()
            except OSError:
                continue
            if resolved in seen or not resolved.is_file():
                continue
            seen.add(resolved)
            try:
                raw = resolved.read_bytes()[:_MAX_RULES_BYTES].decode("utf-8", errors="replace")
            except OSError:
                continue
            results.append(
                {
                    "name": resolved.name,
                    "path": str(resolved),
                    "content": redact_secrets(raw),
                    "truncated": resolved.stat().st_size > _MAX_RULES_BYTES,
                }
            )
        return results

    async def _read_json_body(self, request: web.Request) -> dict[str, Any]:
        if not request.can_read_body:
            return {}
        raw_bytes = await request.read()
        if not raw_bytes or not raw_bytes.strip():
            return {}
        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, TypeError):
            raise web.HTTPBadRequest(
                text=json.dumps({"ok": False, "error": "Invalid JSON body."}),
                content_type="application/json",
            ) from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(
                text=json.dumps({"ok": False, "error": "JSON body must be an object."}),
                content_type="application/json",
            )
        return body

    async def _read_json(self, request: web.Request) -> dict[str, Any]:
        return await self._read_json_body(request)

    # ------------------------------------------------------------------
    # REST Handlers
    # ------------------------------------------------------------------

    async def _handle_health(self, request: web.Request) -> web.Response:
        return web.json_response(self._health_payload())

    async def _handle_server_warmup(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        raw_role = str(body.get("role") or "altoy").strip() or "altoy"
        ok_role, role_or_err = _validate_role_param(raw_role, allow_host=True)
        if not ok_role:
            return _safe_json_error(role_or_err, status=400)
        model = str(body.get("model") or self.settings.default_ai_model).strip()
        effort = str(body.get("effort") or self.settings.default_ai_effort).strip()
        fast_mode = (
            bool(body["fast_mode"])
            if "fast_mode" in body and body["fast_mode"] is not None
            else bool(self.ui_prefs.get("fast_chat_mode", True))
        )
        engine = await asyncio.to_thread(self._trigger_warmup_sync, role_or_err, model, effort, fast_mode)
        return web.json_response({"ok": True, "engine": engine})

    def _gather_bootstrap_payload(self) -> dict[str, Any]:
        report, records = self._load_accounts_state()
        chrome_profiles = report["chrome_profiles"]
        models_conf = load_models_dict(self.settings.models_conf_path)
        bridge = get_bridge_status(
            self.settings.profiles_dir,
            self.settings.data_dir,
            self.settings.worker_lock_path,
            self.settings.worker_meta_path,
        )
        mcp_status = inspect_mcp_config()
        return {
            "ok": True,
            "version": __version__,
            "engine": self.session_pool.status_snapshot(),
            "settings": self._settings_payload(),
            "accounts": report["accounts"],
            "kpis": report["kpis"],
            "unlinked_chrome": [cp.to_dict() for cp in report["unlinked_chrome"]],
            "chrome_profiles": [cp.to_dict() for cp in chrome_profiles],
            "models_conf": models_conf,
            "canonical_models": list(CANONICAL_MODELS),
            "efforts": list(ALLOWED_EFFORTS),
            "effort_hints": dict(EFFORT_HINTS),
            "squad_channels": [
                {"id": cid, "label": label, "roles": list(roles)}
                for cid, label, roles in SQUAD_CHANNELS
            ],
            "squads": [
                {"name": name, "roles": list(roles)}
                for name, roles in SQUADS
            ],
            "conversations": self.token_tracker.list_conversations(include_archived=False),
            "active_subagents": self.token_tracker.list_subagent_runs(active_only=True, limit=50),
            "worker_queue": self.worker_queue.snapshot(limit=30),
            "background_tasks": self._serialize_tasks(),
            "token_summary": self._compute_tokens_summary_for(report, records),
            "accounts_updated_at": report.get("updated_at", 0),
            "accounts_updated_at_iso": report.get("updated_at_iso", ""),
            "worker_status": bridge["worker_status"],
            "bridge_status": bridge,
            "channels": self.chat_bus.list_channels(),
            "mcp_status": mcp_status,
            "rules_files": self._collect_rules_files(),
            "system_resources": self._system_resources_payload(),
            "playbooks": self.automation_store.list_playbooks(),
            "automations": self.automation_store.list_automations(),
            "auth": self.cloud_portal.public_status(),
            "safety_ban": self.safety_guard.get_active_ban(),
            "remote": self.remote_control.status(),
        }

    def _sync_safety_from_auth(self, auth_st: dict[str, Any] | None) -> None:
        if not isinstance(auth_st, dict):
            return
        sp = auth_st.get("safety_policy")
        if isinstance(sp, dict) and sp:
            self.safety_guard.update_policy(sp)
        if bool((auth_st.get("sync_status") or {}).get("ok")):
            self.safety_guard.sync_cloud_ban(
                banned=bool(auth_st.get("ban_active")),
                until=float(auth_st.get("ban_until") or 0.0),
                reason=str(auth_st.get("ban_reason") or ""),
            )

    def _check_safety_sync(self, text: str, *, source: str = "desktop_chat") -> dict[str, Any] | None:
        auth_st = self.cloud_portal.public_status()
        is_admin = bool(auth_st.get("is_admin"))
        decision = self.safety_guard.inspect_and_enforce(text, is_admin=is_admin, source=source)
        if decision.allowed:
            return None
        dec_dict = decision.to_dict()
        if decision.severity != "active_ban" and self.cloud_portal.is_authenticated():
            def _bg_report() -> None:
                try:
                    resp = self.cloud_portal.report_safety_violation(dec_dict, source=source)
                    if isinstance(resp, dict) and resp.get("banned") and not is_admin:
                        self.safety_guard.sync_cloud_ban(
                            banned=True,
                            until=float(resp.get("banUntil") or dec_dict.get("ban_until") or 0.0),
                            reason=str(resp.get("reasonAr") or dec_dict.get("reason_ar") or ""),
                        )
                        self._emit_from_thread("auth_updated", self.cloud_portal.public_status())
                except Exception:
                    pass

            threading.Thread(target=_bg_report, daemon=True).start()
        self._emit_from_thread("safety_violation", {**dec_dict, "source": source})
        return {
            "ok": False,
            "error": decision.reason_ar,
            "error_en": decision.reason_en,
            "error_code": "policy_violation",
            "status": 403,
            "violation": dec_dict,
        }

    async def _handle_bootstrap(self, request: web.Request) -> web.Response:
        payload = await asyncio.to_thread(self._gather_bootstrap_payload)
        return web.json_response(payload)

    async def _handle_list_conversations(self, request: web.Request) -> web.Response:
        q = request.query.get("q", "")
        archived_raw = (request.query.get("archived", "") or "").strip().lower()
        include_archived = archived_raw in ("1", "true", "yes")
        items = await asyncio.to_thread(
            self.token_tracker.list_conversations, q=q, include_archived=include_archived
        )
        return web.json_response({"ok": True, "conversations": items})

    async def _handle_create_conversation(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        conv = await asyncio.to_thread(
            self.token_tracker.create_conversation,
            title=str(body.get("title") or "New Chat"),
            project=str(body.get("project") or ""),
            role=str(body.get("role") or "altoy"),
            model=str(body.get("model") or self.settings.default_ai_model),
            effort=str(body.get("effort") or self.settings.default_ai_effort),
            working_dir=str(body.get("working_dir") or ""),
        )
        return web.json_response({"ok": True, "conversation": conv}, status=201)

    def _get_conversation_with_messages_sync(
        self, conv_id: str
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        conv = self.token_tracker.get_conversation(conv_id)
        if conv is None:
            return None, []
        return conv, self.token_tracker.get_messages(conv_id)

    async def _handle_get_conversation(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        conv, messages = await asyncio.to_thread(self._get_conversation_with_messages_sync, conv_id)
        if conv is None:
            return _safe_json_error("Conversation not found.", status=404)
        return web.json_response({"ok": True, "conversation": conv, "messages": messages})

    async def _handle_update_conversation(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        body = await self._read_json_body(request)
        updated = await asyncio.to_thread(
            self.token_tracker.update_conversation,
            conv_id,
            title=body.get("title"),
            pinned=body.get("pinned"),
            project=body.get("project"),
            role=body.get("role"),
            model=body.get("model"),
            effort=body.get("effort"),
            archived=body.get("archived"),
            working_dir=body.get("working_dir"),
        )
        if updated is None:
            return _safe_json_error("Conversation not found.", status=404)
        return web.json_response({"ok": True, "conversation": updated})

    async def _handle_delete_conversation(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        await self._cancel_active_turn(conv_id)
        deleted = await asyncio.to_thread(self.token_tracker.delete_conversation, conv_id)
        if not deleted:
            return _safe_json_error("Conversation not found.", status=404)
        return web.json_response({"ok": True, "id": conv_id})

    def _prepare_send_message_sync(
        self,
        conv_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        conv = self.token_tracker.get_conversation(conv_id)
        if conv is None:
            return {"error": "Conversation not found.", "status": 404}

        content = str(body.get("content") or "").strip()
        model = str(body.get("model") or conv.get("model") or self.settings.default_ai_model).strip()
        raw_effort = str(body.get("effort") or conv.get("effort") or self.settings.default_ai_effort).strip()
        requested_role = str(body.get("role") or conv.get("role") or "altoy").strip() or "altoy"
        working_dir = str(body.get("working_dir") or conv.get("working_dir") or "").strip()
        raw_attachments = body.get("attachments") if isinstance(body.get("attachments"), list) else []
        clean_attachments: list[dict[str, Any]] = []
        for att in raw_attachments[:12]:
            if not isinstance(att, dict):
                continue
            stored_name = str(att.get("stored_name") or "").strip()
            att_path = ""
            if stored_name and "/" not in stored_name and "\\" not in stored_name and ".." not in stored_name:
                cand = (self.uploads_dir / stored_name).resolve()
                if cand.is_relative_to(self.uploads_dir.resolve()) and cand.is_file():
                    att_path = str(cand)
            clean_attachments.append(
                {
                    "id": str(att.get("id") or uuid.uuid4().hex[:8]),
                    "filename": redact_secrets(str(att.get("filename") or stored_name or "file"))[:160],
                    "stored_name": stored_name,
                    "mime_type": str(att.get("mime_type") or "application/octet-stream")[:80],
                    "size": int(att.get("size") or 0),
                    "is_image": bool(att.get("is_image")),
                    "url": f"/api/uploads/{stored_name}" if stored_name else "",
                    "path": att_path,
                }
            )
        if not content:
            if clean_attachments:
                content = "Analyze the attached file(s)."
            else:
                return {"error": "Message content must be non-empty.", "status": 400}

        safety_block = self._check_safety_sync(content, source=str(body.get("_safety_source") or "desktop_chat"))
        if safety_block is not None:
            return safety_block

        continue_session = bool(body.get("continue_session", False))
        fast_mode = (
            bool(body["fast_mode"])
            if "fast_mode" in body and body["fast_mode"] is not None
            else bool(self.ui_prefs.get("fast_chat_mode", True))
        )

        _, records = self._load_accounts_state()
        routed_reason = ""
        if requested_role.lower() in ("auto", "best"):
            picked = pick_best_account(records, requested_model=model, prefer_role="altoy", allow_host=True)
            role = str(picked.get("role") or "altoy") if picked.get("ok") else "altoy"
            routed_reason = str(picked.get("reason") or "")
        else:
            role = requested_role

        role_models = next((r.models for r in records if r.role == role and r.models), None)
        if not role_models:
            role_models = [m for r in records for m in r.models]
        cli_model, effort = _extract_model_arg(model, raw_effort, available_models=role_models)

        update_kwargs: dict[str, Any] = {"model": model, "effort": effort}
        if working_dir:
            update_kwargs["working_dir"] = working_dir
        if conv.get("title") in ("New Chat", "") and conv.get("message_count", 0) == 0:
            auto_title = redact_secrets(content.splitlines()[0].strip())[:60]
            if auto_title:
                update_kwargs["title"] = auto_title
        self.token_tracker.update_conversation(conv_id, **update_kwargs)

        user_msg = self.token_tracker.add_turn(
            conv_id,
            role="user",
            content=content,
            model=model,
            effort=effort,
            status="done",
            attachments=clean_attachments,
        )
        turn_id = f"turn_{uuid.uuid4().hex[:12]}"
        self.token_tracker.add_turn(
            conv_id,
            role="assistant",
            content="",
            model=model,
            effort=effort,
            status="streaming",
            parent_id=user_msg["id"],
            turn_id=turn_id,
            metadata={"account_role": role, "routed_reason": routed_reason} if routed_reason else {},
        )
        prompt_for_ai = content
        ctx_notes: list[str] = []
        if working_dir and Path(working_dir).is_dir():
            ctx_notes.append(f"[Active Project Workspace: {working_dir}]")
        for att in clean_attachments:
            if att.get("path"):
                ctx_notes.append(f"[Attached file: {att['filename']} at {att['path']}]")
        if ctx_notes:
            prompt_for_ai = "\n".join(ctx_notes) + "\n\n" + content

        return {
            "ok": True,
            "content": prompt_for_ai,
            "model": model,
            "cli_model": cli_model,
            "effort": effort,
            "role": role,
            "working_dir": working_dir,
            "continue_session": continue_session,
            "fast_mode": fast_mode,
            "agy_conv_id": str(conv.get("agy_conversation_id") or ""),
            "user_msg": user_msg,
            "turn_id": turn_id,
        }

    async def _handle_send_message(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        body = await self._read_json_body(request)
        prep = await asyncio.to_thread(self._prepare_send_message_sync, conv_id, body)
        if not prep.get("ok"):
            if prep.get("error_code") == "policy_violation":
                return web.json_response(
                    {
                        "ok": False,
                        "error": str(prep.get("error") or "Policy violation."),
                        "error_en": str(prep.get("error_en") or ""),
                        "error_code": "policy_violation",
                        "violation": prep.get("violation"),
                    },
                    status=403,
                )
            return _safe_json_error(str(prep.get("error") or "Invalid request."), status=int(prep.get("status", 400)))

        content = prep["content"]
        model = prep["model"]
        cli_model = prep["cli_model"]
        effort = prep["effort"]
        role = prep["role"]
        continue_session = prep["continue_session"]
        fast_mode = prep["fast_mode"]
        agy_conv_id = prep["agy_conv_id"]
        user_msg = prep["user_msg"]
        turn_id = prep["turn_id"]

        await self._broadcast("chat_message", {"conversation_id": conv_id, "message": user_msg})

        cancel_event = threading.Event()
        task_id = f"chat_{turn_id}"
        self._register_task(task_id, "ai_turn", f"AI Turn · {role}", role=role, conversation_id=conv_id)
        with self._state_lock:
            self._active_turns[conv_id] = {
                "turn_id": turn_id,
                "task_id": task_id,
                "cancel_event": cancel_event,
                "proc": None,
            }

        worker = threading.Thread(
            target=self._run_ai_turn_thread,
            kwargs={
                "conv_id": conv_id,
                "turn_id": turn_id,
                "task_id": task_id,
                "prompt": content,
                "role": role,
                "model": model,
                "cli_model": cli_model,
                "effort": effort,
                "working_dir": prep.get("working_dir", ""),
                "continue_session": continue_session,
                "fast_mode": fast_mode,
                "agy_conv_id": agy_conv_id,
                "cancel_event": cancel_event,
            },
            daemon=True,
        )
        worker.start()

        return web.json_response(
            {
                "ok": True,
                "user_message": user_msg,
                "turn_id": turn_id,
                "assistant_message_id": turn_id,
                "account_role": role,
            }
        )

    def _run_ai_turn_thread(
        self,
        *,
        conv_id: str,
        turn_id: str,
        task_id: str,
        prompt: str,
        role: str,
        model: str,
        cli_model: str = "",
        effort: str,
        working_dir: str = "",
        continue_session: bool,
        fast_mode: bool = True,
        agy_conv_id: str,
        cancel_event: threading.Event,
    ) -> None:
        started = time.monotonic()
        _, records = self._load_accounts_state()
        role_email = next((r.email for r in records if r.role == role), "")
        agy_bin = detect_agy_bin(self.settings.agy_bin)

        text_parts: list[str] = []
        tool_events: list[dict[str, Any]] = []
        tool_index: dict[str, int] = {}
        subagent_summaries: list[dict[str, Any]] = []
        subagent_index: dict[str, int] = {}
        stderr_lines: deque[str] = deque(maxlen=40)
        usage_accum: dict[str, int | None] = {
            "input_tokens": None,
            "output_tokens": None,
            "cached_tokens": None,
            "total_tokens": None,
        }
        learned_conv_id = agy_conv_id
        stream_error = ""
        returncode: int | None = None
        final_status = "done"

        def _merge_usage(u: dict[str, int | None] | None) -> None:
            if not u:
                return
            for key in ("input_tokens", "output_tokens", "cached_tokens", "total_tokens"):
                val = u.get(key)
                if val is not None:
                    usage_accum[key] = val

        def _on_stderr_line(clean: str) -> None:
            if clean:
                stderr_lines.append(clean)
                self._append_task_log(task_id, f"[stderr] {clean}")

        def _process_stream_line(raw_line: str) -> None:
            nonlocal learned_conv_id, final_status, stream_error
            parsed = parse_stream_json_line(raw_line)
            kind = parsed.get("kind")
            if parsed.get("conversation_id"):
                learned_conv_id = str(parsed["conversation_id"])

            if kind in ("init", "ignore"):
                return
            if kind == "text":
                delta = str(parsed.get("text") or "")
                _merge_usage(parsed.get("usage"))
                if delta:
                    text_parts.append(delta)
                    self._emit_from_thread(
                        "chat_chunk",
                        {
                            "conversation_id": conv_id,
                            "turn_id": turn_id,
                            "message_id": turn_id,
                            "delta": delta,
                        },
                    )
            elif kind == "tool":
                ev = {
                    "id": parsed["id"],
                    "kind": parsed.get("event_type", "tool"),
                    "title": parsed.get("title", "tool"),
                    "subtitle": parsed.get("subtitle", ""),
                    "status": parsed.get("status", "running"),
                    "output": parsed.get("output", ""),
                    "started_at": time.time(),
                    "duration_ms": parsed.get("duration_ms"),
                }
                if ev["id"] in tool_index:
                    idx = tool_index[ev["id"]]
                    prev = tool_events[idx]
                    ev["started_at"] = prev.get("started_at", ev["started_at"])
                    if not ev["subtitle"]:
                        ev["subtitle"] = prev.get("subtitle", "")
                    if not ev["title"] or ev["title"] == "tool":
                        ev["title"] = prev.get("title", "tool")
                    tool_events[idx] = ev
                else:
                    tool_index[ev["id"]] = len(tool_events)
                    tool_events.append(ev)
                self._append_task_log(task_id, f"[tool:{ev['status']}] {ev['title']}")
                self._emit_from_thread(
                    "tool_event",
                    {
                        "conversation_id": conv_id,
                        "turn_id": turn_id,
                        "message_id": turn_id,
                        "event": ev,
                    },
                )
            elif kind == "subagent":
                run = self.token_tracker.upsert_subagent_run(
                    parsed["id"],
                    conversation_id=conv_id,
                    role=parsed.get("role", "subagent"),
                    squad=parsed.get("squad", ""),
                    email=parsed.get("email", "") or role_email,
                    model=parsed.get("model", "") or model,
                    effort=parsed.get("effort", "") or effort,
                    status=parsed.get("status", "running"),
                    focus=parsed.get("focus", ""),
                    steps=parsed.get("steps"),
                    output_tail=parsed.get("output_tail", ""),
                )
                if run["id"] in subagent_index:
                    subagent_summaries[subagent_index[run["id"]]] = run
                else:
                    subagent_index[run["id"]] = len(subagent_summaries)
                    subagent_summaries.append(run)
                self._emit_from_thread("subagent_update", run)
            elif kind == "usage":
                _merge_usage(parsed.get("usage"))
            elif kind == "result":
                _merge_usage(parsed.get("usage"))
                res_text = str(parsed.get("text") or "")
                if res_text and not "".join(text_parts).strip():
                    text_parts.append(res_text)
                    self._emit_from_thread(
                        "chat_chunk",
                        {
                            "conversation_id": conv_id,
                            "turn_id": turn_id,
                            "message_id": turn_id,
                            "delta": res_text,
                        },
                    )
                if parsed.get("is_error"):
                    final_status = "error"
                    stream_error = redact_secrets(str(parsed.get("error") or "AI turn failed."))
            elif kind == "raw":
                raw_txt = str(parsed.get("text") or "")
                if raw_txt:
                    delta = raw_txt if not text_parts else ("\n" + raw_txt)
                    text_parts.append(delta)
                    self._emit_from_thread(
                        "chat_chunk",
                        {
                            "conversation_id": conv_id,
                            "turn_id": turn_id,
                            "message_id": turn_id,
                            "delta": delta,
                        },
                    )

        try:
            if not agy_bin:
                final_status = "error"
                stream_error = "agy CLI binary not found. Configure its path in Settings."
            else:
                resolved_model = cli_model
                if not resolved_model and model:
                    role_models = next((r.models for r in records if r.role == role and r.models), None)
                    resolved_model, effort = _extract_model_arg(model, effort, available_models=role_models)

                use_single_shot = not self.enable_persistent_sessions

                def _on_phase(phase: str, label: str) -> None:
                    self._emit_from_thread(
                        "turn_phase",
                        {
                            "conversation_id": conv_id,
                            "turn_id": turn_id,
                            "message_id": turn_id,
                            "phase": phase,
                            "label": label,
                        },
                    )

                if self.enable_persistent_sessions:
                    pool_res = self.session_pool.run_turn(
                        conv_id=conv_id,
                        prompt=prompt,
                        agy_bin=agy_bin,
                        role=role,
                        cli_model=resolved_model,
                        profiles_dir=self.settings.profiles_dir,
                        agy_conv_id=learned_conv_id,
                        on_line=_process_stream_line,
                        on_stderr=_on_stderr_line,
                        on_phase=_on_phase,
                        cancel_event=cancel_event,
                        turn_timeout=_SINGLE_SHOT_TURN_TIMEOUT,
                        auto_rewarm=self.enable_warmup,
                        on_status=self._emit_server_health,
                        record_duration=False,
                        fast_mode=fast_mode,
                    )
                    if pool_res.get("fallback_single_shot"):
                        use_single_shot = True
                    else:
                        returncode = pool_res.get("returncode")
                        if pool_res.get("agy_conversation_id"):
                            learned_conv_id = str(pool_res["agy_conversation_id"])
                        if pool_res.get("cancelled"):
                            final_status = "cancelled"
                        elif pool_res.get("timed_out"):
                            final_status = "error"
                            default_to_msg = f"AI turn timed out after {int(_SINGLE_SHOT_TURN_TIMEOUT)}s."
                            stream_error = redact_secrets(str(pool_res.get("error") or default_to_msg))
                        elif not pool_res.get("ok") and final_status == "done":
                            final_status = "error"
                            stream_error = redact_secrets(
                                str(pool_res.get("error") or "\n".join(stderr_lines).strip() or "AI turn failed.")
                            )

                if use_single_shot:
                    _on_phase("generating", "Generating reply…")
                    auto_approve = self.ui_prefs.get("execution_policy", "auto") == "auto"
                    cmd = [agy_bin, "--no-server"]
                    if auto_approve:
                        cmd.append("--dangerously-skip-permissions")
                    if fast_mode:
                        cmd.append("--disable-slash-commands")
                    cmd.extend(["--output-format", "stream-json"])
                    if resolved_model:
                        cmd.extend(["--model", resolved_model])
                    if learned_conv_id:
                        cmd.extend(["--conversation", learned_conv_id])
                    elif continue_session:
                        cmd.append("--continue")
                    cmd.extend(["-p", prompt])

                    cwd_str: str | None = working_dir if (working_dir and Path(working_dir).is_dir()) else None
                    if fast_mode:
                        fast_home, env = prepare_fast_chat_home(
                            role,
                            self.settings.profiles_dir,
                            self.settings.data_dir / "fast-homes",
                            settings_path=self.settings_path,
                            web_base_url=self.base_url if self.bound_port else "",
                            session_token=self.session_token,
                        )
                        if not cwd_str:
                            cwd_str = str(fast_home)
                    else:
                        env = build_role_env(role, self.settings.profiles_dir)
                    proc = subprocess.Popen(
                        cmd,
                        cwd=cwd_str,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        bufsize=1,
                        start_new_session=True,
                    )
                    with self._state_lock:
                        active = self._active_turns.get(conv_id)
                        if active is not None and active.get("turn_id") == turn_id:
                            active["proc"] = proc

                    done_ev = threading.Event()
                    timed_out_flag = threading.Event()

                    def _watchdog() -> None:
                        deadline = time.monotonic() + _SINGLE_SHOT_TURN_TIMEOUT
                        while not done_ev.is_set():
                            if cancel_event.is_set():
                                _terminate_process_group(proc)
                                return
                            if time.monotonic() >= deadline:
                                timed_out_flag.set()
                                _terminate_process_group(proc)
                                return
                            done_ev.wait(0.05)

                    def _read_stderr() -> None:
                        if proc.stderr is None:
                            return
                        try:
                            for raw in iter(proc.stderr.readline, ""):
                                clean = redact_secrets(raw.rstrip("\r\n"))
                                if clean:
                                    _on_stderr_line(clean)
                        except (OSError, ValueError):
                            pass

                    watcher = threading.Thread(target=_watchdog, daemon=True)
                    err_thread = threading.Thread(target=_read_stderr, daemon=True)
                    watcher.start()
                    err_thread.start()

                    try:
                        if proc.stdout is not None:
                            for raw_line in iter(proc.stdout.readline, ""):
                                if cancel_event.is_set():
                                    _terminate_process_group(proc)
                                    final_status = "cancelled"
                                    break
                                if timed_out_flag.is_set():
                                    break
                                _process_stream_line(raw_line)
                    finally:
                        done_ev.set()
                        watcher.join(timeout=1.5)
                        if cancel_event.is_set() and proc.poll() is None:
                            _terminate_process_group(proc)
                            final_status = "cancelled"
                        else:
                            try:
                                returncode = proc.wait(timeout=10)
                            except subprocess.TimeoutExpired:
                                _terminate_process_group(proc)
                                returncode = proc.returncode
                        err_thread.join(timeout=2.0)
                        for stream in (proc.stdout, proc.stderr):
                            if stream is not None:
                                try:
                                    stream.close()
                                except OSError:
                                    pass

                    if timed_out_flag.is_set():
                        final_status = "error"
                        stream_error = f"AI turn timed out after {int(_SINGLE_SHOT_TURN_TIMEOUT)}s."
                    elif final_status == "done" and cancel_event.is_set():
                        final_status = "cancelled"
                    elif final_status == "done" and returncode not in (0, None):
                        final_status = "error"
                        stream_error = redact_secrets(
                            "\n".join(stderr_lines).strip() or f"agy exited with code {returncode}."
                        )
        except Exception as exc:
            final_status = "error"
            stream_error = redact_secrets(f"Failed to execute agy: {exc}")
        finally:
            with self._state_lock:
                cur = self._active_turns.get(conv_id)
                if cur is not None and cur.get("turn_id") == turn_id:
                    self._active_turns.pop(conv_id, None)

        # Automatic Quota / Rate-Limit Failover to next highest-quota account!
        failover_from = ""
        if (
            final_status == "error"
            and not cancel_event.is_set()
            and bool(self.ui_prefs.get("auto_failover", True))
            and agy_bin
            and is_quota_or_rate_limit_error(stream_error)
        ):
            alt = pick_best_account(records, requested_model=model, exclude_roles=[role], allow_host=True)
            alt_role = str(alt.get("role") or "")
            if alt.get("ok") and alt_role and alt_role != role:
                failover_from = role
                role = alt_role
                role_email = str(alt.get("email") or "")
                self._emit_from_thread(
                    "notification",
                    {
                        "title": f"Auto-Failover -> @{role}",
                        "body": f"@{failover_from} hit quota limit; retrying automatically on @{role}.",
                        "kind": "warning",
                    },
                )
                if self.ui_prefs.get("desktop_notifications", True):
                    send_desktop_notification(
                        f"Auto-Failover -> @{role}",
                        f"@{failover_from} hit quota limit; retrying on @{role}.",
                        enabled=True,
                    )
                text_parts.clear()
                stream_error = ""
                final_status = "done"
                auto_approve = self.ui_prefs.get("execution_policy", "auto") == "auto"
                cmd_fb = [agy_bin, "--no-server"]
                if auto_approve:
                    cmd_fb.append("--dangerously-skip-permissions")
                if fast_mode:
                    cmd_fb.append("--disable-slash-commands")
                cmd_fb.extend(["--output-format", "stream-json"])
                if cli_model:
                    cmd_fb.extend(["--model", cli_model])
                cmd_fb.extend(["-p", prompt])
                fb_cwd = working_dir if (working_dir and Path(working_dir).is_dir()) else None
                if fast_mode:
                    fh2, env2 = prepare_fast_chat_home(
                        role,
                        self.settings.profiles_dir,
                        self.settings.data_dir / "fast-homes",
                        settings_path=self.settings_path,
                        web_base_url=self.base_url if self.bound_port else "",
                        session_token=self.session_token,
                    )
                    if not fb_cwd:
                        fb_cwd = str(fh2)
                else:
                    env2 = build_role_env(role, self.settings.profiles_dir)
                try:
                    proc2 = subprocess.Popen(
                        cmd_fb,
                        cwd=fb_cwd,
                        env=env2,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        bufsize=1,
                        start_new_session=True,
                    )
                    if proc2.stdout is not None:
                        for raw_line in iter(proc2.stdout.readline, ""):
                            if cancel_event.is_set():
                                _terminate_process_group(proc2)
                                final_status = "cancelled"
                                break
                            _process_stream_line(raw_line)
                    returncode = proc2.wait(timeout=15)
                    if final_status == "done" and returncode not in (0, None):
                        final_status = "error"
                        stream_error = f"Failover account @{role} exited with code {returncode}."
                except Exception as exc:
                    final_status = "error"
                    stream_error = redact_secrets(f"Failover failed: {exc}")

        duration_s = round(time.monotonic() - started, 3)
        self.session_pool.record_turn_duration(duration_s)
        full_text = redact_secrets("".join(text_parts))

        usage_record = self.token_tracker.record_token_usage(
            conv_id,
            turn_id,
            account_role=role,
            account_email=role_email,
            model=model,
            effort=effort,
            input_tokens=usage_accum["input_tokens"],
            output_tokens=usage_accum["output_tokens"],
            cached_tokens=usage_accum["cached_tokens"],
            total_tokens=usage_accum["total_tokens"],
        )

        if learned_conv_id and learned_conv_id != agy_conv_id:
            self.token_tracker.update_conversation(conv_id, agy_conversation_id=learned_conv_id)

        meta = {
            "duration_seconds": duration_s,
            "returncode": returncode,
            "stderr_tail": redact_secrets("\n".join(stderr_lines)),
            "error": stream_error,
            "measurement_kind": usage_record["measurement_kind"],
            "account_role": role,
            "failover_from": failover_from,
        }
        final_msg = self.token_tracker.update_turn(
            turn_id,
            content=full_text,
            status=final_status,
            tool_events=tool_events,
            subagents=subagent_summaries,
            metadata=meta,
            completed_at=time.time(),
        )
        self._finish_task(task_id, final_status, stream_error)

        refreshed_report, refreshed_records = self._load_accounts_state()
        summary = self._compute_tokens_summary_for(refreshed_report, refreshed_records)
        self._emit_from_thread(
            "token_update",
            {
                "conversation_id": conv_id,
                "turn_id": turn_id,
                "usage": usage_record,
                "summary": summary,
            },
        )
        self._emit_from_thread("server_health", self._health_payload())
        self._emit_from_thread(
            "turn_complete",
            {
                "conversation_id": conv_id,
                "turn_id": turn_id,
                "message": final_msg,
                "status": final_status,
                "error": stream_error,
            },
        )

    async def _cancel_active_turn(self, conv_id: str) -> bool:
        with self._state_lock:
            entry = self._active_turns.get(conv_id)
        had_active = entry is not None
        if entry is not None:
            ev = entry.get("cancel_event")
            if isinstance(ev, threading.Event):
                ev.set()
            proc = entry.get("proc")
            if proc is not None:
                await asyncio.to_thread(_terminate_process_group, proc)
        pool_cancelled = await asyncio.to_thread(self.session_pool.cancel_conversation, conv_id)
        return had_active or pool_cancelled

    async def _handle_cancel_turn(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        cancelled = await self._cancel_active_turn(conv_id)
        return web.json_response({"ok": True, "cancelled": cancelled, "conversation_id": conv_id})

    async def _handle_list_subagents(self, request: web.Request) -> web.Response:
        active_only = (request.query.get("active_only", "") or "").lower() in ("1", "true", "yes")
        try:
            limit = int(request.query.get("limit", "50"))
        except ValueError:
            limit = 50
        runs = self.token_tracker.list_subagent_runs(active_only=active_only, limit=limit)
        return web.json_response({"ok": True, "subagents": runs})

    async def _handle_stop_subagent(self, request: web.Request) -> web.Response:
        run_id = request.match_info["id"]
        with self._state_lock:
            proc = self._active_subagent_procs.pop(run_id, None)
        if proc is not None:
            await asyncio.to_thread(_terminate_process_group, proc)
        recent_runs = self.token_tracker.list_subagent_runs(active_only=False, limit=200)
        existing = next((item for item in recent_runs if item.get("id") == run_id), None)
        if existing:
            run = self.token_tracker.upsert_subagent_run(
                run_id,
                conversation_id=str(existing.get("conversation_id") or ""),
                role=str(existing.get("role") or "subagent"),
                squad=str(existing.get("squad") or ""),
                email=str(existing.get("email") or ""),
                model=str(existing.get("model") or ""),
                effort=str(existing.get("effort") or ""),
                status="stopped",
                focus=str(existing.get("focus") or "Stopped by user"),
                steps=existing.get("steps") if isinstance(existing.get("steps"), list) else None,
                output_tail=str(existing.get("output_tail") or ""),
                started_at=existing.get("started_at"),
                finished_at=time.time(),
            )
        else:
            run = self.token_tracker.upsert_subagent_run(run_id, status="stopped", finished_at=time.time())
        await self._broadcast("subagent_update", run)
        return web.json_response({"ok": True, "subagent": run, "terminated_process": proc is not None})

    async def _apply_worker_concurrency(self, requested: int) -> dict[str, Any]:
        clamped = await asyncio.to_thread(self.worker_queue.set_max_concurrent, requested)
        self.ui_prefs["max_concurrent_workers"] = clamped
        await asyncio.to_thread(_write_settings_atomic, self.settings, self.ui_prefs, self.settings_path)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        await self._broadcast("settings_updated", self._settings_payload())
        await self._broadcast("worker_queue_update", snap)
        return {"max_concurrent": clamped, "queue": snap}

    async def _handle_workers_queue(self, request: web.Request) -> web.Response:
        try:
            limit = int(request.query.get("limit", "40"))
        except ValueError:
            limit = 40
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=limit)
        return web.json_response({"ok": True, **snap})

    async def _handle_workers_concurrency(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        raw_val = body.get("max_concurrent", body.get("max_concurrent_workers", self.worker_queue.get_max_concurrent()))
        if "adaptive" in body or "adaptive_concurrency" in body:
            adapt = bool(body.get("adaptive", body.get("adaptive_concurrency")))
            await asyncio.to_thread(self.worker_queue.set_adaptive_concurrency, adapt)
            self.ui_prefs["adaptive_concurrency"] = adapt
        if "auto_failover" in body:
            af = bool(body["auto_failover"])
            await asyncio.to_thread(self.worker_queue.set_auto_failover, af)
            self.ui_prefs["auto_failover"] = af
        res = await self._apply_worker_concurrency(clamp_worker_concurrency(raw_val, default=1))
        return web.json_response({"ok": True, **res})

    async def _handle_workers_enqueue(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        self.worker_queue.start()
        jobs_list = body.get("jobs")
        dag_steps = body.get("dag_steps")

        requested_conc = body.get("max_concurrent")
        want_parallel = bool(body.get("parallel", False))
        if requested_conc is not None:
            await self._apply_worker_concurrency(clamp_worker_concurrency(requested_conc, default=1))
        elif want_parallel:
            cur_conc = self.worker_queue.get_max_concurrent()
            items = dag_steps if isinstance(dag_steps, list) else (jobs_list if isinstance(jobs_list, list) else [])
            if items:
                distinct_roles = {
                    str(item.get("role") or "").strip()
                    for item in items
                    if isinstance(item, dict) and str(item.get("role") or "").strip()
                }
                desired = max(cur_conc, min(max(2, len(distinct_roles)), 6))
            else:
                desired = max(cur_conc, 2)
            if desired != cur_conc:
                await self._apply_worker_concurrency(desired)

        if isinstance(dag_steps, list):
            if not dag_steps:
                return _safe_json_error("'dag_steps' must be a non-empty list.", status=400)
            combined_dag = "\n".join(str(s.get("task") or "") for s in dag_steps if isinstance(s, dict))
            blk = await asyncio.to_thread(self._check_safety_sync, combined_dag, source="worker_dag")
            if blk is not None:
                return web.json_response(blk, status=403)
            try:
                created = await asyncio.to_thread(
                    self.worker_queue.enqueue_dag,
                    dag_steps,
                    working_dir=str(body.get("working_dir") or ""),
                    use_worktree=bool(body.get("use_worktree", False)),
                    auto_failover=body.get("auto_failover"),
                )
            except ValueError as exc:
                return _safe_json_error(str(exc), status=400)
            snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
            return web.json_response({"ok": True, "jobs": created, "queue": snap}, status=201)

        if isinstance(jobs_list, list):
            if not jobs_list:
                return _safe_json_error("'jobs' must be a non-empty list.", status=400)
            combined_jobs = "\n".join(str(j.get("task") or "") for j in jobs_list if isinstance(j, dict))
            blk = await asyncio.to_thread(self._check_safety_sync, combined_jobs, source="worker_batch")
            if blk is not None:
                return web.json_response(blk, status=403)
            default_wd = str(body.get("working_dir") or "").strip()
            default_wt = bool(body.get("use_worktree", False))
            created: list[dict[str, Any]] = []
            for item in jobs_list:
                if not isinstance(item, dict):
                    return _safe_json_error("Each job in 'jobs' must be an object.", status=400)
                try:
                    job = await asyncio.to_thread(
                        self.worker_queue.enqueue,
                        role=str(item.get("role") or ""),
                        task=str(item.get("task") or ""),
                        working_dir=str(item.get("working_dir") or default_wd),
                        model=str(item.get("model") or "auto"),
                        effort=str(item.get("effort") or ""),
                        max_retries=int(item.get("max_retries", 2)),
                        resume_memory=bool(item.get("resume_memory", True)),
                        priority=int(item.get("priority", 0)),
                        timeout_seconds=int(item.get("timeout_seconds", 900)),
                        depends_on=item.get("depends_on") if isinstance(item.get("depends_on"), list) else None,
                        use_worktree=bool(item.get("use_worktree", default_wt)),
                        auto_failover=item.get("auto_failover"),
                    )
                except ValueError as exc:
                    return _safe_json_error(str(exc), status=400)
                created.append(job)
            snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
            return web.json_response({"ok": True, "jobs": created, "queue": snap}, status=201)

        blk = await asyncio.to_thread(
            self._check_safety_sync, str(body.get("task") or ""), source="worker_queue"
        )
        if blk is not None:
            return web.json_response(blk, status=403)

        try:
            job = await asyncio.to_thread(
                self.worker_queue.enqueue,
                role=str(body.get("role") or ""),
                task=str(body.get("task") or ""),
                working_dir=str(body.get("working_dir") or ""),
                model=str(body.get("model") or "auto"),
                effort=str(body.get("effort") or ""),
                max_retries=int(body.get("max_retries", 2)),
                resume_memory=bool(body.get("resume_memory", True)),
                priority=int(body.get("priority", 0)),
                timeout_seconds=int(body.get("timeout_seconds", 900)),
                depends_on=body.get("depends_on") if isinstance(body.get("depends_on"), list) else None,
                use_worktree=bool(body.get("use_worktree", False)),
                auto_failover=body.get("auto_failover"),
            )
        except ValueError as exc:
            return _safe_json_error(str(exc), status=400)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        return web.json_response({"ok": True, "job": job, "queue": snap}, status=201)

    async def _handle_workers_stop(self, request: web.Request) -> web.Response:
        job_id = request.match_info["id"]
        stopped = await asyncio.to_thread(self.worker_queue.stop_job, job_id)
        if stopped is None:
            return _safe_json_error("Worker job not found.", status=404)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        return web.json_response({"ok": True, "job": stopped, "queue": snap})

    async def _handle_workers_retry(self, request: web.Request) -> web.Response:
        job_id = request.match_info["id"]
        body = await self._read_json_body(request)
        resume_memory = bool(body.get("resume_memory", True))
        self.worker_queue.start()
        retried = await asyncio.to_thread(self.worker_queue.retry_job, job_id, resume_memory=resume_memory)
        if retried is None:
            return _safe_json_error("Worker job not found.", status=404)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        return web.json_response({"ok": True, "job": retried, "queue": snap})

    async def _handle_workers_memory(self, request: web.Request) -> web.Response:
        role = (request.query.get("role", "") or "").strip()
        memories = await asyncio.to_thread(self.worker_queue.store.list_memories, role=role)
        return web.json_response({"ok": True, "memories": memories})

    async def _handle_workers_memory_clear(self, request: web.Request) -> web.Response:
        raw_role = request.match_info.get("role", "")
        ok_role, role_or_err = _validate_role_param(raw_role, allow_host=False)
        if not ok_role:
            return _safe_json_error(role_or_err, status=400)
        wd = (request.query.get("working_dir", "") or "").strip()
        deleted = await asyncio.to_thread(self.worker_queue.store.clear_memory, role_or_err, wd)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        await self._broadcast("worker_queue_update", snap)
        return web.json_response({"ok": True, "role": role_or_err, "deleted": deleted, "queue": snap})

    async def _handle_list_tasks(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "tasks": self._serialize_tasks()})

    def _compute_tokens_summary_sync(self) -> dict[str, Any]:
        report, records = self._load_accounts_state()
        return self._compute_tokens_summary_for(report, records)

    async def _handle_tokens_summary(self, request: web.Request) -> web.Response:
        summary = await asyncio.to_thread(self._compute_tokens_summary_sync)
        return web.json_response({"ok": True, **summary})

    # ------------------------------------------------------------------
    # Accounts & Chrome Discovery
    # ------------------------------------------------------------------

    async def _handle_get_accounts(self, request: web.Request) -> web.Response:
        report, _ = await asyncio.to_thread(self._load_accounts_state)
        return web.json_response(
            {
                "ok": True,
                "accounts": report["accounts"],
                "kpis": report["kpis"],
                "unlinked_chrome": [cp.to_dict() for cp in report["unlinked_chrome"]],
                "updated_at": report["updated_at"],
                "updated_at_iso": report["updated_at_iso"],
                "error": report["error"],
            }
        )

    async def _handle_add_account(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        ok_role, role_or_err = _validate_role_param(str(body.get("role") or ""), allow_host=False)
        if not ok_role:
            return _safe_json_error(role_or_err, status=400)
        role = role_or_err

        raw_chrome = str(body.get("chrome_profile_dir") or "").strip()
        if raw_chrome and not _is_valid_chrome_profile_dir(raw_chrome):
            return _safe_json_error(f"Invalid Chrome profile directory: {raw_chrome!r}", status=400)

        try:
            role_dir = await asyncio.to_thread(link_role_profile, role, self.settings.profiles_dir)
        except (ValueError, OSError) as exc:
            return _safe_json_error(str(exc), status=400)

        if raw_chrome:
            self.settings.role_chrome_map[role] = raw_chrome
            await asyncio.to_thread(
                _write_settings_atomic, self.settings, self.ui_prefs, self.settings_path
            )
        self.invalidate_caches()

        start_login = bool(body.get("start_login", False))
        task_id = ""
        if start_login:
            task_id = self._start_login_thread(role, raw_chrome or "Default")

        report, _ = await asyncio.to_thread(self._load_accounts_state)
        return web.json_response(
            {
                "ok": True,
                "role": role,
                "profile_dir": str(role_dir),
                "login_started": start_login,
                "task_id": task_id,
                "accounts": report["accounts"],
                "kpis": report["kpis"],
                "chrome_profiles": [cp.to_dict() for cp in report["chrome_profiles"]],
                "unlinked_chrome": [cp.to_dict() for cp in report["unlinked_chrome"]],
            }
        )

    async def _handle_delete_account(self, request: web.Request) -> web.Response:
        raw_role = request.match_info.get("role", "")
        ok_role, role_or_err = _validate_role_param(raw_role, allow_host=False)
        if not ok_role:
            return _safe_json_error(role_or_err, status=400)
        role = role_or_err

        body = await self._read_json_body(request)
        q_del = (request.query.get("delete_files", "") or "").strip().lower()
        delete_files = q_del in ("1", "true", "yes")
        if "delete_files" in body:
            delete_files = bool(body.get("delete_files"))

        res = await asyncio.to_thread(
            unlink_role_profile,
            role,
            self.settings.profiles_dir,
            delete_files=delete_files,
        )
        removed_from_models = False
        try:
            removed_from_models = await asyncio.to_thread(
                remove_role_from_models_conf,
                role,
                self.settings.models_conf_path,
                self.settings.models_lock_path,
            )
        except (ValueError, OSError):
            pass

        removed_from_map = role in self.settings.role_chrome_map
        if removed_from_map:
            self.settings.role_chrome_map.pop(role, None)
            await asyncio.to_thread(
                _write_settings_atomic, self.settings, self.ui_prefs, self.settings_path
            )

        if not res.get("ok"):
            if removed_from_models or removed_from_map:
                res = {"ok": True, "role": role, "action": "unmapped"}
            else:
                return _safe_json_error(str(res.get("error") or "Delete account failed."), status=400)

        self.invalidate_caches()
        report, _ = await asyncio.to_thread(self._load_accounts_state)
        return web.json_response(
            {
                "ok": True,
                "role": role,
                "result": res,
                "accounts": report["accounts"],
                "kpis": report["kpis"],
                "chrome_profiles": [cp.to_dict() for cp in report["chrome_profiles"]],
                "unlinked_chrome": [cp.to_dict() for cp in report["unlinked_chrome"]],
            }
        )

    def _maybe_auto_refresh_stale_quotas(self) -> None:
        """Quietly start a background live quota refresh on startup when report is stale (>10m)."""
        agy_bin = detect_agy_bin(self.settings.agy_bin)
        if not agy_bin:
            return
        report, _ = self._load_accounts_state()
        updated_at = int(report.get("updated_at") or 0)
        age_s = (time.time() - updated_at) if updated_at > 0 else float("inf")
        if age_s > 600:
            self._start_accounts_refresh_thread(role=None, include_models="auto", source="auto_stale")

    def _start_accounts_refresh_thread(
        self,
        *,
        role: str | None = None,
        include_models: bool | str = "auto",
        source: str = "manual",
    ) -> str | None:
        with self._state_lock:
            if self._refresh_cancel is not None and not self._refresh_cancel.is_set():
                return None
            cancel_ev = threading.Event()
            self._refresh_cancel = cancel_ev

        task_id = f"refresh_{uuid.uuid4().hex[:8]}"
        label_suffix = " (auto-sync)" if source == "auto_stale" else ""
        self._register_task(
            task_id,
            "refresh_accounts",
            f"Refresh Live Quotas ({role or 'all'}){label_suffix}",
            role=role or "all",
        )
        self._emit_from_thread(
            "refresh_progress",
            {
                "status": "started",
                "done": 0,
                "total": 1 if role else 0,
                "role": role or "all",
                "message": f"Fetching live quotas ({role or 'all accounts'})…",
                "task_id": task_id,
            },
        )

        def _on_progress(done: int, total: int, cur_role: str, acc_dict: dict[str, Any]) -> None:
            self._append_task_log(
                task_id,
                f"[{done}/{total}] {cur_role}: {acc_dict.get('state') or acc_dict.get('status')}",
            )
            self.invalidate_caches()
            cur_report, cur_records = self._load_accounts_state()
            cur_summary = self._compute_tokens_summary_for(cur_report, cur_records)
            self._emit_from_thread(
                "refresh_progress",
                {
                    "status": "progress",
                    "done": done,
                    "total": total,
                    "role": cur_role,
                    "message": f"Synced {cur_role} ({done}/{total})…",
                    "accounts": cur_report["accounts"],
                    "kpis": cur_report["kpis"],
                    "token_summary": cur_summary,
                    "task_id": task_id,
                },
            )
            self._emit_from_thread("token_update", {"summary": cur_summary})

        def _worker() -> None:
            try:
                res = run_check_accounts(
                    role=role,
                    script_path=self.settings.check_accounts_script_path,
                    report_path=self.settings.accounts_report_path,
                    agy_bin=self.settings.agy_bin,
                    profiles_dir=self.settings.profiles_dir,
                    cancel_event=cancel_ev,
                    prefer_standalone_fast=True,
                    include_models=include_models,
                    on_progress=_on_progress,
                )
                self.invalidate_caches()
                report, records = self._load_accounts_state()
                if res.get("ok"):
                    if res.get("mode") == "single" and isinstance(res.get("account"), dict):
                        report = merge_single_account(report, res["account"])
                        records = list(report.get("records") or records)
                    self.token_tracker.record_quota_snapshot(records)
                    self._finish_task(task_id, "done")
                    summary = self._compute_tokens_summary_for(report, records)
                    self._emit_from_thread("token_update", {"summary": summary})
                    self._emit_from_thread(
                        "refresh_done",
                        {
                            "ok": True,
                            "role": role or "all",
                            "accounts": report["accounts"],
                            "kpis": report["kpis"],
                            "updated_at": report.get("updated_at", 0),
                            "updated_at_iso": report.get("updated_at_iso", ""),
                            "token_summary": summary,
                            "task_id": task_id,
                        },
                    )
                else:
                    err = redact_secrets(str(res.get("error") or "Refresh failed."))
                    self._finish_task(task_id, "cancelled" if res.get("cancelled") else "error", err)
                    self._emit_from_thread(
                        "refresh_done",
                        {
                            "ok": False,
                            "cancelled": bool(res.get("cancelled")),
                            "role": role or "all",
                            "error": err,
                            "task_id": task_id,
                        },
                    )
            finally:
                with self._state_lock:
                    if self._refresh_cancel is cancel_ev:
                        self._refresh_cancel = None

        threading.Thread(target=_worker, daemon=True).start()
        return task_id

    async def _handle_refresh_accounts(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        role = str(body.get("role") or "").strip() or None
        include_models: bool | str = True if body.get("include_models") is True else "auto"
        task_id = self._start_accounts_refresh_thread(
            role=role,
            include_models=include_models,
            source="manual",
        )
        if task_id is None:
            return _safe_json_error("An account refresh is already running.", status=409)
        return web.json_response({"ok": True, "task_id": task_id, "role": role or "all"})

    async def _handle_cancel_refresh(self, request: web.Request) -> web.Response:
        with self._state_lock:
            ev = self._refresh_cancel
        if ev is not None:
            ev.set()
            return web.json_response({"ok": True, "cancelled": True})
        return web.json_response({"ok": True, "cancelled": False})

    async def _handle_chrome_profiles(self, request: web.Request) -> web.Response:
        profiles = await asyncio.to_thread(self._load_chrome_profiles)
        return web.json_response({"ok": True, "profiles": [cp.to_dict() for cp in profiles]})

    def _start_login_thread(self, role: str, chrome_profile_dir: str) -> str:
        with self._state_lock:
            if self._login_cancel is not None:
                self._login_cancel.set()
            cancel_ev = threading.Event()
            self._login_cancel = cancel_ev

        task_id = f"login_{uuid.uuid4().hex[:8]}"
        self._register_task(task_id, "login", f"agy login · {role}", role=role)

        def _on_line(line: str) -> None:
            clean = redact_secrets(line)
            self._append_task_log(task_id, clean)
            self._emit_from_thread(
                "login_log",
                {"task_id": task_id, "role": role, "chrome_profile_dir": chrome_profile_dir, "line": clean},
            )

        def _worker() -> None:
            try:
                res = run_agy_login(
                    agy_bin=self.settings.agy_bin,
                    role=role,
                    profiles_dir=self.settings.profiles_dir,
                    chrome_profile_dir=chrome_profile_dir,
                    chrome_bin=self.settings.chrome_bin,
                    chrome_config_dir=self.settings.chrome_config_dir,
                    on_line=_on_line,
                    cancel_event=cancel_ev,
                )
                status = "done" if res.get("ok") else ("cancelled" if res.get("cancelled") else "error")
                self._finish_task(task_id, status, str(res.get("error") or ""))
                self._emit_from_thread(
                    "login_done",
                    {
                        "ok": bool(res.get("ok")),
                        "task_id": task_id,
                        "role": role,
                        "chrome_profile_dir": chrome_profile_dir,
                        "needs_verification": bool(res.get("needs_verification")),
                        "verification_url": str(res.get("verification_url") or ""),
                        "cancelled": bool(res.get("cancelled")),
                        "error": redact_secrets(str(res.get("error") or "")),
                    },
                )
            finally:
                with self._state_lock:
                    if self._login_cancel is cancel_ev:
                        self._login_cancel = None

        threading.Thread(target=_worker, daemon=True).start()
        return task_id

    async def _handle_link_account(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        role = str(body.get("role") or "").strip()
        chrome_profile_dir = str(body.get("chrome_profile_dir") or "Default").strip()
        if not role:
            return _safe_json_error("role is required.", status=400)
        try:
            role_dir = await asyncio.to_thread(link_role_profile, role, self.settings.profiles_dir)
        except (ValueError, OSError) as exc:
            return _safe_json_error(str(exc), status=400)

        self.settings.role_chrome_map[role] = chrome_profile_dir
        await asyncio.to_thread(
            _write_settings_atomic, self.settings, self.ui_prefs, self.settings_path
        )
        self.invalidate_caches()
        task_id = self._start_login_thread(role, chrome_profile_dir)
        return web.json_response(
            {
                "ok": True,
                "role": role,
                "profile_dir": str(role_dir),
                "chrome_profile_dir": chrome_profile_dir,
                "task_id": task_id,
            }
        )

    async def _handle_verify_open(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        url = str(body.get("url") or "").strip()
        chrome_profile_dir = str(body.get("chrome_profile_dir") or "Default").strip()
        res = open_url_in_chrome(
            url,
            profile_dir=chrome_profile_dir,
            chrome_bin=self.settings.chrome_bin,
            chrome_config_dir=self.settings.chrome_config_dir,
        )
        if not res.get("ok"):
            return _safe_json_error(str(res.get("error") or "Failed to open URL."), status=400)
        return web.json_response(res)

    async def _handle_retry_login(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        role = str(body.get("role") or "").strip()
        chrome_profile_dir = str(
            body.get("chrome_profile_dir") or self.settings.role_chrome_map.get(role) or "Default"
        ).strip()
        if not role:
            return _safe_json_error("role is required.", status=400)
        task_id = self._start_login_thread(role, chrome_profile_dir)
        return web.json_response(
            {"ok": True, "role": role, "chrome_profile_dir": chrome_profile_dir, "task_id": task_id}
        )

    async def _handle_cancel_login(self, request: web.Request) -> web.Response:
        with self._state_lock:
            ev = self._login_cancel
        if ev is not None:
            ev.set()
            return web.json_response({"ok": True, "cancelled": True})
        return web.json_response({"ok": True, "cancelled": False})

    async def _handle_unlink_account(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        role = str(body.get("role") or "").strip()
        delete_files = bool(body.get("delete_files", False))
        if not role:
            return _safe_json_error("role is required.", status=400)
        res = await asyncio.to_thread(
            unlink_role_profile, role, self.settings.profiles_dir, delete_files=delete_files
        )
        if not res.get("ok"):
            return _safe_json_error(str(res.get("error") or "Unlink failed."), status=400)
        try:
            await asyncio.to_thread(
                remove_role_from_models_conf,
                role,
                self.settings.models_conf_path,
                self.settings.models_lock_path,
            )
        except (ValueError, OSError):
            pass
        if role in self.settings.role_chrome_map:
            self.settings.role_chrome_map.pop(role, None)
            await asyncio.to_thread(
                _write_settings_atomic, self.settings, self.ui_prefs, self.settings_path
            )
        self.invalidate_caches()
        return web.json_response(res)

    # ------------------------------------------------------------------
    # Models Store
    # ------------------------------------------------------------------

    def _gather_models_payload(self) -> dict[str, Any]:
        assignments = load_models_dict(self.settings.models_conf_path)
        _, records = self._load_accounts_state()
        return {
            "ok": True,
            "assignments": assignments,
            "records": [
                {
                    "role": rec.role,
                    "squad": rec.squad,
                    "email": rec.email,
                    "tier": rec.tier,
                    "state": rec.state,
                    "model_options": [
                        opt.to_dict()
                        for opt in rec.model_options(assignments.get(rec.role, {}).get("model", ""))
                    ],
                }
                for rec in records
            ],
            "canonical_models": list(CANONICAL_MODELS),
            "efforts": list(ALLOWED_EFFORTS),
            "effort_hints": dict(EFFORT_HINTS),
        }

    async def _handle_get_models(self, request: web.Request) -> web.Response:
        payload = await asyncio.to_thread(self._gather_models_payload)
        return web.json_response(payload)

    async def _handle_put_models(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        raw_updates = body.get("updates")
        if raw_updates is None:
            return _safe_json_error("Missing 'updates' payload.", status=400)

        normalized: list[tuple[str, str, str]] = []
        if isinstance(raw_updates, list):
            for item in raw_updates:
                if not isinstance(item, dict):
                    return _safe_json_error("Each update item must be an object.", status=400)
                normalized.append(
                    (
                        str(item.get("role") or ""),
                        str(item.get("model") or ""),
                        str(item.get("effort") or ""),
                    )
                )
        elif isinstance(raw_updates, dict):
            pass  # save_models_conf handles dict shape directly
        else:
            return _safe_json_error("'updates' must be a list or object.", status=400)

        try:
            res = await asyncio.to_thread(
                save_models_conf,
                normalized if isinstance(raw_updates, list) else raw_updates,
                self.settings.models_conf_path,
                self.settings.models_lock_path,
            )
        except (ValueError, OSError) as exc:
            return _safe_json_error(str(exc), status=400)
        assignments = await asyncio.to_thread(load_models_dict, self.settings.models_conf_path)
        return web.json_response({**res, "assignments": assignments})

    # ------------------------------------------------------------------
    # Team Chat Bus
    # ------------------------------------------------------------------

    async def _handle_team_channels(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "channels": self.chat_bus.list_channels()})

    def _query_team_messages_sync(
        self,
        channel: str,
        limit: int,
        msg_type: str | None,
        q: str,
    ) -> list[dict[str, Any]]:
        self.chat_bus.sync_legacy_log()
        messages = self.chat_bus.query(channel=channel, limit=limit, msg_type=msg_type, search=q)
        if messages:
            self._last_bus_id = max(self._last_bus_id, max(m.id for m in messages))
        return [m.to_dict() for m in messages]

    async def _handle_get_team_messages(self, request: web.Request) -> web.Response:
        channel = request.query.get("channel", "all")
        msg_type = request.query.get("msg_type") or None
        q = request.query.get("q", "")
        try:
            limit = int(request.query.get("limit", "150"))
        except ValueError:
            limit = 150
        messages = await asyncio.to_thread(self._query_team_messages_sync, channel, limit, msg_type, q)
        return web.json_response({"ok": True, "messages": messages})

    async def _handle_post_team_message(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        blk = await asyncio.to_thread(
            self._check_safety_sync, str(body.get("content") or ""), source="team_chat"
        )
        if blk is not None:
            return web.json_response(blk, status=403)
        try:
            msg = await asyncio.to_thread(
                self.chat_bus.post,
                sender=str(body.get("sender") or self.settings.default_chat_sender),
                recipient=str(body.get("recipient") or "all"),
                content=str(body.get("content") or ""),
                channel=str(body.get("channel") or ""),
                msg_type=str(body.get("msg_type") or "chat"),
                parent_id=body.get("parent_id"),
                mirror_to_legacy=True,
            )
        except (ValueError, OSError) as exc:
            return _safe_json_error(str(exc), status=400)
        msg_dict = msg.to_dict()
        self._last_bus_id = max(self._last_bus_id, msg.id)
        await self._broadcast("team_message", msg_dict)
        return web.json_response({"ok": True, "message": msg_dict}, status=201)

    # ------------------------------------------------------------------
    # Settings, MCP & Rules, File links, Shutdown
    # ------------------------------------------------------------------

    async def _handle_get_settings(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "settings": self._settings_payload()})

    async def _handle_put_settings(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        merged = settings_to_dict(self.settings)
        for key in list(merged.keys()):
            if key in body:
                merged[key] = body[key]
        updated_settings = settings_from_dict(merged)
        updated_prefs = dict(self.ui_prefs)
        for key in (
            "chat_width",
            "font_size",
            "execution_policy",
            "show_landing",
            "fast_chat_mode",
            "max_concurrent_workers",
            "ui_lang",
            "adaptive_concurrency",
            "auto_failover",
            "desktop_notifications",
            "sound_notifications",
        ):
            if key in body:
                updated_prefs[key] = body[key]
        updated_prefs = _clean_ui_prefs(updated_prefs)

        await asyncio.to_thread(_write_settings_atomic, updated_settings, updated_prefs, self.settings_path)
        self.settings = updated_settings
        self.ui_prefs = updated_prefs
        if "max_concurrent_workers" in body:
            await asyncio.to_thread(
                self.worker_queue.set_max_concurrent,
                int(updated_prefs.get("max_concurrent_workers", 1)),
            )
        if "adaptive_concurrency" in body:
            await asyncio.to_thread(
                self.worker_queue.set_adaptive_concurrency,
                bool(updated_prefs.get("adaptive_concurrency", False)),
            )
        if "auto_failover" in body:
            await asyncio.to_thread(
                self.worker_queue.set_auto_failover,
                bool(updated_prefs.get("auto_failover", True)),
            )
        if "desktop_notifications" in body:
            await asyncio.to_thread(
                self.worker_queue.set_desktop_notifications,
                bool(updated_prefs.get("desktop_notifications", True)),
            )
        self.session_pool.configure_context(
            auto_approve=(updated_prefs.get("execution_policy", "auto") == "auto"),
            settings_path=self.settings_path,
            web_base_url=self.base_url if self.bound_port else "",
            session_token=self.session_token,
        )
        self.invalidate_caches()
        payload = self._settings_payload()
        await self._broadcast("settings_updated", payload)
        return web.json_response({"ok": True, "settings": payload})

    async def _handle_auto_detect(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "agy_bin": detect_agy_bin(self.settings.agy_bin),
                "chrome_bin": detect_chrome_bin(self.settings.chrome_bin),
                "group_bin": detect_group_bin(self.settings.group_bin),
            }
        )

    def _gather_mcp_and_rules_sync(self) -> dict[str, Any]:
        bridge = get_bridge_status(
            self.settings.profiles_dir,
            self.settings.data_dir,
            self.settings.worker_lock_path,
            self.settings.worker_meta_path,
        )
        mcp_cfg = inspect_mcp_config()
        return {
            "ok": True,
            "bridge_status": bridge,
            "mcp_config": mcp_cfg,
            "rules_files": self._collect_rules_files(),
        }

    async def _handle_mcp_and_rules(self, request: web.Request) -> web.Response:
        payload = await asyncio.to_thread(self._gather_mcp_and_rules_sync)
        return web.json_response(payload)

    async def _handle_open_file(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        url = str(body.get("url") or "").strip()
        if not url or any(ch in url for ch in ("\x00", "\r", "\n")):
            return _safe_json_error("Invalid file URL.", status=400)
        parsed = urlparse(url)
        if parsed.scheme.lower() != "file":
            return _safe_json_error("Only file:// URLs are allowed.", status=400)
        if parsed.netloc not in ("", "localhost"):
            return _safe_json_error("Remote file hosts are not allowed.", status=400)
        local_path = Path(unquote(parsed.path)).expanduser()
        if "\x00" in str(local_path) or not local_path.exists():
            return _safe_json_error(f"File not found: {local_path}", status=404)
        resolved = local_path.resolve()
        try:
            proc = subprocess.Popen(
                ["xdg-open", str(resolved)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            return _safe_json_error(f"Failed to launch xdg-open: {exc}", status=500)
        return web.json_response({"ok": True, "path": str(resolved), "pid": proc.pid})

    async def _handle_shutdown(self, request: web.Request) -> web.Response:
        self._shutdown_requested = True
        self.shutdown_event.set()
        return web.json_response({"ok": True, "shutting_down": True})

    # ------------------------------------------------------------------
    # v2.5 Upgrades: Hardware Guard, Smart Routing, Uploads, Search,
    # Edit/Branch/Export, Analytics, Worktree Diff/Merge, Playbooks,
    # Automations, Interactive MCP/Rules & Portable Settings Backup
    # ------------------------------------------------------------------

    async def _handle_system_resources(self, request: web.Request) -> web.Response:
        payload = await asyncio.to_thread(self._system_resources_payload)
        return web.json_response({"ok": True, **payload})

    async def _handle_doctor_scan(self, request: web.Request) -> web.Response:
        report = await asyncio.to_thread(
            scan_dependencies,
            preferred_chrome=self.settings.chrome_bin,
            preferred_agy=self.settings.agy_bin,
        )
        return web.json_response(report)

    async def _handle_doctor_install(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            return _safe_json_error("Invalid JSON payload", status=400)
        if not isinstance(body, dict):
            return _safe_json_error("JSON body must be an object", status=400)
        tool_id = str(body.get("tool_id") or "").strip().lower()
        consent_approved = body.get("consent_approved") is True
        if not tool_id:
            return _safe_json_error("tool_id is required", status=400)
        result = await asyncio.to_thread(
            install_dependency,
            tool_id,
            consent_approved=consent_approved,
            preferred_chrome=self.settings.chrome_bin,
            preferred_agy=self.settings.agy_bin,
        )
        if result.get("consent_required"):
            return web.json_response(result, status=400)
        if result.get("ok"):
            await self._broadcast("doctor_updated", result)
            return web.json_response(result, status=200)
        status = 400 if result.get("manual_required") or "Unknown tool_id" in str(result.get("error", "")) else 500
        return web.json_response(result, status=status)

    async def _handle_pick_best_account(self, request: web.Request) -> web.Response:
        model = (request.query.get("model", "") or "").strip()
        prefer = (request.query.get("prefer", "") or "").strip()
        _, records = await asyncio.to_thread(self._load_accounts_state)
        result = pick_best_account(records, requested_model=model, prefer_role=prefer, allow_host=True)
        return web.json_response(result)

    async def _handle_workspaces_browse(self, request: web.Request) -> web.Response:
        raw_path = (request.query.get("path", "") or "").strip()
        result = await asyncio.to_thread(browse_directories, raw_path)
        status = 200 if result.get("ok") else 400
        return web.json_response(result, status=status)

    async def _handle_upload_file(self, request: web.Request) -> web.Response:
        filename = ""
        mime_type = ""
        data_bytes = b""

        ctype = (request.content_type or "").lower()
        if ctype.startswith("multipart/"):
            reader = await request.multipart()
            file_part = None
            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.filename or part.name in ("file", "attachment", "upload"):
                    file_part = part
                    break
                # Drain any non-file form field safely
                while await part.read_chunk(size=16384):
                    pass
            if file_part is None:
                return _safe_json_error("No file part received.", status=400)
            filename = str(file_part.filename or "upload.bin")
            mime_type = str(file_part.headers.get("Content-Type") or "")
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = await file_part.read_chunk(size=65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_UPLOAD_BYTES:
                    return _safe_json_error("Uploaded file exceeds 10 MB limit.", status=413)
                chunks.append(chunk)
            data_bytes = b"".join(chunks)
        else:
            body = await self._read_json_body(request)
            filename = str(body.get("filename") or "upload.bin")
            mime_type = str(body.get("mime_type") or "")
            b64 = str(body.get("content_base64") or "")
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                data_bytes = base64.b64decode(b64, validate=True)
            except (ValueError, TypeError):
                return _safe_json_error("Invalid base64 upload payload.", status=400)
            if len(data_bytes) > _MAX_UPLOAD_BYTES:
                return _safe_json_error("Uploaded file exceeds 10 MB limit.", status=413)

        if not data_bytes:
            return _safe_json_error("Empty upload payload.", status=400)

        base_name = Path(filename).name
        safe_name = _SAFE_UPLOAD_FILENAME_RE.sub("_", base_name).strip("._-") or "file.bin"
        ext = Path(safe_name).suffix.lower()
        att_id = f"att_{uuid.uuid4().hex[:10]}"
        stored_name = f"{att_id}_{safe_name[:64]}"
        target = (self.uploads_dir / stored_name).resolve()
        if not target.is_relative_to(self.uploads_dir.resolve()):
            return _safe_json_error("Invalid upload path.", status=400)

        await asyncio.to_thread(target.write_bytes, data_bytes)
        guessed_mime = mime_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        is_image = ext in _IMAGE_EXTS or guessed_mime.startswith("image/")
        attachment = {
            "id": att_id,
            "filename": safe_name,
            "stored_name": stored_name,
            "mime_type": guessed_mime,
            "size": len(data_bytes),
            "is_image": is_image,
            "url": f"/api/uploads/{stored_name}",
            "path": str(target),
        }
        return web.json_response({"ok": True, "attachment": attachment}, status=201)

    async def _handle_get_upload(self, request: web.Request) -> web.StreamResponse:
        name = str(request.match_info.get("name") or "")
        if not name or "/" in name or "\\" in name or ".." in name or "\x00" in name:
            return _safe_json_error("Invalid attachment name.", status=400)
        base = self.uploads_dir.resolve()
        target = (base / name).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            return _safe_json_error("Attachment not found.", status=404)
        resp = web.FileResponse(target)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    async def _handle_edit_message(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        msg_id = request.match_info["msg_id"]
        body = await self._read_json_body(request)
        new_content = str(body.get("content") or "").strip()
        regenerate = bool(body.get("regenerate", True))

        await self._cancel_active_turn(conv_id)
        target = await asyncio.to_thread(self.token_tracker.get_message, conv_id, msg_id)
        if target is None:
            return _safe_json_error("Message not found.", status=404)

        if not new_content:
            new_content = str(target.get("content") or "").strip()
        if not new_content:
            return _safe_json_error("Edited content must be non-empty.", status=400)

        deleted_count = await asyncio.to_thread(self.token_tracker.delete_messages_from, conv_id, msg_id)
        if not regenerate:
            saved = await asyncio.to_thread(
                self.token_tracker.add_turn,
                conv_id,
                role=target["role"],
                content=new_content,
                model=target.get("model", ""),
                effort=target.get("effort", ""),
                attachments=target.get("attachments") or [],
            )
            return web.json_response({"ok": True, "deleted_count": deleted_count, "message": saved})

        raw_att = body.get("attachments")
        send_body = {
            "content": new_content,
            "model": body.get("model") or target.get("model"),
            "effort": body.get("effort") or target.get("effort"),
            "role": body.get("role") or "auto",
            "attachments": raw_att if isinstance(raw_att, list) else (target.get("attachments") or []),
            "working_dir": body.get("working_dir") or "",
        }
        prep = await asyncio.to_thread(self._prepare_send_message_sync, conv_id, send_body)
        if not prep.get("ok"):
            return _safe_json_error(str(prep.get("error") or "Regenerate failed."), status=int(prep.get("status", 400)))

        user_msg = prep["user_msg"]
        turn_id = prep["turn_id"]
        role = prep["role"]
        await self._broadcast("chat_message", {"conversation_id": conv_id, "message": user_msg})
        cancel_event = threading.Event()
        task_id = f"chat_{turn_id}"
        self._register_task(task_id, "ai_turn", f"AI Turn · {role}", role=role, conversation_id=conv_id)
        with self._state_lock:
            self._active_turns[conv_id] = {
                "turn_id": turn_id,
                "task_id": task_id,
                "cancel_event": cancel_event,
                "proc": None,
            }
        threading.Thread(
            target=self._run_ai_turn_thread,
            kwargs={
                "conv_id": conv_id,
                "turn_id": turn_id,
                "task_id": task_id,
                "prompt": prep["content"],
                "role": role,
                "model": prep["model"],
                "cli_model": prep["cli_model"],
                "effort": prep["effort"],
                "working_dir": prep.get("working_dir", ""),
                "continue_session": False,
                "fast_mode": prep["fast_mode"],
                "agy_conv_id": "",
                "cancel_event": cancel_event,
            },
            daemon=True,
        ).start()
        return web.json_response(
            {
                "ok": True,
                "deleted_count": deleted_count,
                "user_message": user_msg,
                "turn_id": turn_id,
                "assistant_message_id": turn_id,
            }
        )

    async def _handle_branch_conversation(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        body = await self._read_json_body(request)
        up_to = str(body.get("up_to_message_id") or "").strip()
        title = str(body.get("title") or "").strip()
        branched = await asyncio.to_thread(
            self.token_tracker.branch_conversation,
            conv_id,
            up_to,
            title=title,
        )
        if branched is None:
            return _safe_json_error("Conversation not found.", status=404)
        msgs = await asyncio.to_thread(self.token_tracker.get_messages, branched["id"])
        return web.json_response({"ok": True, "conversation": branched, "messages": msgs}, status=201)

    async def _handle_export_conversation(self, request: web.Request) -> web.Response:
        conv_id = request.match_info["id"]
        fmt = (request.query.get("format", "md") or "md").strip().lower()
        exported = await asyncio.to_thread(self.token_tracker.export_conversation, conv_id, fmt)
        if exported is None:
            return _safe_json_error("Conversation not found.", status=404)
        filename, content_type, body_text = exported
        return web.Response(
            text=body_text,
            headers={
                "Content-Type": content_type,
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    async def _handle_global_search(self, request: web.Request) -> web.Response:
        q = (request.query.get("q", "") or "").strip()
        if not q:
            return web.json_response(
                {"ok": True, "query": "", "conversations": [], "messages": [], "team": [], "memories": []}
            )

        def _search_sync() -> dict[str, Any]:
            base = self.token_tracker.global_search(q, limit=25)
            team_hits = [m.to_dict() for m in self.chat_bus.query(channel="all", search=q, limit=20)]
            q_low = q.lower()
            mem_hits = [
                m
                for m in self.worker_queue.store.list_memories()
                if q_low in (m.get("role", "") + " " + m.get("summary", "") + " " + m.get("working_dir", "")).lower()
            ][:15]
            return {
                "ok": True,
                "query": q,
                "conversations": base["conversations"],
                "messages": base["messages"],
                "team": team_hits,
                "memories": mem_hits,
            }

        res = await asyncio.to_thread(_search_sync)
        return web.json_response(res)

    async def _handle_tokens_analytics(self, request: web.Request) -> web.Response:
        try:
            days = int(request.query.get("days", "14"))
        except ValueError:
            days = 14

        def _analytics_sync() -> dict[str, Any]:
            _, records = self._load_accounts_state()
            default_profiles = (Path.home() / ".agy-profiles").resolve()
            try:
                is_real = self.settings.profiles_dir.expanduser().resolve() == default_profiles
            except OSError:
                is_real = False
            return self.token_tracker.compute_daily_analytics(
                records,
                days=days,
                profiles_dir=self.settings.profiles_dir,
                host_home=Path.home() if is_real else None,
                fast_home_base=self.settings.data_dir / "fast-homes",
            )

        res = await asyncio.to_thread(_analytics_sync)
        return web.json_response({"ok": True, **res})

    async def _handle_workers_diff(self, request: web.Request) -> web.Response:
        job_id = request.match_info["id"]
        res = await asyncio.to_thread(self.worker_queue.get_job_diff, job_id)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_workers_merge(self, request: web.Request) -> web.Response:
        job_id = request.match_info["id"]
        body = await self._read_json_body(request)
        cleanup = bool(body.get("cleanup", True))
        res = await asyncio.to_thread(self.worker_queue.merge_job_worktree, job_id, cleanup=cleanup)
        return web.json_response(res, status=200 if res.get("ok") else 409)

    async def _handle_workers_discard(self, request: web.Request) -> web.Response:
        job_id = request.match_info["id"]
        res = await asyncio.to_thread(self.worker_queue.discard_job_worktree, job_id)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_workers_memory_update(self, request: web.Request) -> web.Response:
        raw_role = request.match_info.get("role", "")
        ok_role, role_or_err = _validate_role_param(raw_role, allow_host=False)
        if not ok_role:
            return _safe_json_error(role_or_err, status=400)
        body = await self._read_json_body(request)
        wd = str(body.get("working_dir") or "").strip()
        summary = str(body.get("summary") or "")
        updated = await asyncio.to_thread(self.worker_queue.store.update_memory_summary, role_or_err, wd, summary)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        await self._broadcast("worker_queue_update", snap)
        return web.json_response({"ok": True, "memory": updated, "queue": snap})

    async def _handle_workers_memory_transfer(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        ok_from, from_role = _validate_role_param(str(body.get("from_role") or ""), allow_host=False)
        ok_to, to_role = _validate_role_param(str(body.get("to_role") or ""), allow_host=False)
        if not ok_from:
            return _safe_json_error(from_role, status=400)
        if not ok_to:
            return _safe_json_error(to_role, status=400)
        wd = str(body.get("working_dir") or "").strip()
        transferred = await asyncio.to_thread(self.worker_queue.store.transfer_memory, from_role, to_role, wd)
        if transferred is None:
            return _safe_json_error(f"No saved memory found for role '{from_role}'.", status=404)
        snap = await asyncio.to_thread(self.worker_queue.snapshot, limit=40)
        await self._broadcast("worker_queue_update", snap)
        return web.json_response({"ok": True, "memory": transferred, "queue": snap})

    async def _handle_get_playbooks(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "playbooks": self.automation_store.list_playbooks()})

    def _run_playbook_sync(
        self,
        playbook_id: str,
        *,
        topic: str = "",
        working_dir: str = "",
        use_worktree: bool | None = None,
        parallel: bool | None = None,
    ) -> dict[str, Any]:
        expanded = self.automation_store.expand_playbook(
            playbook_id,
            topic=topic,
            working_dir=working_dir,
            use_worktree=use_worktree,
        )
        want_par = expanded["parallel"] if parallel is None else bool(parallel)
        if want_par and self.worker_queue.get_max_concurrent() < 2:
            self.worker_queue.set_max_concurrent(2)
        self.worker_queue.start()
        valid_steps = [s for s in expanded["steps"] if (self.settings.profiles_dir / s["role"]).is_dir()]
        if not valid_steps:
            raise ValueError("None of the playbook roles exist in profiles_dir.")
        jobs = self.worker_queue.enqueue_dag(
            valid_steps,
            working_dir=working_dir,
            use_worktree=bool(expanded["use_worktree"]),
        )
        return {"ok": True, "playbook_id": playbook_id, "jobs": jobs, "queue": self.worker_queue.snapshot(limit=40)}

    async def _handle_run_playbook(self, request: web.Request) -> web.Response:
        pb_id = request.match_info["id"]
        body = await self._read_json_body(request)
        try:
            res = await asyncio.to_thread(
                self._run_playbook_sync,
                pb_id,
                topic=str(body.get("topic") or ""),
                working_dir=str(body.get("working_dir") or ""),
                use_worktree=body.get("use_worktree") if "use_worktree" in body else None,
                parallel=body.get("parallel") if "parallel" in body else None,
            )
        except ValueError as exc:
            return _safe_json_error(str(exc), status=400)
        return web.json_response(res, status=201)

    def _execute_automation_sync(self, auto: dict[str, Any]) -> dict[str, Any]:
        kind = str(auto.get("kind") or "")
        payload = auto.get("payload") if isinstance(auto.get("payload"), dict) else {}
        if kind == "refresh_quotas":
            role = str(payload.get("role") or "").strip() or None
            tid = self._start_accounts_refresh_thread(role=role, include_models="auto", source="automation")
            return {"ok": True, "task_id": tid or "already_running"}
        if kind == "playbook":
            return self._run_playbook_sync(
                str(payload.get("playbook_id") or "security_audit"),
                topic=str(payload.get("topic") or auto.get("name") or ""),
                working_dir=str(payload.get("working_dir") or ""),
                use_worktree=bool(payload.get("use_worktree", False)),
            )
        if kind == "worker_job":
            self.worker_queue.start()
            job = self.worker_queue.enqueue(
                role=str(payload.get("role") or "architect"),
                task=str(payload.get("task") or auto.get("name") or "Scheduled check"),
                working_dir=str(payload.get("working_dir") or ""),
                use_worktree=bool(payload.get("use_worktree", False)),
            )
            return {"ok": True, "job": job}
        return {"ok": False, "error": f"Unknown automation kind: {kind}"}

    async def _handle_list_automations(self, request: web.Request) -> web.Response:
        items = await asyncio.to_thread(self.automation_store.list_automations)
        return web.json_response({"ok": True, "automations": items})

    async def _handle_create_automation(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        try:
            item = await asyncio.to_thread(
                self.automation_store.create_automation,
                name=str(body.get("name") or ""),
                kind=str(body.get("kind") or "refresh_quotas"),
                schedule_type=str(body.get("schedule_type") or "interval"),
                interval_minutes=int(body.get("interval_minutes") or 60),
                daily_hhmm=str(body.get("daily_hhmm") or "09:00"),
                payload=body.get("payload") if isinstance(body.get("payload"), dict) else {},
                enabled=bool(body.get("enabled", True)),
            )
        except ValueError as exc:
            return _safe_json_error(str(exc), status=400)
        return web.json_response({"ok": True, "automation": item}, status=201)

    async def _handle_update_automation(self, request: web.Request) -> web.Response:
        auto_id = request.match_info["id"]
        body = await self._read_json_body(request)
        updated = await asyncio.to_thread(self.automation_store.update_automation, auto_id, **body)
        if updated is None:
            return _safe_json_error("Automation not found.", status=404)
        return web.json_response({"ok": True, "automation": updated})

    async def _handle_delete_automation(self, request: web.Request) -> web.Response:
        auto_id = request.match_info["id"]
        deleted = await asyncio.to_thread(self.automation_store.delete_automation, auto_id)
        if not deleted:
            return _safe_json_error("Automation not found.", status=404)
        return web.json_response({"ok": True, "id": auto_id})

    async def _handle_run_automation(self, request: web.Request) -> web.Response:
        auto_id = request.match_info["id"]
        res = await asyncio.to_thread(self.automation_scheduler.run_now, auto_id)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_mcp_toggle(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        name = str(body.get("name") or "").strip()
        enabled = bool(body.get("enabled", True))
        cfg_path = Path(body["config_path"]).expanduser() if body.get("config_path") else None
        res = await asyncio.to_thread(toggle_mcp_server, name, enabled, cfg_path)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_mcp_upsert(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        name = str(body.get("name") or "").strip()
        command = str(body.get("command") or "").strip()
        args = body.get("args") if isinstance(body.get("args"), list) else []
        env = body.get("env") if isinstance(body.get("env"), dict) else {}
        cfg_path = Path(body["config_path"]).expanduser() if body.get("config_path") else None
        res = await asyncio.to_thread(upsert_mcp_server, name, command, args, env, cfg_path)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_mcp_delete(self, request: web.Request) -> web.Response:
        name = str(request.match_info.get("name") or "").strip()
        res = await asyncio.to_thread(delete_mcp_server, name)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_save_rule_file(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        path = str(body.get("path") or "").strip()
        content = str(body.get("content") or "")
        allowed_roots = [
            self.settings.profiles_dir / "shared",
            self.settings.profiles_dir,
            self.settings.data_dir / "fast-homes",
        ]
        res = await asyncio.to_thread(save_rule_file, path, content, allowed_roots=allowed_roots)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_export_settings(self, request: web.Request) -> web.Response:
        bundle = {
            "version": __version__,
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "note": "Portable tonytak Control Center bundle (ZERO OAuth tokens or secrets included).",
            "settings": self._settings_payload(),
            "models_conf": await asyncio.to_thread(load_models_dict, self.settings.models_conf_path),
            "automations": await asyncio.to_thread(self.automation_store.list_automations),
        }
        return web.json_response({"ok": True, "bundle": bundle})

    async def _handle_import_settings(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        bundle = body.get("bundle") if isinstance(body.get("bundle"), dict) else body
        imported_counts = {"settings": False, "models": 0, "automations": 0}

        raw_settings = bundle.get("settings")
        if isinstance(raw_settings, dict):
            merged = settings_to_dict(self.settings)
            for k in (
                "default_ai_model",
                "default_ai_effort",
                "default_chat_sender",
                "poll_interval_ms",
                "theme",
            ):
                if k in raw_settings:
                    merged[k] = raw_settings[k]
            updated_settings = settings_from_dict(merged)
            updated_prefs = dict(self.ui_prefs)
            for k in _DEFAULT_UI_PREFS:
                if k in raw_settings:
                    updated_prefs[k] = raw_settings[k]
            updated_prefs = _clean_ui_prefs(updated_prefs)
            await asyncio.to_thread(_write_settings_atomic, updated_settings, updated_prefs, self.settings_path)
            self.settings = updated_settings
            self.ui_prefs = updated_prefs
            imported_counts["settings"] = True

        raw_models = bundle.get("models_conf")
        if isinstance(raw_models, dict) and raw_models:
            clean_map = {}
            for role, cfg in raw_models.items():
                if isinstance(cfg, dict) and cfg.get("model"):
                    clean_map[str(role)] = {"model": str(cfg["model"]), "effort": str(cfg.get("effort") or "High")}
            if clean_map:
                try:
                    await asyncio.to_thread(
                        save_models_conf,
                        clean_map,
                        self.settings.models_conf_path,
                        self.settings.models_lock_path,
                    )
                    imported_counts["models"] = len(clean_map)
                except (ValueError, OSError):
                    pass

        raw_autos = bundle.get("automations")
        if isinstance(raw_autos, list):
            for item in raw_autos[:50]:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                try:
                    await asyncio.to_thread(
                        self.automation_store.create_automation,
                        name=str(item["name"]),
                        kind=str(item.get("kind") or "refresh_quotas"),
                        schedule_type=str(item.get("schedule_type") or "interval"),
                        interval_minutes=int(item.get("interval_minutes") or 60),
                        daily_hhmm=str(item.get("daily_hhmm") or "09:00"),
                        payload=item.get("payload") if isinstance(item.get("payload"), dict) else {},
                        enabled=bool(item.get("enabled", True)),
                    )
                    imported_counts["automations"] += 1
                except ValueError:
                    continue

        await self._broadcast("settings_updated", self._settings_payload())
        return web.json_response({"ok": True, "imported": imported_counts, "settings": self._settings_payload()})

    # ------------------------------------------------------------------
    # Voice Recording STT, AgRemote Auth Gate, Profile & Remote Control
    # ------------------------------------------------------------------

    async def _handle_voice_transcribe(self, request: web.Request) -> web.Response:
        filename = "voice.webm"
        mime_type = "audio/webm"
        lang = "auto"
        data_bytes = b""

        ctype = (request.content_type or "").lower()
        if ctype.startswith("multipart/"):
            reader = await request.multipart()
            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.name == "lang":
                    raw_lang = await part.read(decode=True)
                    lang = raw_lang.decode("utf-8", errors="ignore").strip()[:16] or "auto"
                elif part.filename or part.name in ("audio", "file"):
                    filename = str(part.filename or filename)
                    mime_type = str(part.headers.get("Content-Type") or mime_type)
                    chunks: list[bytes] = []
                    total = 0
                    while True:
                        chunk = await part.read_chunk(size=65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > _MAX_VOICE_BYTES:
                            return _safe_json_error("Voice recording exceeds 15 MB limit.", status=413)
                        chunks.append(chunk)
                    data_bytes = b"".join(chunks)
                else:
                    while await part.read_chunk(size=16384):
                        pass
        else:
            body = await self._read_json_body(request)
            filename = str(body.get("filename") or filename)
            mime_type = str(body.get("mime_type") or mime_type)
            lang = str(body.get("lang") or "auto").strip()[:16] or "auto"
            b64 = str(body.get("content_base64") or "")
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                data_bytes = base64.b64decode(b64, validate=True)
            except (ValueError, TypeError):
                return _safe_json_error("Invalid base64 audio payload.", status=400)
            if len(data_bytes) > _MAX_VOICE_BYTES:
                return _safe_json_error("Voice recording exceeds 15 MB limit.", status=413)

        if not data_bytes:
            return _safe_json_error("Empty audio recording.", status=400)

        base_name = Path(filename).name
        safe_name = _SAFE_UPLOAD_FILENAME_RE.sub("_", base_name).strip("._-") or "voice.webm"
        ext = Path(safe_name).suffix.lower()
        if ext not in _AUDIO_EXTS:
            safe_name = f"{safe_name}.webm"
        att_id = f"aud_{uuid.uuid4().hex[:10]}"
        stored_name = f"{att_id}_{safe_name[:64]}"
        target = (self.uploads_dir / stored_name).resolve()
        if not target.is_relative_to(self.uploads_dir.resolve()):
            return _safe_json_error("Invalid audio path.", status=400)
        await asyncio.to_thread(target.write_bytes, data_bytes)

        attachment = {
            "id": att_id,
            "filename": safe_name,
            "stored_name": stored_name,
            "mime_type": mime_type or "audio/webm",
            "size": len(data_bytes),
            "is_image": False,
            "is_audio": True,
            "url": f"/api/uploads/{stored_name}",
            "path": str(target),
        }

        stt = await asyncio.to_thread(
            transcribe_audio_file,
            target,
            lang=lang,
            mime_type=mime_type,
            profiles_dir=self.settings.profiles_dir,
        )
        return web.json_response(
            {
                "ok": bool(stt.get("ok")),
                "text": str(stt.get("text") or ""),
                "language": str(stt.get("language") or ""),
                "engine": str(stt.get("engine") or "none"),
                "error": str(stt.get("error") or ""),
                "attachment": attachment,
            }
        )

    async def _handle_google_pair_page(self, request: web.Request) -> web.Response:
        html = (
            "<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>NenKore — Google Sign-In</title>"
            "<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
            "padding:24px;background:#0c0d12;color:#eceef2;font-family:system-ui,sans-serif;text-align:center}"
            ".box{max-width:420px;background:#161820;border:1px solid rgba(255,255,255,.1);"
            "border-radius:18px;padding:28px}"
            ".pair-msg{margin-top:12px;color:#9aa1b2;line-height:1.65}.is-ok{color:#86efac}.is-err{color:#fca5a5}</style>"
            "</head><body><div class='box'><h2 id='pair-title'>جاري إكمال تسجيل الدخول…</h2>"
            "<p id='pair-msg' class='pair-msg'>يرجى الانتظار لحظة…</p></div>"
            "<script src='/js/pair_callback.js'></script></body></html>"
        )
        return web.Response(text=html, content_type="text/html")

    async def _handle_auth_status(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "auth": self.cloud_portal.public_status(),
                "safety_ban": self.safety_guard.get_active_ban(),
            }
        )

    async def _handle_auth_login(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.sign_in_email,
            str(body.get("email") or ""),
            str(body.get("password") or ""),
            terms_accepted=bool(body.get("terms_accepted", False)),
            terms_version=str(body.get("terms_version") or ""),
        )
        if res.get("ok"):
            self._last_cloud_sync_ts = time.time()
            self._sync_safety_from_auth(res.get("auth"))
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res)
        return _safe_json_error(str(res.get("error") or "Login failed."), status=401)

    async def _handle_auth_signup(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.sign_up_email,
            str(body.get("email") or ""),
            str(body.get("password") or ""),
            str(body.get("display_name") or ""),
            terms_accepted=bool(body.get("terms_accepted", False)),
            terms_version=str(body.get("terms_version") or ""),
        )
        if res.get("ok"):
            self._last_cloud_sync_ts = time.time()
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res, status=201)
        return _safe_json_error(str(res.get("error") or "Sign up failed."), status=400)

    async def _handle_auth_google_pair_start(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        port = self.bound_port or 8765
        res = self.cloud_portal.begin_google_pair(port)
        opened = False
        if body.get("open_browser", True):
            chrome_bin = detect_chrome_bin(self.settings.chrome_bin)
            if chrome_bin:
                ok_open, _ = await asyncio.to_thread(open_url_in_chrome, res["pair_url"], "", chrome_bin)
                opened = bool(ok_open)
            if not opened:
                try:
                    subprocess.Popen(
                        ["xdg-open", res["pair_url"]],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    opened = True
                except OSError:
                    opened = False
        res["opened_browser"] = opened
        return web.json_response(res)

    async def _handle_auth_pair_complete(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        state = str(body.get("state") or "").strip()
        if not self.cloud_portal.has_pending_pair_state(state):
            return _safe_json_error("Invalid or expired pairing state.", status=403)
        res = await asyncio.to_thread(self.cloud_portal.complete_google_pair, body)
        if res.get("ok"):
            self._last_cloud_sync_ts = time.time()
            self._sync_safety_from_auth(res.get("auth"))
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res)
        return _safe_json_error(str(res.get("error") or "Pairing failed."), status=400)

    async def _handle_auth_reset_password(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.send_password_reset,
            str(body.get("email") or ""),
        )
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_auth_accept_terms(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.accept_terms,
            str(body.get("version") or ""),
        )
        if res.get("ok"):
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res)
        return _safe_json_error(str(res.get("error") or "Could not save terms acceptance."), status=400)

    async def _handle_auth_logout(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        remove_device = bool(body.get("remove_device", False))
        res = await asyncio.to_thread(self.cloud_portal.sign_out, remove_device=remove_device)
        await self._broadcast("auth_updated", res["auth"])
        return web.json_response(res)

    async def _handle_profile_update(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.update_profile,
            display_name=str(body.get("display_name") or ""),
        )
        if res.get("ok"):
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res)
        return _safe_json_error(str(res.get("error") or "Profile update failed."), status=400)

    def _build_cloud_telemetry(self, rem: dict[str, Any] | None = None) -> dict[str, Any]:
        """Collect safe, redacted NenKore telemetry (accounts, daily tokens, remote status; never secrets)."""
        rem_st = rem if isinstance(rem, dict) else self.remote_control.status()
        report, records = self._load_accounts_state()
        raw_accs = report.get("accounts") or []
        ai_accounts: list[dict[str, Any]] = []
        for a in raw_accs:
            if not isinstance(a, dict):
                continue
            email = str(a.get("email") or "").strip()
            role = str(a.get("role") or "").strip()
            if not email and not role:
                continue
            ai_accounts.append(
                {
                    "role": role,
                    "email": email,
                    "tier": str(a.get("tier") or "Free"),
                    "state": str(a.get("state") or a.get("status") or ""),
                    "gemini_weekly": a.get("gemini_weekly_pct"),
                    "claude_weekly": a.get("claude_weekly_pct"),
                }
            )
        daily_tokens = 0
        daily_turns = 0
        total_tokens = 0
        tokens_date = ""
        try:
            daily_an = self.token_tracker.compute_daily_analytics(
                records,
                days=1,
                profiles_dir=self.settings.profiles_dir,
            )
            days_arr = daily_an.get("days") or []
            if days_arr:
                today_row = days_arr[-1]
                daily_tokens = int(today_row.get("total_tokens") or 0)
                daily_turns = int(today_row.get("turns") or 0)
                tokens_date = str(today_row.get("date") or "")
            month_an = self.token_tracker.compute_daily_analytics(
                records,
                days=30,
                profiles_dir=self.settings.profiles_dir,
            )
            total_tokens = int(month_an.get("total_window_tokens") or daily_tokens)
        except Exception:
            pass
        return {
            "ai_accounts_count": len([x for x in ai_accounts if x.get("email")]),
            "ai_accounts": ai_accounts,
            "daily_tokens": daily_tokens,
            "daily_turns": daily_turns,
            "total_tokens": total_tokens,
            "tokens_date": tokens_date,
            "remote_enabled": bool(rem_st.get("running") or rem_st.get("enabled")),
            "public_link": str(rem_st.get("public_url") or ""),
            "lan_link": str(rem_st.get("lan_url") or ""),
            "tunnel_mode": str(rem_st.get("tunnel_mode") or "none"),
            "has_remote_password": bool(rem_st.get("has_password")),
            "connected_phones": len(rem_st.get("devices") or []),
        }

    async def _handle_profile_sync(self, request: web.Request) -> web.Response:
        if not self.cloud_portal.is_authenticated():
            return _safe_json_error("Not signed in.", status=401)
        rem = self.remote_control.status()
        try:
            telem = await asyncio.to_thread(self._build_cloud_telemetry, rem)
            auth_st = await asyncio.to_thread(
                self.cloud_portal.sync,
                public_link=str(rem.get("public_url") or ""),
                lan_link=str(rem.get("lan_url") or ""),
                remote_port=int(rem.get("port") or 8785),
                app_version=__version__,
                cloudflared_ok=bool(rem.get("cloudflared_found")),
                telemetry=telem,
            )
            self._last_cloud_sync_ts = time.time()
            self._sync_safety_from_auth(auth_st)
            await self._broadcast("auth_updated", auth_st)
            return web.json_response({"ok": True, "auth": auth_st, "safety_ban": self.safety_guard.get_active_ban()})
        except Exception as exc:
            return _safe_json_error(f"Cloud sync failed: {exc}", status=502)

    async def _handle_profile_redeem_coupon(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(self.cloud_portal.redeem_coupon, str(body.get("code") or ""))
        if res.get("ok"):
            await self._broadcast("auth_updated", res["auth"])
            return web.json_response(res)
        return _safe_json_error(str(res.get("error") or "Coupon redemption failed."), status=400)

    async def _handle_profile_payment_request(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(
            self.cloud_portal.submit_payment_request,
            plan_id=str(body.get("plan_id") or "pro"),
            cycle=str(body.get("cycle") or "monthly"),
            method=str(body.get("method") or "instapay"),
            reference=str(body.get("reference") or ""),
            note=str(body.get("note") or ""),
        )
        return web.json_response(res, status=200 if res.get("ok") else 400)

    async def _handle_admin_overview(self, request: web.Request) -> web.Response:
        res = await asyncio.to_thread(self.cloud_portal.fetch_admin_overview)
        return web.json_response(res, status=200 if res.get("ok") else 400)

    # --- Remote Control Handlers & Mobile Chat Bridge ---

    def _remote_bridge_status(self) -> dict[str, Any]:
        report, records = self._load_accounts_state()
        raw_accounts = report.get("accounts") or []
        models_by_role: dict[str, list[str]] = {}
        for rec in records:
            seen_m: list[str] = []
            for m in rec.models or []:
                lbl = m if isinstance(m, str) else str(m.get("label") or m.get("name") or m.get("id") or "")
                base = re.sub(r"\s*\((Low|Medium|High|XHigh)\)\s*$", "", lbl, flags=re.IGNORECASE).strip()
                if base and base not in seen_m:
                    seen_m.append(base)
            models_by_role[rec.role] = seen_m
        accounts_summary = [
            {
                "role": a.get("role", ""),
                "email": a.get("email", ""),
                "status": a.get("status", ""),
                "tier": a.get("tier", "Free"),
                "gemini_weekly": a.get("gemini_weekly_pct"),
                "gemini_5h": a.get("gemini_5h_pct"),
                "claude_weekly": a.get("claude_weekly_pct"),
                "models": models_by_role.get(str(a.get("role") or ""), []),
            }
            for a in raw_accounts
            if isinstance(a, dict)
        ]
        auth_st = self.cloud_portal.public_status()
        with self._state_lock:
            active_turns = list(self._active_turns.keys())
        return {
            "kpis": report.get("kpis") or {},
            "accounts": accounts_summary,
            "models": [
                "Gemini Hydrogen",
                "Gemini Neon",
                "Gemini Carbon",
                "Gemini Helium",
                "Orchestrator (Neon)",
                "Claude Sonnet",
                "Claude Opus",
            ],
            "default_model": self.settings.default_ai_model,
            "default_effort": self.settings.default_ai_effort,
            "active_turns": active_turns,
            "auth": {
                "plan": auth_st.get("plan") or {},
                "user": {
                    "display_name": (auth_st.get("user") or {}).get("display_name", ""),
                    "email": (auth_st.get("user") or {}).get("email", ""),
                },
                "announcement": auth_st.get("announcement") or {},
            },
            "safety_ban": self.safety_guard.get_active_ban(),
            "worker_queue": self.worker_queue.snapshot(limit=20),
        }

    async def _remote_bridge_send_chat(
        self,
        conv_id: str,
        content: str,
        *,
        model: str = "",
        effort: str = "",
        role: str = "auto",
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        cid = conv_id
        if not cid:
            conv = await asyncio.to_thread(
                self.token_tracker.create_conversation,
                title=(content[:48] if content else "Mobile Chat"),
                role="altoy",
                model=model or self.settings.default_ai_model,
                effort=effort or self.settings.default_ai_effort,
            )
            cid = conv["id"]
        payload: dict[str, Any] = {
            "content": content,
            "role": role or "auto",
            "continue_session": True,
            "_safety_source": "mobile_remote",
        }
        if model:
            payload["model"] = model
        if effort:
            payload["effort"] = effort
        if attachments:
            payload["attachments"] = attachments
        prep = await asyncio.to_thread(
            self._prepare_send_message_sync,
            cid,
            payload,
        )
        if not prep.get("ok"):
            if prep.get("error_code") == "policy_violation":
                return {
                    "ok": False,
                    "error": str(prep.get("error") or "Policy violation."),
                    "error_code": "policy_violation",
                    "violation": prep.get("violation"),
                }
            return {"ok": False, "error": str(prep.get("error") or "Failed to send message.")}
        user_msg = prep["user_msg"]
        turn_id = prep["turn_id"]
        role = prep["role"]
        await self._broadcast("chat_message", {"conversation_id": cid, "message": user_msg})
        cancel_event = threading.Event()
        task_id = f"mob_{turn_id}"
        self._register_task(task_id, "ai_turn", f"Mobile Turn · {role}", role=role, conversation_id=cid)
        with self._state_lock:
            self._active_turns[cid] = {
                "turn_id": turn_id,
                "task_id": task_id,
                "cancel_event": cancel_event,
                "proc": None,
            }
        threading.Thread(
            target=self._run_ai_turn_thread,
            kwargs={
                "conv_id": cid,
                "turn_id": turn_id,
                "task_id": task_id,
                "prompt": prep["content"],
                "role": role,
                "model": prep["model"],
                "cli_model": prep["cli_model"],
                "effort": prep["effort"],
                "working_dir": prep.get("working_dir", ""),
                "continue_session": prep["continue_session"],
                "fast_mode": prep["fast_mode"],
                "agy_conv_id": prep["agy_conv_id"],
                "cancel_event": cancel_event,
            },
            daemon=True,
        ).start()
        return {"ok": True, "conversation_id": cid, "turn_id": turn_id}

    async def _handle_remote_status(self, request: web.Request) -> web.Response:
        return web.json_response(self.remote_control.status())

    async def _handle_remote_enable(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await self.remote_control.enable(
            password=str(body.get("password") or ""),
            port=body.get("port"),
            start_tunnel=bool(body.get("start_tunnel", False)),
            screen_control_enabled=(
                bool(body["screen_control_enabled"]) if "screen_control_enabled" in body else None
            ),
        )
        if not res.get("ok"):
            return _safe_json_error(str(res.get("error") or "Failed to enable remote control."), status=400)
        if self.cloud_portal.is_authenticated():
            try:
                telem = await asyncio.to_thread(self._build_cloud_telemetry, res)
                await asyncio.to_thread(
                    self.cloud_portal.sync,
                    public_link=str(res.get("public_url") or ""),
                    lan_link=str(res.get("lan_url") or ""),
                    remote_port=int(res.get("port") or 8785),
                    app_version=__version__,
                    cloudflared_ok=bool(res.get("cloudflared_found")),
                    telemetry=telem,
                )
            except Exception:
                pass
        await self._broadcast("remote_status", res)
        return web.json_response(res)

    async def _handle_remote_disable(self, request: web.Request) -> web.Response:
        res = await self.remote_control.disable()
        await self._broadcast("remote_status", res)
        return web.json_response(res)

    async def _handle_remote_rotate_link(self, request: web.Request) -> web.Response:
        res = await self.remote_control.rotate_link()
        await self._broadcast("remote_status", res)
        return web.json_response(res)

    async def _handle_remote_password(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        res = await asyncio.to_thread(self.remote_control.set_password, str(body.get("password") or ""))
        if not res.get("ok"):
            return _safe_json_error(str(res.get("error") or "Invalid password."), status=400)
        await self._broadcast("remote_status", res)
        return web.json_response(res)

    async def _handle_remote_logout_all(self, request: web.Request) -> web.Response:
        res = await asyncio.to_thread(self.remote_control.logout_all_devices)
        await self._broadcast("remote_status", res)
        return web.json_response(res)

    async def _handle_remote_config(self, request: web.Request) -> web.Response:
        body = await self._read_json_body(request)
        if any(k in body for k in ("portal_url", "firebase_api_key", "firebase_project_id")):
            self.cloud_portal.configure(
                portal_url=body.get("portal_url"),
                firebase_api_key=body.get("firebase_api_key"),
                firebase_project_id=body.get("firebase_project_id"),
            )
        res = await asyncio.to_thread(
            self.remote_control.update_config,
            port=body.get("port"),
            screen_control_enabled=(
                bool(body["screen_control_enabled"]) if "screen_control_enabled" in body else None
            ),
            ntfy_topic=body.get("ntfy_topic"),
        )
        await self._broadcast("remote_status", res)
        return web.json_response(res)


def create_web_app(
    settings: AppSettings | None = None,
    settings_path: Path | None = None,
    session_token: str | None = None,
    static_dir: Path | None = None,
    enable_background_poll: bool = True,
    enable_warmup: bool = False,
    enable_persistent_sessions: bool = True,
) -> web.Application:
    """Factory creating a configured aiohttp Application bound to a WebServer instance."""
    server = WebServer(
        settings=settings,
        settings_path=settings_path,
        session_token=session_token,
        static_dir=static_dir,
        enable_background_poll=enable_background_poll,
        enable_warmup=enable_warmup,
        enable_persistent_sessions=enable_persistent_sessions,
    )
    return server.app


async def _serve_cli(args: argparse.Namespace) -> int:
    settings_path = Path(args.settings).expanduser() if args.settings else None
    server = WebServer(settings_path=settings_path, enable_background_poll=True)
    port = await server.start(port=args.port)
    print(f"tonytak Control Center WebServer listening on {server.launch_url}", flush=True)
    try:
        await server.shutdown_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await server.shutdown()
    _ = port
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run tonytak Control Center local web server.")
    parser.add_argument("--settings", default="", help="Path to settings.json")
    parser.add_argument("--port", type=int, default=0, help="Port on 127.0.0.1 (default: ephemeral 0)")
    args = parser.parse_args()
    try:
        return asyncio.run(_serve_cli(args))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
