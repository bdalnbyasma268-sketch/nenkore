"""Thread-safe SQLite WAL event bus with legacy group_chat.log compatibility."""

from __future__ import annotations

import collections
import datetime as dt
import fcntl
import hashlib
import json
import re
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import (
    MESSAGE_TYPES,
    OUTGOING_SENDERS,
    ROLE_COLORS,
    SQUAD_CHANNELS,
    WORKER_ROLES,
    ChatMessage,
    get_squad_for_role,
    redact_secrets,
)

_LEGACY_LINE_RE = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\] \[([^\s\]]+) -> ([^\s\]]+)\]: ?(.*)$"
)
_CTRL_WS_RE = re.compile(r"[\r\n\t]+")
_ROLE_CLEAN_RE = re.compile(r"[\x00-\x1f\x7f\s]+")

_SQUAD_CHANNEL_ROLES: dict[str, tuple[str, ...]] = {
    channel_id: roles for channel_id, _, roles in SQUAD_CHANNELS
}
_SQUAD_CHANNEL_LABELS: dict[str, str] = {
    channel_id: label for channel_id, label, _ in SQUAD_CHANNELS
}
_VALID_MSG_TYPES: frozenset[str] = frozenset(MESSAGE_TYPES)

_DEFAULT_SYNC_TAIL = 300
_MAX_QUERY_LIMIT = 1000


def _sanitize_single_line(text: str) -> str:
    """Collapse newlines/tabs to single spaces for safe legacy log formatting."""
    return _CTRL_WS_RE.sub(" ", text).strip()


def _normalize_actor(value: str, fallback: str) -> str:
    """Normalize a sender/recipient/channel token safely."""
    cleaned = _ROLE_CLEAN_RE.sub("", (value or "").strip()).lstrip("@")
    return cleaned or fallback


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _compute_legacy_hash(
    ts: str,
    sender: str,
    recipient: str,
    single_line_content: str,
    occurrence: int = 1,
) -> str:
    """Compute a deterministic SHA-256 hash for idempotent legacy log sync."""
    payload = f"{ts}|{sender}|{recipient}|{single_line_content}|{occurrence}"
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()


def _parse_ts_to_epoch(ts: str) -> float:
    """Parse a legacy timestamp string into Unix epoch seconds."""
    try:
        return dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return time.time()


def _infer_msg_type(content: str) -> str:
    """Infer structured message type from legacy free-text log content."""
    low = content.strip().lower()
    if (
        "[bug]" in low
        or "bug_report" in low
        or low.startswith(("bug report:", "bug:"))
        or "❌" in content
        or "توقفت المهمة" in content
    ):
        return "bug_report"
    if "[handoff]" in low or "handoff" in low or low.startswith("handoff:") or "تسليم" in content:
        return "handoff"
    if "[task]" in low or low.startswith("task:") or "▶️" in content or "استلمت" in content:
        return "task"
    if "[status]" in low or low.startswith("status:") or "✅" in content or "انتهيت" in content:
        return "status"
    return "chat"


def _derive_channel(sender: str, recipient: str, channel: str, source: str) -> str:
    """Derive canonical channel identifier for a message."""
    if source == "ai_commander":
        return "ai_commander"
    explicit = _normalize_actor(channel, "")
    if explicit:
        return explicit
    norm_recipient = _normalize_actor(recipient, "all")
    if norm_recipient in _SQUAD_CHANNEL_ROLES:
        return norm_recipient
    if norm_recipient == "all":
        return "all"
    return norm_recipient


class ChatBus:
    """Thread-safe SQLite WAL message bus with atomic legacy log mirroring."""

    def __init__(
        self,
        db_path: Path,
        legacy_log_path: Path | None = None,
        legacy_lock_path: Path | None = None,
        group_bin: Path | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.legacy_log_path = Path(legacy_log_path) if legacy_log_path is not None else None
        if legacy_lock_path is not None:
            self.legacy_lock_path = Path(legacy_lock_path)
        elif self.legacy_log_path is not None:
            self.legacy_lock_path = self.legacy_log_path.parent / f".{self.legacy_log_path.name}.lock"
        else:
            self.legacy_lock_path = None
        self.group_bin = Path(group_bin) if group_bin is not None else None
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.init_db()

    def init_db(self) -> None:
        """Open SQLite WAL connection and initialize schema and indexes."""
        with self._lock:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            if self._conn is None:
                conn = sqlite3.connect(
                    str(self.db_path),
                    timeout=5.0,
                    check_same_thread=False,
                )
                conn.row_factory = sqlite3.Row
                self._conn = conn
            conn = self._conn
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    epoch REAL NOT NULL,
                    sender TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    msg_type TEXT NOT NULL DEFAULT 'chat',
                    content TEXT NOT NULL,
                    parent_id INTEGER,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    source TEXT NOT NULL DEFAULT 'bus',
                    legacy_hash TEXT UNIQUE
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_channel_id ON messages(channel, id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_msg_type_id ON messages(msg_type, id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_parent_id ON messages(parent_id, id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_sender_recipient "
                "ON messages(sender, recipient, id)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.init_db()
        assert self._conn is not None
        return self._conn

    def _mirror_to_legacy(
        self,
        ts: str,
        sender: str,
        recipient: str,
        single_line: str,
        *,
        use_group_bin: bool = False,
    ) -> tuple[str | None, str | None, str]:
        """Mirror a sanitized single-line entry to legacy log and return (legacy_hash, err, ts)."""
        if use_group_bin and self.group_bin is not None and self.group_bin.is_file():
            try:
                proc = subprocess.run(
                    [str(self.group_bin), sender, recipient, single_line],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return None, redact_secrets(str(exc)), ts
            if proc.returncode != 0:
                err_text = (proc.stderr or proc.stdout or f"group exited {proc.returncode}").strip()
                return None, redact_secrets(err_text), ts
            stdout_line = (proc.stdout or "").strip()
            match = _LEGACY_LINE_RE.match(stdout_line)
            if match:
                m_ts, m_sender, m_recipient, m_content = match.groups()
                occurrence = 1
                if self.legacy_log_path is not None and self.legacy_log_path.is_file():
                    occurrence = max(1, self._count_tail_matches(stdout_line))
                return (
                    _compute_legacy_hash(m_ts, m_sender, m_recipient, m_content, occurrence),
                    None,
                    m_ts,
                )
            return _compute_legacy_hash(ts, sender, recipient, single_line, 1), None, ts

        if self.legacy_log_path is None:
            return None, None, ts

        lock_path = self.legacy_lock_path
        if lock_path is None:
            lock_path = self.legacy_log_path.parent / f".{self.legacy_log_path.name}.lock"

        line = f"[{ts}] [{sender} -> {recipient}]: {single_line}"
        try:
            self.legacy_log_path.parent.mkdir(parents=True, exist_ok=True)
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            with open(lock_path, "a+", encoding="utf-8") as lock_fh:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                try:
                    existing_count = 0
                    if self.legacy_log_path.is_file():
                        with open(self.legacy_log_path, encoding="utf-8", errors="replace") as rf:
                            tail = collections.deque(rf, maxlen=_DEFAULT_SYNC_TAIL)
                        for raw_line in tail:
                            if raw_line.rstrip("\r\n") == line:
                                existing_count += 1
                    with open(self.legacy_log_path, "a", encoding="utf-8") as wf:
                        wf.write(line + "\n")
                        wf.flush()
                finally:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            return None, redact_secrets(str(exc)), ts

        legacy_hash = _compute_legacy_hash(ts, sender, recipient, single_line, existing_count + 1)
        return legacy_hash, None, ts

    def _count_tail_matches(self, exact_line: str) -> int:
        if self.legacy_log_path is None or not self.legacy_log_path.is_file():
            return 0
        lock_path = self.legacy_lock_path
        if lock_path is None:
            lock_path = self.legacy_log_path.parent / f".{self.legacy_log_path.name}.lock"
        count = 0
        try:
            with open(lock_path, "a+", encoding="utf-8") as lock_fh:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_SH)
                try:
                    with open(self.legacy_log_path, encoding="utf-8", errors="replace") as rf:
                        tail = collections.deque(rf, maxlen=_DEFAULT_SYNC_TAIL)
                    for raw_line in tail:
                        if raw_line.rstrip("\r\n") == exact_line:
                            count += 1
                finally:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            return 0
        return count

    def post(
        self,
        sender: str,
        recipient: str,
        content: str,
        channel: str = "",
        msg_type: str = "chat",
        parent_id: int | None = None,
        metadata: dict[str, Any] | None = None,
        source: str = "bus",
        mirror_to_legacy: bool = True,
        *,
        use_group_bin: bool = False,
    ) -> ChatMessage:
        """Validate, redact secrets, persist a message to SQLite WAL, and optionally mirror it."""
        clean_type = (msg_type or "chat").strip()
        if clean_type not in _VALID_MSG_TYPES:
            raise ValueError(
                f"Invalid msg_type '{clean_type}'. Allowed values: {list(MESSAGE_TYPES)}"
            )
        if not isinstance(content, str):
            raise ValueError("Message content must be a string.")
        redacted_content = redact_secrets(content).strip()
        if not redacted_content:
            raise ValueError("Message content must be non-empty.")

        clean_sender = _normalize_actor(sender, "admin")
        clean_recipient = _normalize_actor(recipient, "all")
        clean_source = (source or "bus").strip() or "bus"
        clean_channel = _derive_channel(clean_sender, clean_recipient, channel, clean_source)
        epoch = time.time()
        ts = dt.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")
        safe_metadata: dict[str, Any] = _redact_metadata(metadata) if metadata else {}

        legacy_hash: str | None = None
        should_mirror = (
            mirror_to_legacy
            and clean_source != "ai_commander"
            and (self.legacy_log_path is not None or (use_group_bin and self.group_bin is not None))
        )
        if should_mirror:
            single_line = _sanitize_single_line(redacted_content)
            legacy_hash, mirror_error, mirrored_ts = self._mirror_to_legacy(
                ts,
                clean_sender,
                clean_recipient,
                single_line,
                use_group_bin=use_group_bin,
            )
            if mirrored_ts != ts:
                ts = mirrored_ts
                epoch = _parse_ts_to_epoch(ts)
            if mirror_error:
                safe_metadata["mirror_error"] = mirror_error

        metadata_json = json.dumps(safe_metadata, ensure_ascii=False)
        with self._lock:
            conn = self._require_conn()
            cur = conn.execute(
                """
                INSERT INTO messages (
                    ts, epoch, sender, recipient, channel, msg_type,
                    content, parent_id, metadata_json, source, legacy_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    epoch,
                    clean_sender,
                    clean_recipient,
                    clean_channel,
                    clean_type,
                    redacted_content,
                    parent_id,
                    metadata_json,
                    clean_source,
                    legacy_hash,
                ),
            )
            row_id = int(cur.lastrowid or 0)
            conn.commit()

        return ChatMessage(
            id=row_id,
            ts=ts,
            epoch=epoch,
            sender=clean_sender,
            recipient=clean_recipient,
            channel=clean_channel,
            msg_type=clean_type,
            content=redacted_content,
            parent_id=parent_id,
            metadata=safe_metadata,
            source=clean_source,
            role_color=ROLE_COLORS.get(clean_sender, "#94a3b8"),
            squad_label=get_squad_for_role(clean_sender),
            is_outgoing=clean_sender in OUTGOING_SENDERS,
        )

    def _build_channel_clause(self, channel: str) -> tuple[str, list[Any]]:
        norm = _normalize_actor(channel, "all")
        if norm == "ai_commander":
            return "channel = ?", ["ai_commander"]
        if norm == "all":
            return "channel != ?", ["ai_commander"]
        if norm in _SQUAD_CHANNEL_ROLES:
            roles = _SQUAD_CHANNEL_ROLES[norm]
            placeholders = ",".join("?" for _ in roles)
            clause = (
                "channel != ? AND (channel = ? "
                f"OR sender IN ({placeholders}) "
                f"OR recipient IN ({placeholders}))"
            )
            params: list[Any] = ["ai_commander", norm, *roles, *roles]
            return clause, params
        return (
            "channel != ? AND (channel = ? OR sender = ? OR recipient = ?)",
            ["ai_commander", norm, norm, norm],
        )

    def query(
        self,
        channel: str = "all",
        limit: int = 150,
        msg_type: str | None = None,
        search: str = "",
        parent_id: int | None = None,
        after_id: int = 0,
    ) -> list[ChatMessage]:
        """Query messages with channel routing, type filter, search, threading, and incremental polling."""
        clamped_limit = max(1, min(int(limit), _MAX_QUERY_LIMIT))
        clauses: list[str] = []
        params: list[Any] = []

        if parent_id is None:
            ch_clause, ch_params = self._build_channel_clause(channel)
            clauses.append(ch_clause)
            params.extend(ch_params)
        else:
            clauses.append("parent_id = ?")
            params.append(int(parent_id))

        if msg_type and msg_type != "all":
            clean_type = msg_type.strip()
            if clean_type not in _VALID_MSG_TYPES:
                raise ValueError(
                    f"Invalid msg_type '{clean_type}'. Allowed values: {list(MESSAGE_TYPES)}"
                )
            clauses.append("msg_type = ?")
            params.append(clean_type)

        clean_search = (search or "").strip().lower()
        if clean_search:
            pattern = f"%{_escape_like(clean_search)}%"
            clauses.append(
                "(LOWER(content) LIKE ? ESCAPE '\\' "
                "OR LOWER(sender) LIKE ? ESCAPE '\\' "
                "OR LOWER(recipient) LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern])

        after_int = int(after_id or 0)
        if after_int > 0:
            clauses.append("id > ?")
            params.append(after_int)

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        ascending = after_int > 0 or parent_id is not None
        order_sql = "ASC" if ascending else "DESC"
        sql = f"SELECT * FROM messages WHERE {where_sql} ORDER BY id {order_sql} LIMIT ?"
        params.append(clamped_limit)

        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(sql, params).fetchall()

        messages = [self._row_to_message(row) for row in rows]
        if not ascending:
            messages.reverse()
        return messages

    def get_thread(self, parent_id: int) -> list[ChatMessage]:
        """Return a parent message and all of its replies ordered chronologically."""
        pid = int(parent_id)
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                "SELECT * FROM messages WHERE id = ? OR parent_id = ? ORDER BY id ASC",
                (pid, pid),
            ).fetchall()
        return [self._row_to_message(row) for row in rows]

    def sync_legacy_log(self, max_lines: int = _DEFAULT_SYNC_TAIL) -> int:
        """Idempotently import new lines from the legacy group_chat.log under a shared flock."""
        if self.legacy_log_path is None or not self.legacy_log_path.is_file():
            return 0
        lock_path = self.legacy_lock_path
        if lock_path is None:
            lock_path = self.legacy_log_path.parent / f".{self.legacy_log_path.name}.lock"

        clamped_max = max(1, int(max_lines))
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            with open(lock_path, "a+", encoding="utf-8") as lock_fh:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_SH)
                try:
                    with open(self.legacy_log_path, encoding="utf-8", errors="replace") as rf:
                        tail = list(collections.deque(rf, maxlen=clamped_max))
                finally:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            return 0

        seen_counts: dict[tuple[str, str, str, str], int] = {}
        imported = 0
        with self._lock:
            conn = self._require_conn()
            for raw_line in tail:
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                match = _LEGACY_LINE_RE.match(line)
                if not match:
                    continue
                ts, raw_sender, raw_recipient, raw_content = match.groups()
                clean_sender = _normalize_actor(raw_sender, "system")
                clean_recipient = _normalize_actor(raw_recipient, "all")
                redacted = redact_secrets(raw_content).strip()
                if not redacted:
                    continue
                single_line = _sanitize_single_line(redacted)
                key = (ts, clean_sender, clean_recipient, single_line)
                occurrence = seen_counts.get(key, 0) + 1
                seen_counts[key] = occurrence
                legacy_hash = _compute_legacy_hash(
                    ts,
                    clean_sender,
                    clean_recipient,
                    single_line,
                    occurrence,
                )
                channel = _derive_channel(clean_sender, clean_recipient, "", "legacy_log")
                msg_type = _infer_msg_type(redacted)
                epoch = _parse_ts_to_epoch(ts)
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO messages (
                        ts, epoch, sender, recipient, channel, msg_type,
                        content, parent_id, metadata_json, source, legacy_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '{}', 'legacy_log', ?)
                    """,
                    (
                        ts,
                        epoch,
                        clean_sender,
                        clean_recipient,
                        channel,
                        msg_type,
                        redacted,
                        legacy_hash,
                    ),
                )
                if cur.rowcount > 0:
                    imported += 1
            now_str = str(int(time.time()))
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('last_legacy_sync_ts', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (now_str,),
            )
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('last_legacy_sync_imported', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(imported),),
            )
            conn.commit()
        return imported

    def list_channels(self) -> list[dict[str, Any]]:
        """Return sidebar channel definitions with live message counts."""
        channels: list[dict[str, Any]] = []
        with self._lock:
            conn = self._require_conn()

            ai_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE channel = 'ai_commander'"
                ).fetchone()[0]
            )
            channels.append(
                {
                    "id": "ai_commander",
                    "label": "AI Commander",
                    "kind": "ai",
                    "roles": ["altoy"],
                    "count": ai_count,
                }
            )

            all_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE channel != 'ai_commander'"
                ).fetchone()[0]
            )
            channels.append(
                {
                    "id": "all",
                    "label": "All Team",
                    "kind": "global",
                    "roles": list(WORKER_ROLES),
                    "count": all_count,
                }
            )

            for squad_id, label, roles in SQUAD_CHANNELS:
                ch_clause, ch_params = self._build_channel_clause(squad_id)
                count = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM messages WHERE {ch_clause}",
                        ch_params,
                    ).fetchone()[0]
                )
                channels.append(
                    {
                        "id": squad_id,
                        "label": label,
                        "kind": "squad",
                        "roles": list(roles),
                        "count": count,
                    }
                )

            known_roles = list(WORKER_ROLES)
            seen_ids = {"ai_commander", "all", *_SQUAD_CHANNEL_LABELS.keys(), *known_roles}
            extra_rows = conn.execute(
                """
                SELECT DISTINCT channel FROM messages
                WHERE channel != 'ai_commander' AND channel != 'all'
                ORDER BY channel ASC
                """
            ).fetchall()
            for row in extra_rows:
                ch_name = str(row[0] or "").strip()
                if ch_name and ch_name not in seen_ids:
                    known_roles.append(ch_name)
                    seen_ids.add(ch_name)

            for role in known_roles:
                ch_clause, ch_params = self._build_channel_clause(role)
                count = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM messages WHERE {ch_clause}",
                        ch_params,
                    ).fetchone()[0]
                )
                channels.append(
                    {
                        "id": role,
                        "label": f"@{role}",
                        "kind": "role",
                        "roles": [role],
                        "count": count,
                    }
                )
        return channels

    def _row_to_message(self, row: sqlite3.Row) -> ChatMessage:
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
            if not isinstance(metadata, dict):
                metadata = {}
        except (TypeError, json.JSONDecodeError):
            metadata = {}
        sender = str(row["sender"])
        return ChatMessage(
            id=int(row["id"]),
            ts=str(row["ts"]),
            epoch=float(row["epoch"]),
            sender=sender,
            recipient=str(row["recipient"]),
            channel=str(row["channel"]),
            msg_type=str(row["msg_type"]),
            content=str(row["content"]),
            parent_id=int(row["parent_id"]) if row["parent_id"] is not None else None,
            metadata=metadata,
            source=str(row["source"]),
            role_color=ROLE_COLORS.get(sender, "#94a3b8"),
            squad_label=get_squad_for_role(sender),
            is_outgoing=sender in OUTGOING_SENDERS,
        )

    def close(self) -> None:
        """Close the underlying SQLite connection safely."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def __enter__(self) -> ChatBus:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def _redact_metadata(obj: Any) -> Any:
    """Recursively redact secrets inside metadata dictionaries/lists."""
    if isinstance(obj, str):
        return redact_secrets(obj)
    if isinstance(obj, dict):
        return {str(k): _redact_metadata(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_redact_metadata(v) for v in obj]
    return obj
