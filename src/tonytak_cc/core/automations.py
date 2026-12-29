"""Playbooks catalog, scheduled SQLite WAL automations, and Linux desktop notifications."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets

PLAYBOOKS: list[dict[str, Any]] = [
    {
        "id": "full_feature_dag",
        "name": "Full Feature Squad Pipeline (DAG)",
        "name_ar": "بناء ميزة كاملة بالفريق (سلسلة ذكية)",
        "description": (
            "Architect designs contract first, then Frontend & Backend build in parallel, "
            "then Media/QA audits."
        ),
        "description_ar": "المهندس يصمم العقد أولاً، ثم الواجهة والخلفية يعملان بالتوازي، وبعدهما QA يراجع ويختبر.",
        "parallel": True,
        "use_worktree": True,
        "steps": [
            {
                "key": "plan",
                "role": "architect",
                "title": "Architecture & Contract",
                "task_template": "Design a clean implementation contract and file ownership plan for: {topic}",
                "depends_on": [],
            },
            {
                "key": "build_ui",
                "role": "frontend",
                "title": "Frontend Implementation",
                "task_template": "Implement the UI/frontend slice following the contract for: {topic}",
                "depends_on": ["plan"],
            },
            {
                "key": "build_core",
                "role": "worker_2",
                "title": "Backend & Core Logic",
                "task_template": "Implement the backend/core logic and unit tests for: {topic}",
                "depends_on": ["plan"],
            },
            {
                "key": "qa_gate",
                "role": "media_qa",
                "title": "Verification & QA Audit",
                "task_template": "Run linters, tests, and full QA verification on all changes for: {topic}",
                "depends_on": ["build_ui", "build_core"],
            },
        ],
    },
    {
        "id": "security_audit",
        "name": "Security & Code Quality Audit",
        "name_ar": "فحص الأمان وجودة الكود",
        "description": "Inspect secrets handling, shell injection risks, XSS vectors, and run all linters & tests.",
        "description_ar": "فحص تسريب الأسرار وثغرات الحقن وXSS وتشغيل الفاحص والاختبارات بالكامل.",
        "parallel": True,
        "use_worktree": False,
        "steps": [
            {
                "key": "sec_arch",
                "role": "architect",
                "title": "Security & Architecture Audit",
                "task_template": (
                    "Audit the workspace for hardcoded secrets, injection risks, "
                    "and security issues: {topic}"
                ),
                "depends_on": [],
            },
            {
                "key": "sec_qa",
                "role": "media_qa",
                "title": "Test & Lint Verification",
                "task_template": "Run static checks, linters, and test suite and report any regressions: {topic}",
                "depends_on": [],
            },
        ],
    },
    {
        "id": "bug_fix_verify",
        "name": "Targeted Bug Fix + QA Verify",
        "name_ar": "إصلاح خطأ + تحقق فوري",
        "description": "Engineer reproduces and fixes the bug, then QA independently runs regression tests.",
        "description_ar": "المهندس يعيد إنتاج الخطأ ويصلحه، ثم QA يتحقق بشكل مستقل ويشغل الاختبارات.",
        "parallel": False,
        "use_worktree": True,
        "steps": [
            {
                "key": "fix",
                "role": "frontend",
                "title": "Reproduce & Fix Bug",
                "task_template": "Reproduce, root-cause, and fix this issue with regression tests: {topic}",
                "depends_on": [],
            },
            {
                "key": "verify",
                "role": "media_qa",
                "title": "Independent Verification",
                "task_template": "Independently verify the fix and run the full test suite for: {topic}",
                "depends_on": ["fix"],
            },
        ],
    },
    {
        "id": "docs_and_readme",
        "name": "Docs, README & Release Polish",
        "name_ar": "توثيق المشروع وتجهيز الإطلاق",
        "description": "Docs agent updates README/guides while Worker 1 verifies install scripts and examples.",
        "description_ar": "وكيل التوثيق يحدث الدليل وREADME بينما يتحقق المساعد من سكربت التثبيت والأمثلة.",
        "parallel": True,
        "use_worktree": False,
        "steps": [
            {
                "key": "docs",
                "role": "docs",
                "title": "Update Documentation",
                "task_template": "Update README, architecture docs, and clear usage examples for: {topic}",
                "depends_on": [],
            },
            {
                "key": "verify_docs",
                "role": "worker_1",
                "title": "Verify Scripts & Examples",
                "task_template": (
                    "Verify all documented commands, install scripts, "
                    "and configuration examples for: {topic}"
                ),
                "depends_on": ["docs"],
            },
        ],
    },
]

_VALID_KINDS = frozenset({"refresh_quotas", "worker_job", "playbook"})
_VALID_SCHEDULES = frozenset({"interval", "daily"})


def send_desktop_notification(
    title: str,
    body: str,
    *,
    urgency: str = "normal",
    enabled: bool = True,
) -> bool:
    """Send a non-blocking Linux desktop notification via `notify-send` if installed."""
    if not enabled:
        return False
    bin_path = shutil.which("notify-send")
    if not bin_path:
        return False
    urg = urgency if urgency in ("low", "normal", "critical") else "normal"
    clean_title = redact_secrets(str(title or "tonytak Control Center"))[:120]
    clean_body = redact_secrets(str(body or ""))[:320]
    try:
        subprocess.Popen(
            [bin_path, "-u", urg, "-a", "tonytak Control Center", clean_title, clean_body],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def _compute_next_run(schedule_type: str, interval_minutes: int, daily_hhmm: str, now_ts: float | None = None) -> float:
    now = now_ts if now_ts is not None else time.time()
    if schedule_type == "daily":
        hh, mm = 9, 0
        raw = str(daily_hhmm or "09:00").strip()
        if ":" in raw:
            p1, p2 = raw.split(":", 1)
            if p1.isdigit() and p2.isdigit():
                hh = max(0, min(23, int(p1)))
                mm = max(0, min(59, int(p2)))
        dt = datetime.fromtimestamp(now)
        candidate = dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if candidate.timestamp() <= now + 5.0:
            candidate = candidate + timedelta(days=1)
        return candidate.timestamp()
    mins = max(1, min(10080, int(interval_minutes or 60)))
    return now + (mins * 60.0)


class AutomationStore:
    """SQLite WAL store for scheduled automations and built-in/expanded playbooks."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS automations (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        kind TEXT NOT NULL,
                        schedule_type TEXT NOT NULL DEFAULT 'interval',
                        interval_minutes INTEGER NOT NULL DEFAULT 60,
                        daily_hhmm TEXT NOT NULL DEFAULT '09:00',
                        payload_json TEXT NOT NULL DEFAULT '{}',
                        enabled INTEGER NOT NULL DEFAULT 1,
                        last_run_at REAL,
                        next_run_at REAL NOT NULL DEFAULT 0,
                        last_status TEXT NOT NULL DEFAULT 'idle',
                        last_error TEXT NOT NULL DEFAULT '',
                        run_count INTEGER NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    """
                )
                conn.commit()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            payload = json.loads(row["payload_json"] or "{}")
            if not isinstance(payload, dict):
                payload = {}
        except (ValueError, TypeError):
            payload = {}
        return {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "kind": str(row["kind"]),
            "schedule_type": str(row["schedule_type"]),
            "interval_minutes": int(row["interval_minutes"] or 60),
            "daily_hhmm": str(row["daily_hhmm"] or "09:00"),
            "payload": payload,
            "enabled": bool(row["enabled"]),
            "last_run_at": float(row["last_run_at"]) if row["last_run_at"] is not None else None,
            "next_run_at": float(row["next_run_at"] or 0.0),
            "last_status": str(row["last_status"] or "idle"),
            "last_error": str(row["last_error"] or ""),
            "run_count": int(row["run_count"] or 0),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def list_automations(self) -> list[dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT * FROM automations ORDER BY created_at DESC").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_automation(self, auto_id: str) -> dict[str, Any] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM automations WHERE id = ?", (str(auto_id),)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def create_automation(
        self,
        name: str,
        kind: str,
        *,
        schedule_type: str = "interval",
        interval_minutes: int = 60,
        daily_hhmm: str = "09:00",
        payload: dict[str, Any] | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        clean_name = redact_secrets(str(name or "").strip())
        if not clean_name:
            raise ValueError("Automation name is required.")
        clean_kind = str(kind or "").strip().lower()
        if clean_kind not in _VALID_KINDS:
            raise ValueError(f"Invalid automation kind '{clean_kind}'. Allowed: {sorted(_VALID_KINDS)}")
        clean_sched = str(schedule_type or "interval").strip().lower()
        if clean_sched not in _VALID_SCHEDULES:
            clean_sched = "interval"
        mins = max(1, min(10080, int(interval_minutes or 60)))
        hhmm = str(daily_hhmm or "09:00").strip() or "09:00"
        now = time.time()
        next_run = _compute_next_run(clean_sched, mins, hhmm, now)
        auto_id = f"auto_{uuid.uuid4().hex[:8]}"
        payload_obj = payload if isinstance(payload, dict) else {}

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO automations (
                        id, name, kind, schedule_type, interval_minutes, daily_hhmm,
                        payload_json, enabled, next_run_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        auto_id,
                        clean_name,
                        clean_kind,
                        clean_sched,
                        mins,
                        hhmm,
                        json.dumps(payload_obj, ensure_ascii=False),
                        1 if enabled else 0,
                        next_run,
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM automations WHERE id = ?", (auto_id,)).fetchone()
        assert row is not None
        return self._row_to_dict(row)

    def update_automation(self, auto_id: str, **fields: Any) -> dict[str, Any] | None:
        existing = self.get_automation(auto_id)
        if existing is None:
            return None
        name = redact_secrets(str(fields.get("name", existing["name"]) or "").strip()) or existing["name"]
        kind = str(fields.get("kind", existing["kind"]) or existing["kind"]).strip().lower()
        if kind not in _VALID_KINDS:
            kind = existing["kind"]
        sched = str(fields.get("schedule_type", existing["schedule_type"]) or existing["schedule_type"]).strip().lower()
        if sched not in _VALID_SCHEDULES:
            sched = existing["schedule_type"]
        mins = max(1, min(10080, int(fields.get("interval_minutes", existing["interval_minutes"]) or 60)))
        hhmm = str(fields.get("daily_hhmm", existing["daily_hhmm"]) or "09:00").strip()
        enabled = bool(fields.get("enabled", existing["enabled"]))
        payload = fields.get("payload", existing["payload"])
        if not isinstance(payload, dict):
            payload = existing["payload"]
        now = time.time()
        next_run = _compute_next_run(sched, mins, hhmm, now)

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE automations
                    SET name = ?, kind = ?, schedule_type = ?, interval_minutes = ?,
                        daily_hhmm = ?, payload_json = ?, enabled = ?, next_run_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        name,
                        kind,
                        sched,
                        mins,
                        hhmm,
                        json.dumps(payload, ensure_ascii=False),
                        1 if enabled else 0,
                        next_run,
                        now,
                        str(auto_id),
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM automations WHERE id = ?", (str(auto_id),)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def delete_automation(self, auto_id: str) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM automations WHERE id = ?", (str(auto_id),))
                conn.commit()
                return cur.rowcount > 0

    def list_due(self, now: float | None = None) -> list[dict[str, Any]]:
        ts = now if now is not None else time.time()
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM automations WHERE enabled = 1 AND next_run_at <= ? ORDER BY next_run_at ASC",
                    (ts,),
                ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def mark_ran(self, auto_id: str, *, status: str, error: str = "") -> dict[str, Any] | None:
        existing = self.get_automation(auto_id)
        if existing is None:
            return None
        now = time.time()
        next_run = _compute_next_run(
            existing["schedule_type"],
            existing["interval_minutes"],
            existing["daily_hhmm"],
            now,
        )
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE automations
                    SET last_run_at = ?, next_run_at = ?, last_status = ?, last_error = ?,
                        run_count = run_count + 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, next_run, str(status or "done"), redact_secrets(error), now, str(auto_id)),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM automations WHERE id = ?", (str(auto_id),)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    @staticmethod
    def list_playbooks() -> list[dict[str, Any]]:
        return [dict(pb) for pb in PLAYBOOKS]

    @staticmethod
    def expand_playbook(
        playbook_id: str,
        *,
        topic: str = "",
        working_dir: str = "",
        use_worktree: bool | None = None,
    ) -> dict[str, Any]:
        pb = next((p for p in PLAYBOOKS if p["id"] == playbook_id), None)
        if pb is None:
            raise ValueError(f"Unknown playbook: {playbook_id}")
        clean_topic = (topic or "").strip() or "current project workspace"
        wt = bool(pb.get("use_worktree", False)) if use_worktree is None else bool(use_worktree)
        steps = []
        for s in pb["steps"]:
            steps.append(
                {
                    "key": s["key"],
                    "role": s["role"],
                    "title": s["title"],
                    "task": str(s["task_template"]).format(topic=clean_topic),
                    "working_dir": working_dir,
                    "depends_on": list(s.get("depends_on") or []),
                    "use_worktree": wt,
                }
            )
        return {
            "playbook": pb,
            "parallel": bool(pb.get("parallel", False)),
            "use_worktree": wt,
            "steps": steps,
        }


class AutomationScheduler:
    """Lightweight daemon scheduler executing due AutomationStore tasks."""

    def __init__(
        self,
        store: AutomationStore,
        *,
        on_trigger: Callable[[dict[str, Any]], dict[str, Any]],
        poll_interval: float = 15.0,
    ) -> None:
        self.store = store
        self.on_trigger = on_trigger
        self.poll_interval = max(1.0, float(poll_interval))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="tcc-automations", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None

    def run_now(self, auto_id: str) -> dict[str, Any]:
        auto = self.store.get_automation(auto_id)
        if auto is None:
            return {"ok": False, "error": "Automation not found."}
        try:
            res = self.on_trigger(auto)
            ok = bool(res.get("ok", True)) if isinstance(res, dict) else True
            err = "" if ok else str((res or {}).get("error") or "Trigger failed")
            updated = self.store.mark_ran(auto_id, status="done" if ok else "error", error=err)
            return {"ok": ok, "automation": updated, "result": res}
        except Exception as exc:
            updated = self.store.mark_ran(auto_id, status="error", error=str(exc))
            return {"ok": False, "automation": updated, "error": redact_secrets(str(exc))}

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                due = self.store.list_due()
                for item in due:
                    if self._stop_event.is_set():
                        return
                    self.run_now(item["id"])
            except Exception:
                pass
            self._stop_event.wait(timeout=self.poll_interval)
