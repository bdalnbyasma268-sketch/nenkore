"""Configurable worker queue with sequential default, optional parallel slots, and memory.

Defaults to strictly ONE team worker at a time (`max_concurrent=1`) for CPU safety,
while allowing powerful PCs or explicit Commander parallel requests to run up to
12 distinct worker accounts simultaneously (`max_concurrent=2..12`). Never runs two
jobs for the SAME role concurrently so each role's native `agy` conversation ID and
SQLite memory ledger remain strictly linear across stops, retries, and restarts.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tonytak_cc.core.accounts import load_accounts_report
from tonytak_cc.core.automations import send_desktop_notification
from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.config import detect_agy_bin
from tonytak_cc.core.git_worktree import (
    create_worktree,
    discard_worktree,
    get_worktree_diff,
    is_git_repo,
    merge_worktree,
)
from tonytak_cc.core.interfaces import (
    get_squad_for_role,
    redact_secrets,
    resolve_agy_model_arg,
)
from tonytak_cc.core.models_store import load_models_dict
from tonytak_cc.core.orchestrator import _terminate_process_group, _write_meta_atomic, build_role_env
from tonytak_cc.core.session_pool import prepare_fast_chat_home
from tonytak_cc.core.smart_router import (
    compute_adaptive_concurrency,
    is_quota_or_rate_limit_error,
    pick_best_account,
    sample_host_resources,
)
from tonytak_cc.core.token_tracker import parse_stream_json_line

_SAFE_ROLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_RESERVED_ROLES = frozenset({"admin", "altoy", "host", "archive", "shared", "team-mcp", "chat-hub"})
_ACTIVE_STATUSES = frozenset({"queued", "running", "retrying"})
_MAX_HISTORY_ENTRIES = 20
_MAX_OUTPUT_TAIL = 4000
_MIN_TIMEOUT = 30
_MAX_TIMEOUT = 3600
_MAX_CONCURRENT_WORKERS = 12


def clamp_worker_concurrency(value: Any, default: int = 1) -> int:
    """Clamp worker concurrency cleanly to 1..12."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return max(1, min(int(default), _MAX_CONCURRENT_WORKERS))
    return max(1, min(parsed, _MAX_CONCURRENT_WORKERS))


def _norm_working_dir(working_dir: str | Path | None) -> str:
    raw = str(working_dir or "").strip()
    if not raw:
        return str(Path.cwd().resolve())
    p = Path(raw).expanduser()
    try:
        return str(p.resolve())
    except OSError:
        return str(p)


def _trim_tail(text: str, limit: int = _MAX_OUTPUT_TAIL) -> str:
    clean = redact_secrets(str(text or ""))
    if len(clean) <= limit:
        return clean
    return clean[-limit:]


def _format_memory_ledger(mem: dict[str, Any]) -> str:
    """Format a compact persistent memory briefing for resuming a worker without amnesia."""
    history = mem.get("history") if isinstance(mem.get("history"), list) else []
    summary = str(mem.get("summary") or "").strip()
    run_count = int(mem.get("run_count") or 0)
    if run_count <= 0 and not history and not summary:
        return ""
    lines = [
        f"=== Persistent Worker Memory ({mem.get('role', 'worker')} · {run_count} prior run(s)) ===",
        f"Workspace: {mem.get('working_dir', '')}",
    ]
    if summary:
        lines.append(f"Latest summary: {summary[:1200]}")
    if history:
        lines.append("Recent runs:")
        for item in history[-6:]:
            if not isinstance(item, dict):
                continue
            st = str(item.get("status") or "?")
            tsk = str(item.get("task") or "").replace("\n", " ")[:180]
            out_sn = str(item.get("summary") or "").replace("\n", " ")[:220]
            err_sn = str(item.get("error") or "").replace("\n", " ")[:160]
            entry = f"- [{st}] Task: {tsk}"
            if out_sn:
                entry += f" | Result: {out_sn}"
            if err_sn:
                entry += f" | Error: {err_sn}"
            lines.append(entry)
    lines.append("Continue seamlessly from your prior progress without redoing already completed work.")
    lines.append("=================================================================")
    return "\n".join(lines)


class WorkerQueueStore:
    """Thread-safe, multi-process-safe SQLite WAL store for sequential worker jobs & memory."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS worker_jobs (
                        id TEXT PRIMARY KEY,
                        role TEXT NOT NULL,
                        squad TEXT NOT NULL DEFAULT '',
                        task TEXT NOT NULL,
                        working_dir TEXT NOT NULL,
                        model TEXT NOT NULL DEFAULT 'auto',
                        effort TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'queued',
                        priority INTEGER NOT NULL DEFAULT 0,
                        attempt INTEGER NOT NULL DEFAULT 0,
                        max_retries INTEGER NOT NULL DEFAULT 2,
                        resume_memory INTEGER NOT NULL DEFAULT 1,
                        timeout_seconds INTEGER NOT NULL DEFAULT 900,
                        agy_conversation_id TEXT NOT NULL DEFAULT '',
                        output_tail TEXT NOT NULL DEFAULT '',
                        error TEXT NOT NULL DEFAULT '',
                        steps_json TEXT NOT NULL DEFAULT '[]',
                        created_at REAL NOT NULL,
                        started_at REAL,
                        finished_at REAL,
                        updated_at REAL NOT NULL,
                        next_retry_at REAL NOT NULL DEFAULT 0
                    );

                    CREATE TABLE IF NOT EXISTS worker_memory (
                        role TEXT NOT NULL,
                        working_dir TEXT NOT NULL,
                        agy_conversation_id TEXT NOT NULL DEFAULT '',
                        last_model TEXT NOT NULL DEFAULT '',
                        last_effort TEXT NOT NULL DEFAULT '',
                        run_count INTEGER NOT NULL DEFAULT 0,
                        summary TEXT NOT NULL DEFAULT '',
                        history_json TEXT NOT NULL DEFAULT '[]',
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (role, working_dir)
                    );

                    CREATE INDEX IF NOT EXISTS idx_worker_jobs_queue
                        ON worker_jobs(status, priority DESC, created_at ASC);
                    CREATE INDEX IF NOT EXISTS idx_worker_jobs_role
                        ON worker_jobs(role, updated_at DESC);
                    CREATE INDEX IF NOT EXISTS idx_worker_memory_role
                        ON worker_memory(role, updated_at DESC);
                    """
                )
                cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(worker_jobs)").fetchall()}
                migrations = (
                    ("depends_on_json", "TEXT NOT NULL DEFAULT '[]'"),
                    ("use_worktree", "INTEGER NOT NULL DEFAULT 0"),
                    ("worktree_path", "TEXT NOT NULL DEFAULT ''"),
                    ("worktree_branch", "TEXT NOT NULL DEFAULT ''"),
                    ("auto_failover", "INTEGER NOT NULL DEFAULT 1"),
                    ("failover_from", "TEXT NOT NULL DEFAULT ''"),
                )
                for col_name, col_def in migrations:
                    if col_name not in cols:
                        conn.execute(f"ALTER TABLE worker_jobs ADD COLUMN {col_name} {col_def}")
                conn.commit()

    # ------------------------------------------------------------------
    # Worker Memory CRUD
    # ------------------------------------------------------------------

    def get_memory(self, role: str, working_dir: str = "") -> dict[str, Any] | None:
        clean_role = (role or "").strip()
        if not clean_role:
            return None
        with self._lock:
            with self._connect() as conn:
                if working_dir:
                    norm_wd = _norm_working_dir(working_dir)
                    row = conn.execute(
                        "SELECT * FROM worker_memory WHERE role = ? AND working_dir = ?",
                        (clean_role, norm_wd),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM worker_memory WHERE role = ? ORDER BY updated_at DESC LIMIT 1",
                        (clean_role,),
                    ).fetchone()
        return self._row_to_memory(row) if row is not None else None

    def list_memories(self, role: str = "") -> list[dict[str, Any]]:
        clean_role = (role or "").strip()
        with self._lock:
            with self._connect() as conn:
                if clean_role:
                    rows = conn.execute(
                        "SELECT * FROM worker_memory WHERE role = ? ORDER BY updated_at DESC",
                        (clean_role,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM worker_memory ORDER BY updated_at DESC LIMIT 100"
                    ).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def record_memory_checkpoint(
        self,
        *,
        role: str,
        working_dir: str,
        agy_conversation_id: str = "",
        model: str = "",
        effort: str = "",
        task: str = "",
        status: str = "done",
        summary: str = "",
        error: str = "",
        duration_seconds: float = 0.0,
        increment_run: bool = True,
    ) -> dict[str, Any]:
        """Persist worker session ID + rolling task ledger so restarts never lose context."""
        clean_role = redact_secrets((role or "").strip())
        norm_wd = _norm_working_dir(working_dir)
        now = time.time()
        clean_conv = redact_secrets((agy_conversation_id or "").strip())
        clean_summary = redact_secrets((summary or "").strip())[:1600]
        clean_error = redact_secrets((error or "").strip())[:600]
        clean_task = redact_secrets((task or "").strip())[:600]

        with self._lock:
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT * FROM worker_memory WHERE role = ? AND working_dir = ?",
                    (clean_role, norm_wd),
                ).fetchone()
                if existing is None:
                    history: list[dict[str, Any]] = []
                    run_count = 0
                    prev_conv = ""
                    prev_summary = ""
                else:
                    try:
                        parsed_hist = json.loads(existing["history_json"] or "[]")
                        history = parsed_hist if isinstance(parsed_hist, list) else []
                    except (ValueError, TypeError):
                        history = []
                    run_count = int(existing["run_count"] or 0)
                    prev_conv = str(existing["agy_conversation_id"] or "")
                    prev_summary = str(existing["summary"] or "")

                if increment_run:
                    run_count += 1
                    history.append(
                        {
                            "run": run_count,
                            "task": clean_task,
                            "status": redact_secrets(str(status or "done")),
                            "summary": clean_summary[:600],
                            "error": clean_error,
                            "model": redact_secrets(str(model or "")),
                            "duration_seconds": round(max(0.0, float(duration_seconds)), 2),
                            "timestamp": now,
                        }
                    )
                    if len(history) > _MAX_HISTORY_ENTRIES:
                        history = history[-_MAX_HISTORY_ENTRIES:]

                saved_conv = clean_conv or prev_conv
                saved_summary = clean_summary or prev_summary
                conn.execute(
                    """
                    INSERT INTO worker_memory (
                        role, working_dir, agy_conversation_id, last_model, last_effort,
                        run_count, summary, history_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(role, working_dir) DO UPDATE SET
                        agy_conversation_id = excluded.agy_conversation_id,
                        last_model = CASE
                            WHEN excluded.last_model != '' THEN excluded.last_model
                            ELSE worker_memory.last_model
                        END,
                        last_effort = CASE
                            WHEN excluded.last_effort != '' THEN excluded.last_effort
                            ELSE worker_memory.last_effort
                        END,
                        run_count = excluded.run_count,
                        summary = excluded.summary,
                        history_json = excluded.history_json,
                        updated_at = excluded.updated_at
                    """,
                    (
                        clean_role,
                        norm_wd,
                        saved_conv,
                        redact_secrets(str(model or "")),
                        redact_secrets(str(effort or "")),
                        run_count,
                        saved_summary,
                        json.dumps(history, ensure_ascii=False),
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM worker_memory WHERE role = ? AND working_dir = ?",
                    (clean_role, norm_wd),
                ).fetchone()
        assert row is not None
        return self._row_to_memory(row)

    def clear_memory(self, role: str, working_dir: str = "") -> int:
        clean_role = (role or "").strip()
        if not clean_role:
            return 0
        with self._lock:
            with self._connect() as conn:
                if working_dir:
                    cur = conn.execute(
                        "DELETE FROM worker_memory WHERE role = ? AND working_dir = ?",
                        (clean_role, _norm_working_dir(working_dir)),
                    )
                else:
                    cur = conn.execute("DELETE FROM worker_memory WHERE role = ?", (clean_role,))
                conn.commit()
                return int(cur.rowcount or 0)

    def update_memory_summary(self, role: str, working_dir: str, summary: str) -> dict[str, Any] | None:
        """Manually edit/replace the saved summary for a role's persistent memory."""
        clean_role = (role or "").strip()
        if not clean_role:
            return None
        norm_wd = _norm_working_dir(working_dir) if working_dir else ""
        clean_summary = redact_secrets((summary or "").strip())[:3200]
        now = time.time()
        with self._lock:
            with self._connect() as conn:
                if norm_wd:
                    row = conn.execute(
                        "SELECT * FROM worker_memory WHERE role = ? AND working_dir = ?",
                        (clean_role, norm_wd),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM worker_memory WHERE role = ? ORDER BY updated_at DESC LIMIT 1",
                        (clean_role,),
                    ).fetchone()
                if row is None:
                    wd = norm_wd or _norm_working_dir("")
                    conn.execute(
                        """
                        INSERT INTO worker_memory (
                            role, working_dir, agy_conversation_id, last_model, last_effort,
                            run_count, summary, history_json, updated_at
                        ) VALUES (?, ?, '', '', '', 0, ?, '[]', ?)
                        """,
                        (clean_role, wd, clean_summary, now),
                    )
                    target_wd = wd
                else:
                    target_wd = str(row["working_dir"])
                    conn.execute(
                        "UPDATE worker_memory SET summary = ?, updated_at = ? WHERE role = ? AND working_dir = ?",
                        (clean_summary, now, clean_role, target_wd),
                    )
                conn.commit()
                updated = conn.execute(
                    "SELECT * FROM worker_memory WHERE role = ? AND working_dir = ?",
                    (clean_role, target_wd),
                ).fetchone()
        return self._row_to_memory(updated) if updated is not None else None

    def transfer_memory(self, from_role: str, to_role: str, working_dir: str = "") -> dict[str, Any] | None:
        """Copy/handoff a summary briefing from one worker role's memory into another role."""
        src = self.get_memory(from_role, working_dir)
        if src is None:
            return None
        handoff_text = (
            f"[Handoff from @{src['role']} ({src['run_count']} runs)]\n"
            f"{src.get('summary') or _format_memory_ledger(src)}"
        )
        return self.record_memory_checkpoint(
            role=to_role,
            working_dir=working_dir or src["working_dir"],
            task=f"Memory handoff from {src['role']}",
            status="handoff",
            summary=handoff_text,
            increment_run=False,
        )

    # ------------------------------------------------------------------
    # Queue Job CRUD
    # ------------------------------------------------------------------

    def enqueue(
        self,
        *,
        role: str,
        task: str,
        working_dir: str | Path = "",
        model: str = "auto",
        effort: str = "",
        max_retries: int = 2,
        resume_memory: bool = True,
        priority: int = 0,
        timeout_seconds: int = 900,
        depends_on: list[str] | None = None,
        use_worktree: bool = False,
        auto_failover: bool = True,
    ) -> dict[str, Any]:
        clean_role = (role or "").strip()
        if not clean_role or not _SAFE_ROLE_RE.fullmatch(clean_role) or clean_role.lower() in _RESERVED_ROLES:
            raise ValueError(f"Invalid worker role '{role}'.")
        clean_task = redact_secrets((task or "").strip())
        if not clean_task:
            raise ValueError("Worker task must be non-empty.")

        norm_wd = _norm_working_dir(working_dir)
        clamped_retries = max(0, min(int(max_retries), 5))
        clamped_timeout = max(_MIN_TIMEOUT, min(int(timeout_seconds), _MAX_TIMEOUT))
        clean_deps = [str(d).strip() for d in (depends_on or []) if str(d).strip()]
        now = time.time()
        job_id = f"job_{uuid.uuid4().hex[:10]}"

        existing_mem = self.get_memory(clean_role, norm_wd) if resume_memory else None
        saved_conv = str(existing_mem.get("agy_conversation_id") or "") if existing_mem else ""

        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO worker_jobs (
                        id, role, squad, task, working_dir, model, effort, status,
                        priority, attempt, max_retries, resume_memory, timeout_seconds,
                        agy_conversation_id, output_tail, error, steps_json,
                        depends_on_json, use_worktree, worktree_path, worktree_branch,
                        auto_failover, failover_from,
                        created_at, started_at, finished_at, updated_at, next_retry_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, 'queued',
                        ?, 0, ?, ?, ?,
                        ?, '', '', '[]',
                        ?, ?, '', '',
                        ?, '',
                        ?, NULL, NULL, ?, 0
                    )
                    """,
                    (
                        job_id,
                        clean_role,
                        get_squad_for_role(clean_role),
                        clean_task,
                        norm_wd,
                        redact_secrets((model or "auto").strip() or "auto"),
                        redact_secrets((effort or "").strip()),
                        int(priority),
                        clamped_retries,
                        1 if resume_memory else 0,
                        clamped_timeout,
                        saved_conv,
                        json.dumps(clean_deps, ensure_ascii=False),
                        1 if use_worktree else 0,
                        1 if auto_failover else 0,
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM worker_jobs WHERE id = ?", (job_id,)).fetchone()
        assert row is not None
        return self._row_to_job(row)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM worker_jobs WHERE id = ?", (str(job_id),)).fetchone()
        return self._row_to_job(row) if row is not None else None

    def list_jobs(self, *, status: str = "", limit: int = 50) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 200))
        with self._lock:
            with self._connect() as conn:
                if status:
                    rows = conn.execute(
                        "SELECT * FROM worker_jobs WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                        (status.strip().lower(), clamped),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT * FROM worker_jobs
                        ORDER BY
                            CASE status
                                WHEN 'running' THEN 0
                                WHEN 'retrying' THEN 1
                                WHEN 'queued' THEN 2
                                ELSE 3
                            END ASC,
                            priority DESC,
                            created_at ASC
                        LIMIT ?
                        """,
                        (clamped,),
                    ).fetchall()
        return [self._row_to_job(r) for r in rows]

    def claim_next_job(self, *, max_concurrent: int = 1) -> dict[str, Any] | None:
        """Atomically claim the next ready `queued` or `retrying` job within concurrency limits.

        Never claims a job whose `role` is already running so per-role persistent
        `--conversation` memory remains strictly linear even in parallel mode.
        """
        now = time.time()
        limit = clamp_worker_concurrency(max_concurrent)
        with self._lock:
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                running_rows = conn.execute("SELECT id, role FROM worker_jobs WHERE status = 'running'").fetchall()
                if len(running_rows) >= limit:
                    conn.rollback()
                    return None
                busy_roles = sorted({str(r["role"]) for r in running_rows if r["role"]})
                if busy_roles:
                    placeholders = ", ".join("?" for _ in busy_roles)
                    candidates = conn.execute(
                        f"""
                        SELECT * FROM worker_jobs
                        WHERE status IN ('queued', 'retrying')
                          AND next_retry_at <= ?
                          AND role NOT IN ({placeholders})
                        ORDER BY
                            CASE status WHEN 'retrying' THEN 0 ELSE 1 END ASC,
                            priority DESC,
                            created_at ASC
                        LIMIT 40
                        """,
                        (now, *busy_roles),
                    ).fetchall()
                else:
                    candidates = conn.execute(
                        """
                        SELECT * FROM worker_jobs
                        WHERE status IN ('queued', 'retrying') AND next_retry_at <= ?
                        ORDER BY
                            CASE status WHEN 'retrying' THEN 0 ELSE 1 END ASC,
                            priority DESC,
                            created_at ASC
                        LIMIT 40
                        """,
                        (now,),
                    ).fetchall()
                nxt = None
                for cand in candidates:
                    try:
                        deps = json.loads(cand["depends_on_json"] or "[]")
                    except (ValueError, TypeError):
                        deps = []
                    if deps:
                        ph = ", ".join("?" for _ in deps)
                        dep_rows = conn.execute(
                            f"SELECT id, status FROM worker_jobs WHERE id IN ({ph})",
                            tuple(deps),
                        ).fetchall()
                        dep_status = {str(dr["id"]): str(dr["status"]) for dr in dep_rows}
                        if not all(dep_status.get(d) == "done" for d in deps):
                            continue
                    nxt = cand
                    break
                if nxt is None:
                    conn.rollback()
                    return None
                next_attempt = int(nxt["attempt"] or 0) + 1
                conn.execute(
                    """
                    UPDATE worker_jobs
                    SET status = 'running', attempt = ?, started_at = ?, finished_at = NULL,
                        updated_at = ?, error = ''
                    WHERE id = ?
                    """,
                    (next_attempt, now, now, str(nxt["id"])),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM worker_jobs WHERE id = ?", (str(nxt["id"]),)).fetchone()
        return self._row_to_job(row) if row is not None else None

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        sets: list[str] = []
        params: list[Any] = []
        for k in (
            "status",
            "agy_conversation_id",
            "output_tail",
            "error",
            "model",
            "effort",
            "role",
            "squad",
            "worktree_path",
            "worktree_branch",
            "failover_from",
        ):
            if k in fields and fields[k] is not None:
                val = str(fields[k])
                if k == "output_tail":
                    val = _trim_tail(val)
                else:
                    val = redact_secrets(val)
                sets.append(f"{k} = ?")
                params.append(val)
        if "steps" in fields and fields["steps"] is not None:
            sets.append("steps_json = ?")
            params.append(json.dumps(fields["steps"], ensure_ascii=False))
        for k in ("finished_at", "next_retry_at", "attempt"):
            if k in fields:
                sets.append(f"{k} = ?")
                params.append(fields[k])
        if not sets:
            return self.get_job(job_id)
        sets.append("updated_at = ?")
        params.append(time.time())
        params.append(str(job_id))
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(f"UPDATE worker_jobs SET {', '.join(sets)} WHERE id = ?", params)
                conn.commit()
                if cur.rowcount == 0:
                    return None
                row = conn.execute("SELECT * FROM worker_jobs WHERE id = ?", (str(job_id),)).fetchone()
        return self._row_to_job(row) if row is not None else None

    def requeue_job(self, job_id: str, *, resume_memory: bool = True) -> dict[str, Any] | None:
        """Re-queue a stopped or failed job cleanly, preserving its saved worker memory."""
        job = self.get_job(job_id)
        if job is None:
            return None
        if job["status"] == "running":
            return job
        mem = self.get_memory(job["role"], job["working_dir"]) if resume_memory else None
        saved_conv = str((mem or {}).get("agy_conversation_id") or job.get("agy_conversation_id") or "")
        now = time.time()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE worker_jobs
                    SET status = 'queued', attempt = 0, resume_memory = ?,
                        agy_conversation_id = ?, error = '', finished_at = NULL,
                        next_retry_at = 0, updated_at = ?
                    WHERE id = ?
                    """,
                    (1 if resume_memory else 0, saved_conv, now, str(job_id)),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM worker_jobs WHERE id = ?", (str(job_id),)).fetchone()
        return self._row_to_job(row) if row is not None else None

    def recover_orphaned_running_jobs(self) -> int:
        """On server startup, recover any jobs left in `running` state from a prior crash."""
        now = time.time()
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    UPDATE worker_jobs
                    SET status = 'retrying',
                        error = 'Recovered after server restart; resuming from saved memory.',
                        next_retry_at = ?,
                        updated_at = ?
                    WHERE status = 'running'
                    """,
                    (now + 1.0, now),
                )
                conn.commit()
                return int(cur.rowcount or 0)

    def snapshot(self, limit: int = 40, *, max_concurrent: int = 1) -> dict[str, Any]:
        jobs = self.list_jobs(limit=limit)
        running = [j for j in jobs if j["status"] == "running"]
        queued = [j for j in jobs if j["status"] in ("queued", "retrying")]
        recent = [j for j in jobs if j["status"] not in _ACTIVE_STATUSES]
        memories = self.list_memories()
        return {
            "active": running[0] if running else None,
            "active_jobs": running,
            "max_concurrent": clamp_worker_concurrency(max_concurrent),
            "running_count": len(running),
            "queued_count": len(queued),
            "queued": queued,
            "recent": recent[:25],
            "jobs": jobs,
            "memories": memories,
        }

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> dict[str, Any]:
        try:
            steps = json.loads(row["steps_json"] or "[]")
            if not isinstance(steps, list):
                steps = []
        except (ValueError, TypeError):
            steps = []
        started = float(row["started_at"]) if row["started_at"] is not None else None
        finished = float(row["finished_at"]) if row["finished_at"] is not None else None
        elapsed = (
            round(max(0.0, (finished if finished is not None else time.time()) - started), 1)
            if started is not None
            else 0.0
        )
        try:
            depends_on = json.loads(row["depends_on_json"] or "[]") if "depends_on_json" in row.keys() else []
            if not isinstance(depends_on, list):
                depends_on = []
        except (ValueError, TypeError):
            depends_on = []
        keys = row.keys()
        return {
            "id": str(row["id"]),
            "role": str(row["role"]),
            "squad": str(row["squad"] or get_squad_for_role(str(row["role"]))),
            "task": str(row["task"]),
            "working_dir": str(row["working_dir"]),
            "model": str(row["model"] or "auto"),
            "effort": str(row["effort"] or ""),
            "status": str(row["status"]),
            "priority": int(row["priority"] or 0),
            "attempt": int(row["attempt"] or 0),
            "max_retries": int(row["max_retries"] or 0),
            "resume_memory": bool(row["resume_memory"]),
            "timeout_seconds": int(row["timeout_seconds"] or 900),
            "agy_conversation_id": str(row["agy_conversation_id"] or ""),
            "output_tail": str(row["output_tail"] or ""),
            "error": str(row["error"] or ""),
            "steps": steps,
            "depends_on": [str(d) for d in depends_on],
            "use_worktree": bool(row["use_worktree"]) if "use_worktree" in keys else False,
            "worktree_path": str(row["worktree_path"] or "") if "worktree_path" in keys else "",
            "worktree_branch": str(row["worktree_branch"] or "") if "worktree_branch" in keys else "",
            "auto_failover": bool(row["auto_failover"]) if "auto_failover" in keys else True,
            "failover_from": str(row["failover_from"] or "") if "failover_from" in keys else "",
            "created_at": float(row["created_at"]),
            "started_at": started,
            "finished_at": finished,
            "updated_at": float(row["updated_at"]),
            "elapsed_s": elapsed,
        }

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        try:
            history = json.loads(row["history_json"] or "[]")
            if not isinstance(history, list):
                history = []
        except (ValueError, TypeError):
            history = []
        return {
            "role": str(row["role"]),
            "squad": get_squad_for_role(str(row["role"])),
            "working_dir": str(row["working_dir"]),
            "agy_conversation_id": str(row["agy_conversation_id"] or ""),
            "last_model": str(row["last_model"] or ""),
            "last_effort": str(row["last_effort"] or ""),
            "run_count": int(row["run_count"] or 0),
            "summary": str(row["summary"] or ""),
            "history": history,
            "updated_at": float(row["updated_at"]),
        }


class SequentialWorkerQueue:
    """Configurable worker dispatcher (default 1-at-a-time; scales up to 12 parallel roles)."""

    def __init__(
        self,
        *,
        db_path: Path,
        profiles_dir: Path,
        data_dir: Path,
        agy_bin: str = "",
        models_conf_path: Path | None = None,
        accounts_report_path: Path | None = None,
        lock_path: Path | None = None,
        meta_path: Path | None = None,
        chat_bus: ChatBus | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        poll_interval: float = 0.5,
        retry_delay: float = 2.0,
        use_fast_home: bool = True,
        max_concurrent: int = 1,
        adaptive_concurrency: bool = False,
        auto_failover: bool = True,
        desktop_notifications: bool = False,
        worktrees_dir: Path | None = None,
    ) -> None:
        self.store = WorkerQueueStore(db_path)
        self.profiles_dir = Path(profiles_dir)
        self.data_dir = Path(data_dir)
        self.worktrees_dir = Path(worktrees_dir) if worktrees_dir is not None else (self.data_dir / "worktrees")
        self.agy_bin = agy_bin
        self.models_conf_path = models_conf_path or (self.profiles_dir / "models.conf")
        self.accounts_report_path = accounts_report_path or (self.profiles_dir / "accounts_report.json")
        self.lock_path = lock_path or Path("/tmp/agy_team_worker.lock")
        self.meta_path = meta_path or Path("/tmp/agy_team_worker.meta")
        self.chat_bus = chat_bus
        self.on_event = on_event
        self.poll_interval = max(0.1, float(poll_interval))
        self.retry_delay = max(0.1, float(retry_delay))
        self.use_fast_home = bool(use_fast_home)

        self._max_concurrent = clamp_worker_concurrency(max_concurrent)
        self._adaptive_concurrency = bool(adaptive_concurrency)
        self._auto_failover = bool(auto_failover)
        self._desktop_notifications = bool(desktop_notifications)
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._run_lock = threading.Lock()
        self._meta_lock = threading.Lock()
        self._active_jobs: dict[str, dict[str, Any]] = {}
        self._thread: threading.Thread | None = None

    def get_max_concurrent(self) -> int:
        with self._run_lock:
            return self._max_concurrent

    def set_max_concurrent(self, value: int) -> int:
        """Dynamically adjust parallel worker slots (1=sequential default, up to 12 parallel)."""
        clamped = clamp_worker_concurrency(value)
        with self._run_lock:
            self._max_concurrent = clamped
        self._refresh_meta_file()
        self._wake_event.set()
        self._emit_snapshot()
        return clamped

    def set_adaptive_concurrency(self, enabled: bool) -> bool:
        with self._run_lock:
            self._adaptive_concurrency = bool(enabled)
        self._wake_event.set()
        self._emit_snapshot()
        return self._adaptive_concurrency

    def set_auto_failover(self, enabled: bool) -> bool:
        with self._run_lock:
            self._auto_failover = bool(enabled)
        self._emit_snapshot()
        return self._auto_failover

    def set_desktop_notifications(self, enabled: bool) -> bool:
        with self._run_lock:
            self._desktop_notifications = bool(enabled)
        return self._desktop_notifications

    def get_effective_concurrency(self) -> dict[str, Any]:
        with self._run_lock:
            cfg = self._max_concurrent
            adaptive = self._adaptive_concurrency
        return compute_adaptive_concurrency(cfg, sample_host_resources(), adaptive_enabled=adaptive)

    def snapshot(self, limit: int = 40) -> dict[str, Any]:
        snap = self.store.snapshot(limit=limit, max_concurrent=self.get_max_concurrent())
        eff = self.get_effective_concurrency()
        snap["adaptive_concurrency"] = self._adaptive_concurrency
        snap["effective_max_concurrent"] = eff["effective"]
        snap["throttled"] = eff["throttled"]
        snap["auto_failover"] = self._auto_failover
        return snap

    def start(self) -> None:
        """Start the background worker dispatcher thread (idempotent)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self.store.recover_orphaned_running_jobs()
        self._thread = threading.Thread(target=self._loop, name="tcc-worker-queue", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        """Stop all running workers gracefully, save memories, and stop dispatcher thread."""
        self._stop_event.set()
        self._wake_event.set()
        with self._run_lock:
            entries = list(self._active_jobs.values())
            for entry in entries:
                cancel_ev = entry.get("cancel_event")
                if isinstance(cancel_ev, threading.Event):
                    cancel_ev.set()
            procs = [entry["proc"] for entry in entries if entry.get("proc") is not None]
            threads = [entry["thread"] for entry in entries if isinstance(entry.get("thread"), threading.Thread)]
        for proc in procs:
            _terminate_process_group(proc, grace_seconds=2.0)
        for t in threads:
            if t.is_alive():
                t.join(timeout=5.0)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._thread = None
        self._refresh_meta_file()

    def enqueue(
        self,
        *,
        role: str,
        task: str,
        working_dir: str | Path = "",
        model: str = "auto",
        effort: str = "",
        max_retries: int = 2,
        resume_memory: bool = True,
        priority: int = 0,
        timeout_seconds: int = 900,
        depends_on: list[str] | None = None,
        use_worktree: bool = False,
        auto_failover: bool | None = None,
    ) -> dict[str, Any]:
        role_dir = self.profiles_dir / (role or "").strip()
        if not role_dir.is_dir():
            raise ValueError(f"Profile directory not found for role '{role}': {role_dir}")
        use_failover = self._auto_failover if auto_failover is None else bool(auto_failover)
        job = self.store.enqueue(
            role=role,
            task=task,
            working_dir=working_dir,
            model=model,
            effort=effort,
            max_retries=max_retries,
            resume_memory=resume_memory,
            priority=priority,
            timeout_seconds=timeout_seconds,
            depends_on=depends_on,
            use_worktree=use_worktree,
            auto_failover=use_failover,
        )
        self._wake_event.set()
        self._emit_snapshot()
        return job

    def enqueue_dag(
        self,
        steps: list[dict[str, Any]],
        *,
        working_dir: str | Path = "",
        use_worktree: bool = False,
        auto_failover: bool | None = None,
    ) -> list[dict[str, Any]]:
        """Enqueue a DAG of worker steps resolving symbolic step keys in `depends_on`."""
        key_to_id: dict[str, str] = {}
        created: list[dict[str, Any]] = []
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            raw_deps = step.get("depends_on") if isinstance(step.get("depends_on"), list) else []
            resolved_deps = [key_to_id.get(str(d), str(d)) for d in raw_deps if str(d).strip()]
            job = self.enqueue(
                role=str(step.get("role") or ""),
                task=str(step.get("task") or ""),
                working_dir=str(step.get("working_dir") or working_dir),
                model=str(step.get("model") or "auto"),
                effort=str(step.get("effort") or ""),
                max_retries=int(step.get("max_retries", 2)),
                resume_memory=bool(step.get("resume_memory", True)),
                priority=int(step.get("priority", 0)),
                timeout_seconds=int(step.get("timeout_seconds", 900)),
                depends_on=resolved_deps,
                use_worktree=bool(step.get("use_worktree", use_worktree)),
                auto_failover=auto_failover,
            )
            sym_key = str(step.get("key") or f"step_{idx}")
            key_to_id[sym_key] = job["id"]
            created.append(job)
        return created

    def get_job_diff(self, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if job is None:
            return {"ok": False, "error": "Worker job not found."}
        if not job.get("worktree_path") and not job.get("worktree_branch"):
            return {"ok": False, "error": "Job was not executed in an isolated Git worktree."}
        return get_worktree_diff(job["worktree_path"], job["working_dir"], job["worktree_branch"])

    def merge_job_worktree(self, job_id: str, *, cleanup: bool = True) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if job is None:
            return {"ok": False, "error": "Worker job not found."}
        if not job.get("worktree_branch"):
            return {"ok": False, "error": "Job has no Git worktree branch to merge."}
        res = merge_worktree(
            job["working_dir"],
            job["worktree_path"],
            job["worktree_branch"],
            cleanup=cleanup,
            commit_message=f"tonytak worker ({job['role']}): {job['task'][:80]}",
            worktrees_base=self.worktrees_dir,
        )
        if res.get("ok") and res.get("cleaned"):
            self.store.update_job(job_id, worktree_path="", worktree_branch="")
            self._emit_snapshot()
        return res

    def discard_job_worktree(self, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if job is None:
            return {"ok": False, "error": "Worker job not found."}
        if not job.get("worktree_path") and not job.get("worktree_branch"):
            return {"ok": False, "error": "Job has no Git worktree to discard."}
        res = discard_worktree(
            job["working_dir"],
            job["worktree_path"],
            job["worktree_branch"],
            worktrees_base=self.worktrees_dir,
        )
        if res.get("ok"):
            self.store.update_job(job_id, worktree_path="", worktree_branch="")
            self._emit_snapshot()
        return res

    def stop_job(self, job_id: str) -> dict[str, Any] | None:
        """Stop a queued or currently running job cleanly while preserving its memory."""
        job = self.store.get_job(job_id)
        if job is None:
            return None
        if job["status"] in ("queued", "retrying"):
            updated = self.store.update_job(
                job_id,
                status="stopped",
                error="Stopped by user while queued.",
                finished_at=time.time(),
            )
            self._emit_snapshot()
            return updated
        if job["status"] == "running":
            proc = None
            with self._run_lock:
                entry = self._active_jobs.get(job_id)
                if entry is not None:
                    cancel_ev = entry.get("cancel_event")
                    if isinstance(cancel_ev, threading.Event):
                        cancel_ev.set()
                    proc = entry.get("proc")
            if proc is not None:
                _terminate_process_group(proc, grace_seconds=2.0)
            updated = self.store.update_job(
                job_id,
                status="stopped",
                error="Stopped by user (memory saved for resume).",
                finished_at=time.time(),
            )
            self._emit_snapshot()
            return updated
        return job

    def retry_job(self, job_id: str, *, resume_memory: bool = True) -> dict[str, Any] | None:
        updated = self.store.requeue_job(job_id, resume_memory=resume_memory)
        if updated is not None:
            self._wake_event.set()
            self._emit_snapshot()
        return updated

    def wait_for_job(self, job_id: str, timeout: float = 900.0) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(0.5, float(timeout))
        while time.monotonic() < deadline and not self._stop_event.is_set():
            job = self.store.get_job(job_id)
            if job is None or job["status"] not in _ACTIVE_STATUSES:
                return job
            time.sleep(0.25)
        return self.store.get_job(job_id)

    def _emit_snapshot(self) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event("worker_queue_update", self.snapshot())
        except Exception:
            pass

    def _refresh_meta_file(self) -> None:
        with self._run_lock:
            entries = [
                {
                    "job_id": str(e.get("job_id") or ""),
                    "role": str(e.get("role") or ""),
                    "model": redact_secrets(str(e.get("model") or "")),
                    "effort": str(e.get("effort") or ""),
                    "working_dir": str(e.get("working_dir") or ""),
                    "started_at": str(e.get("started_at") or ""),
                    "started_epoch": float(e.get("started_epoch") or 0.0),
                }
                for e in self._active_jobs.values()
                if e.get("started_meta")
            ]
            max_conc = self._max_concurrent

        with self._meta_lock:
            if not entries:
                try:
                    if self.meta_path.exists():
                        self.meta_path.unlink()
                except OSError:
                    pass
                return
            primary = entries[0]
            meta = {
                "job_id": primary["job_id"],
                "role": primary["role"],
                "model": primary["model"],
                "effort": primary["effort"],
                "working_dir": primary["working_dir"],
                "started_at": primary["started_at"],
                "started_epoch": primary["started_epoch"],
                "pid": os.getpid(),
                "active_count": len(entries),
                "max_concurrent": max_conc,
                "active_roles": [e["role"] for e in entries],
                "active_jobs": entries,
            }
            try:
                _write_meta_atomic(self.meta_path, meta)
            except OSError:
                pass

    def _post_bus(self, sender: str, recipient: str, content: str, msg_type: str = "status") -> None:
        if self.chat_bus is None:
            return
        try:
            self.chat_bus.post(
                sender=sender,
                recipient=recipient,
                content=redact_secrets(content),
                msg_type=msg_type,
                mirror_to_legacy=True,
            )
        except Exception:
            pass

    def _resolve_worker_model(self, role: str, requested_model: str, requested_effort: str) -> tuple[str, str]:
        model = (requested_model or "").strip()
        effort = (requested_effort or "").strip()
        if not model or model.lower() == "auto":
            conf = load_models_dict(self.models_conf_path)
            entry = conf.get(role) or {}
            model = str(entry.get("model") or "Gemini Hydrogen").strip()
            if not effort:
                effort = str(entry.get("effort") or "High").strip()

        role_models: list[dict[str, Any]] | None = None
        if self.accounts_report_path.is_file():
            try:
                rep = load_accounts_report(self.accounts_report_path, profiles_dir=self.profiles_dir)
                rec = next((r for r in rep.get("records") or [] if r.role == role), None)
                if rec is not None and rec.models:
                    role_models = list(rec.models)
            except Exception:
                role_models = None

        return resolve_agy_model_arg(model, effort, available_models=role_models)

    def _build_worker_prompt(
        self,
        job: dict[str, Any],
        mem: dict[str, Any] | None,
        *,
        resuming_native_conv: bool,
        retry_note: str = "",
    ) -> str:
        parts: list[str] = []
        if mem is not None and (not resuming_native_conv or retry_note):
            ledger = _format_memory_ledger(mem)
            if ledger:
                parts.append(ledger)
        if retry_note:
            parts.append(f"[Auto-Recovery Retry Attempt {job['attempt']}/{job['max_retries'] + 1}]: {retry_note}")
        if resuming_native_conv:
            parts.append(
                f"You are continuing your persistent session as role `{job['role']}` "
                f"in workspace `{job['working_dir']}`.\n"
                f"New / follow-up task:\n{job['task']}"
            )
        else:
            parts.append(
                f"You are role `{job['role']}` ({job['squad']}) working in `{job['working_dir']}`.\n"
                f"Task:\n{job['task']}\n\n"
                "Complete your assigned scope thoroughly, verify your work, and finish with a concise "
                "summary of files changed and verification results."
            )
        return "\n\n".join(parts)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            while not self._stop_event.is_set():
                eff_limit = self.get_effective_concurrency()["effective"]
                job = self.store.claim_next_job(max_concurrent=eff_limit)
                if job is None:
                    break
                cancel_ev = threading.Event()
                worker_thread = threading.Thread(
                    target=self._run_job_thread,
                    args=(job, cancel_ev),
                    name=f"tcc-worker-{job['role']}-{job['id'][-4:]}",
                    daemon=True,
                )
                with self._run_lock:
                    self._active_jobs[job["id"]] = {
                        "job_id": job["id"],
                        "role": job["role"],
                        "model": job.get("model", ""),
                        "effort": job.get("effort", ""),
                        "working_dir": job.get("working_dir", ""),
                        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "started_epoch": time.time(),
                        "started_meta": False,
                        "cancel_event": cancel_ev,
                        "proc": None,
                        "thread": worker_thread,
                    }
                worker_thread.start()
            self._wake_event.wait(timeout=self.poll_interval)
            self._wake_event.clear()

    def _run_job_thread(self, job: dict[str, Any], cancel_ev: threading.Event) -> None:
        job_id = job["id"]
        try:
            self._execute_job(job, cancel_ev)
        except Exception as exc:
            self.store.update_job(
                job_id,
                status="failed",
                error=f"Internal queue error: {exc}",
                finished_at=time.time(),
            )
            self._emit_snapshot()
        finally:
            with self._run_lock:
                self._active_jobs.pop(job_id, None)
            self._refresh_meta_file()
            self._wake_event.set()

    def _execute_single_invocation(
        self,
        *,
        job: dict[str, Any],
        agy_bin: str,
        cli_model: str,
        prompt: str,
        resume_conv_id: str,
        cancel_ev: threading.Event,
    ) -> dict[str, Any]:
        role = job["role"]
        exec_wd = str(job.get("worktree_path") or job["working_dir"])
        cwd_path = Path(exec_wd)
        if not cwd_path.is_dir():
            cwd_path = Path.cwd()

        if self.use_fast_home:
            _fh, env = prepare_fast_chat_home(
                role,
                self.profiles_dir,
                self.data_dir / "fast-homes",
            )
        else:
            env = build_role_env(role, self.profiles_dir)
        env["AGY_WORKER_ACTIVE"] = "1"

        cmd = [
            agy_bin,
            "--no-server",
            "--dangerously-skip-permissions",
            "--disable-slash-commands",
            "--output-format",
            "stream-json",
        ]
        if cli_model:
            cmd.extend(["--model", cli_model])
        if resume_conv_id:
            cmd.extend(["--conversation", resume_conv_id])
        cmd.extend(["-p", prompt])

        started = time.monotonic()
        learned_conv = resume_conv_id
        text_parts: list[str] = []
        stderr_lines: deque[str] = deque(maxlen=40)
        steps: list[dict[str, Any]] = []
        stream_error = ""
        timed_out = False
        cancelled = False

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd_path),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            return {
                "ok": False,
                "returncode": None,
                "cancelled": False,
                "timed_out": False,
                "conversation_id": learned_conv,
                "output": "",
                "error": redact_secrets(f"Failed to launch agy: {exc}"),
                "steps": [],
                "duration_seconds": 0.0,
            }

        with self._run_lock:
            entry = self._active_jobs.get(job["id"])
            if entry is not None:
                entry["proc"] = proc

        done_ev = threading.Event()
        timeout_s = max(_MIN_TIMEOUT, int(job.get("timeout_seconds") or 900))

        def _watchdog() -> None:
            nonlocal timed_out, cancelled
            deadline = started + timeout_s
            while not done_ev.is_set():
                if cancel_ev.is_set() or self._stop_event.is_set():
                    cancelled = True
                    _terminate_process_group(proc, grace_seconds=2.0)
                    return
                if time.monotonic() >= deadline:
                    timed_out = True
                    _terminate_process_group(proc, grace_seconds=2.0)
                    return
                done_ev.wait(0.1)

        def _read_stderr() -> None:
            if proc.stderr is None:
                return
            try:
                for raw in iter(proc.stderr.readline, ""):
                    clean = redact_secrets(raw.rstrip("\r\n"))
                    if clean:
                        stderr_lines.append(clean)
            except (OSError, ValueError):
                pass

        t_watch = threading.Thread(target=_watchdog, daemon=True)
        t_err = threading.Thread(target=_read_stderr, daemon=True)
        t_watch.start()
        t_err.start()

        last_push = 0.0
        try:
            if proc.stdout is not None:
                for raw_line in iter(proc.stdout.readline, ""):
                    if cancel_ev.is_set() or self._stop_event.is_set():
                        cancelled = True
                        break
                    parsed = parse_stream_json_line(raw_line)
                    cid = str(parsed.get("conversation_id") or "").strip()
                    if cid and cid != learned_conv:
                        learned_conv = cid
                        # Persist conversation_id IMMEDIATELY so even an early stop remembers this session!
                        self.store.update_job(job["id"], agy_conversation_id=learned_conv)
                        self.store.record_memory_checkpoint(
                            role=role,
                            working_dir=job["working_dir"],
                            agy_conversation_id=learned_conv,
                            model=cli_model,
                            increment_run=False,
                        )
                    kind = parsed.get("kind")
                    if kind == "text":
                        delta = str(parsed.get("text") or "")
                        if delta:
                            text_parts.append(delta)
                    elif kind == "tool":
                        title = str(parsed.get("title") or "tool")
                        status = str(parsed.get("status") or "running")
                        steps.append({"title": title, "status": status})
                        if len(steps) > 25:
                            steps = steps[-25:]
                    elif kind == "result":
                        res_txt = str(parsed.get("text") or "")
                        if res_txt and not "".join(text_parts).strip():
                            text_parts.append(res_txt)
                        if parsed.get("is_error"):
                            stream_error = redact_secrets(str(parsed.get("error") or "Worker returned error."))
                    elif kind == "raw":
                        rt = str(parsed.get("text") or "")
                        if rt:
                            text_parts.append(rt + "\n")

                    now_m = time.monotonic()
                    if now_m - last_push >= 0.8:
                        last_push = now_m
                        self.store.update_job(
                            job["id"],
                            output_tail="".join(text_parts),
                            steps=steps,
                        )
                        self._emit_snapshot()
        finally:
            done_ev.set()
            t_watch.join(timeout=2.0)
            if cancelled and proc.poll() is None:
                _terminate_process_group(proc, grace_seconds=2.0)
            try:
                rc = proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                _terminate_process_group(proc, grace_seconds=2.0)
                rc = proc.returncode
            t_err.join(timeout=2.0)
            for strm in (proc.stdout, proc.stderr):
                if strm is not None:
                    try:
                        strm.close()
                    except OSError:
                        pass
            with self._run_lock:
                entry = self._active_jobs.get(job["id"])
                if entry is not None and entry.get("proc") is proc:
                    entry["proc"] = None

        if cancel_ev.is_set() or self._stop_event.is_set():
            cancelled = True

        output_full = redact_secrets("".join(text_parts)).strip()
        err_text = stream_error
        if not err_text and timed_out:
            err_text = f"Worker timed out after {timeout_s}s."
        elif not err_text and cancelled:
            err_text = "Worker stopped by user."
        elif not err_text and rc not in (0, None):
            err_text = redact_secrets("\n".join(stderr_lines).strip() or f"Worker exited with code {rc}.")

        ok = (not cancelled) and (not timed_out) and (not stream_error) and rc == 0
        return {
            "ok": ok,
            "returncode": rc,
            "cancelled": cancelled,
            "timed_out": timed_out,
            "conversation_id": learned_conv,
            "output": output_full,
            "error": err_text,
            "steps": steps,
            "duration_seconds": round(time.monotonic() - started, 2),
        }

    def _execute_job(self, job: dict[str, Any], cancel_ev: threading.Event) -> None:
        job_id = job["id"]
        role = job["role"]
        agy_bin = detect_agy_bin(self.agy_bin)
        if not agy_bin:
            self.store.update_job(
                job_id,
                status="failed",
                error="agy CLI binary not found.",
                finished_at=time.time(),
            )
            self._emit_snapshot()
            return

        cli_model, eff = self._resolve_worker_model(role, job["model"], job["effort"])
        mem = self.store.get_memory(role, job["working_dir"]) if job["resume_memory"] else None
        resume_conv = (
            str((mem or {}).get("agy_conversation_id") or job.get("agy_conversation_id") or "").strip()
            if job["resume_memory"]
            else ""
        )
        retry_note = str(job.get("error") or "") if int(job["attempt"]) > 1 else ""
        prompt = self._build_worker_prompt(
            job,
            mem,
            resuming_native_conv=bool(resume_conv),
            retry_note=retry_note,
        )

        self.store.update_job(job_id, model=cli_model, effort=eff, agy_conversation_id=resume_conv)
        if job.get("use_worktree") and not job.get("worktree_path") and is_git_repo(job["working_dir"]):
            wt = create_worktree(job["working_dir"], self.worktrees_dir, job_id, role)
            if wt.get("ok"):
                job = self.store.update_job(
                    job_id,
                    worktree_path=wt["worktree_path"],
                    worktree_branch=wt["branch"],
                ) or job
                self._post_bus(role, "all", f"🌿 Isolated Git worktree created: {wt['branch']}")
        with self._run_lock:
            entry = self._active_jobs.get(job_id)
            if entry is not None:
                entry["model"] = redact_secrets(cli_model)
                entry["effort"] = eff
        self._emit_snapshot()
        max_conc = self.get_max_concurrent()
        mode_tag = f"parallel {max_conc}x" if max_conc > 1 else "sequential 1x"
        self._post_bus(
            role,
            "all",
            f"▶️ Started queued job {job_id} ({mode_tag}, attempt {job['attempt']}/{job['max_retries'] + 1}, "
            f"{'resuming memory' if resume_conv else 'fresh'}): {job['task'][:160]}",
        )

        # In sequential mode (max_concurrent=1) use the global worker lock;
        # in parallel mode (>1) use a per-role lock so distinct accounts run truly in parallel.
        safe_role = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in role) or "worker"
        target_lock_path = (
            self.lock_path
            if max_conc <= 1
            else (self.lock_path.parent / f"{self.lock_path.stem}_{safe_role}{self.lock_path.suffix}")
        )

        lock_fh = None
        try:
            target_lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock_fh = open(target_lock_path, "a+", encoding="utf-8")
            # Wait cleanly if an external CLI worker currently holds the lock
            while not self._stop_event.is_set() and not cancel_ev.is_set():
                try:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(0.25)

            if cancel_ev.is_set() or self._stop_event.is_set():
                self.store.update_job(job_id, status="stopped", error="Stopped before start.", finished_at=time.time())
                self._emit_snapshot()
                return

            with self._run_lock:
                entry = self._active_jobs.get(job_id)
                if entry is not None:
                    entry["started_meta"] = True
                    entry["started_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    entry["started_epoch"] = time.time()
            self._refresh_meta_file()

            res = self._execute_single_invocation(
                job=job,
                agy_bin=agy_bin,
                cli_model=cli_model,
                prompt=prompt,
                resume_conv_id=resume_conv,
                cancel_ev=cancel_ev,
            )

            # Seamless fallback if `--conversation <old_id>` was rejected/expired:
            # retry immediately without `--conversation` while injecting the full persistent memory ledger!
            if (
                not res["ok"]
                and not res["cancelled"]
                and not res["timed_out"]
                and resume_conv
                and any(
                    kw in (res["error"] or "").lower()
                    for kw in ("conversation", "not found", "invalid", "resume", "unknown session")
                )
            ):
                fallback_prompt = self._build_worker_prompt(
                    job,
                    mem,
                    resuming_native_conv=False,
                    retry_note="Resuming from persistent SQLite memory ledger after prior session expired.",
                )
                res = self._execute_single_invocation(
                    job=job,
                    agy_bin=agy_bin,
                    cli_model=cli_model,
                    prompt=fallback_prompt,
                    resume_conv_id="",
                    cancel_ev=cancel_ev,
                )
        finally:
            if lock_fh is not None:
                try:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    lock_fh.close()
                except OSError:
                    pass
            with self._run_lock:
                entry = self._active_jobs.get(job_id)
                if entry is not None:
                    entry["started_meta"] = False
            self._refresh_meta_file()

        now = time.time()
        learned_conv = str(res.get("conversation_id") or resume_conv)
        summary_text = (res.get("output") or "").strip()[-1200:]

        if res["ok"]:
            self.store.record_memory_checkpoint(
                role=role,
                working_dir=job["working_dir"],
                agy_conversation_id=learned_conv,
                model=cli_model,
                effort=eff,
                task=job["task"],
                status="done",
                summary=summary_text,
                duration_seconds=res["duration_seconds"],
                increment_run=True,
            )
            self.store.update_job(
                job_id,
                status="done",
                agy_conversation_id=learned_conv,
                output_tail=res["output"],
                steps=res["steps"],
                error="",
                finished_at=now,
            )
            self._post_bus(role, "all", f"✅ Completed job {job_id} ({res['duration_seconds']}s): {summary_text[:220]}")
            self._notify(
                f"Worker @{role} finished",
                f"{job['task'][:100]} ({res['duration_seconds']}s)",
                kind="success",
            )
        elif res["cancelled"]:
            # ALWAYS checkpoint memory on stop so restarting later picks up where it stopped!
            self.store.record_memory_checkpoint(
                role=role,
                working_dir=job["working_dir"],
                agy_conversation_id=learned_conv,
                model=cli_model,
                effort=eff,
                task=job["task"],
                status="stopped",
                summary=summary_text or "Interrupted by stop request; resume from here.",
                error=res["error"],
                duration_seconds=res["duration_seconds"],
                increment_run=True,
            )
            self.store.update_job(
                job_id,
                status="stopped",
                agy_conversation_id=learned_conv,
                output_tail=res["output"],
                steps=res["steps"],
                error=res["error"] or "Stopped by user (memory saved).",
                finished_at=now,
            )
            self._post_bus(role, "admin", f"⏸ Stopped job {job_id} (memory saved for resume).")
        else:
            # Record failure checkpoint in memory AND auto-retry if retries remain!
            self.store.record_memory_checkpoint(
                role=role,
                working_dir=job["working_dir"],
                agy_conversation_id=learned_conv,
                model=cli_model,
                effort=eff,
                task=job["task"],
                status="failed",
                summary=summary_text,
                error=res["error"],
                duration_seconds=res["duration_seconds"],
                increment_run=True,
            )
            can_retry = int(job["attempt"]) <= int(job["max_retries"])
            failover_target: dict[str, Any] | None = None
            if (
                can_retry
                and not self._stop_event.is_set()
                and bool(job.get("auto_failover", self._auto_failover))
                and is_quota_or_rate_limit_error(res["error"])
            ):
                failover_target = self._pick_failover_role(role, job.get("failover_from", ""), cli_model)

            if failover_target is not None:
                new_role = str(failover_target["role"])
                prev_chain = ",".join(
                    p for p in [str(job.get("failover_from") or ""), role] if p
                )
                self.store.update_job(
                    job_id,
                    role=new_role,
                    squad=get_squad_for_role(new_role),
                    failover_from=prev_chain,
                    agy_conversation_id="",
                    status="retrying",
                    output_tail=res["output"],
                    steps=res["steps"],
                    error=f"Quota failover from @{role} -> @{new_role}: {res['error'][:160]}",
                    next_retry_at=now + self.retry_delay,
                    finished_at=None,
                )
                self._post_bus(
                    "system",
                    "all",
                    f"⚡ Auto-failover: @{role} hit quota/rate-limit -> switching job {job_id} to @{new_role} "
                    f"({failover_target.get('quota_pct', '?')}% quota left).",
                )
                self._notify(
                    f"Quota Auto-Failover -> @{new_role}",
                    f"@{role} hit quota limit; continuing job on @{new_role}.",
                    kind="warning",
                )
                self._wake_event.set()
            elif can_retry and not self._stop_event.is_set():
                self.store.update_job(
                    job_id,
                    status="retrying",
                    agy_conversation_id=learned_conv,
                    output_tail=res["output"],
                    steps=res["steps"],
                    error=res["error"],
                    next_retry_at=now + self.retry_delay,
                    finished_at=None,
                )
                self._post_bus(
                    role,
                    "admin",
                    f"🔁 Job {job_id} hit error ({res['error'][:140]}); auto-retrying with saved memory…",
                )
                self._wake_event.set()
            else:
                self.store.update_job(
                    job_id,
                    status="failed",
                    agy_conversation_id=learned_conv,
                    output_tail=res["output"],
                    steps=res["steps"],
                    error=res["error"],
                    finished_at=now,
                )
                self._post_bus(
                    role,
                    "admin",
                    f"❌ Job {job_id} failed after {job['attempt']} attempts: {res['error'][:180]}",
                )
                self._notify(
                    f"Worker @{role} failed",
                    res["error"][:140],
                    kind="error",
                )

        self._emit_snapshot()

    def _notify(self, title: str, body: str, *, kind: str = "info") -> None:
        if self._desktop_notifications:
            urg = "critical" if kind == "error" else "normal"
            send_desktop_notification(title, body, urgency=urg, enabled=True)
        if self.on_event is not None:
            try:
                self.on_event("notification", {"title": title, "body": body, "kind": kind})
            except Exception:
                pass

    def _pick_failover_role(self, failed_role: str, prior_chain: str, model: str) -> dict[str, Any] | None:
        excluded = {r.strip().lower() for r in prior_chain.split(",") if r.strip()}
        excluded.add(failed_role.strip().lower())
        try:
            rep = load_accounts_report(self.accounts_report_path, profiles_dir=self.profiles_dir)
            records = list(rep.get("records") or [])
        except Exception:
            records = []
        picked = pick_best_account(
            records,
            requested_model=model,
            exclude_roles=excluded,
            allow_host=False,
        )
        if picked.get("ok") and picked.get("role"):
            cand_dir = self.profiles_dir / str(picked["role"])
            if cand_dir.is_dir():
                return picked
        # Fallback to any other existing worker profile directory if report lacks active entries
        try:
            for entry in sorted(self.profiles_dir.iterdir(), key=lambda p: p.name):
                if (
                    entry.is_dir()
                    and not entry.name.startswith(".")
                    and entry.name.lower() not in excluded
                    and entry.name.lower() not in _RESERVED_ROLES
                    and _SAFE_ROLE_RE.fullmatch(entry.name)
                ):
                    return {"ok": True, "role": entry.name, "quota_pct": 50.0}
        except OSError:
            pass
        return None
