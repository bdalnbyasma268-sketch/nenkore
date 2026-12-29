"""SQLite WAL conversation history, stream-json parser, token & quota tracker."""

from __future__ import annotations

import html
import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import (
    AccountRecord,
    get_squad_for_role,
    redact_secrets,
    strip_effort_suffix,
)

_VALID_MEASUREMENT_KINDS = frozenset({"measured", "estimated", "unavailable"})
_ACTIVE_SUBAGENT_STATUSES = frozenset({"running", "queued", "starting", "in_progress"})
_IGNORED_SCAN_DIRS = frozenset(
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
_WINDOW_SECONDS: dict[str, float | None] = {
    "all_time": None,
    "7d": 7 * 86400.0,
    "24h": 86400.0,
    "5h": 5 * 3600.0,
}
_STALE_REPORT_SECONDS = 600


def normalize_transcript_model(raw_model: str) -> str:
    """Normalize CLI/transcript model IDs (e.g. `gemini-4-hydrogen-xhigh`) to canonical names."""
    clean = strip_effort_suffix(redact_secrets(str(raw_model or "").strip()))
    if not clean:
        return "unknown"
    low = clean.lower()
    if "orchestrator" in low:
        if "carbon" in low:
            return "Orchestrator (Carbon)"
        return "Orchestrator (Neon)"
    if "neon" in low:
        return "Gemini Neon"
    if "carbon" in low:
        return "Gemini Carbon"
    if "hydrogen" in low:
        return "Gemini Hydrogen"
    if "helium" in low:
        return "Gemini Helium"
    if "opus" in low:
        return "Claude Opus 5.5"
    if "sonnet" in low:
        return "Claude Sonnet 5.5"
    if "haiku" in low:
        return "Claude Haiku"
    return clean


def _parse_iso_epoch(raw: Any, fallback: float) -> float:
    """Parse an ISO-8601 timestamp string into epoch seconds."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, str) and raw.strip():
        s = raw.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            pass
    return float(fallback)


class AntigravityTranscriptScanner:
    """Read-only, mtime+size cached scanner for Antigravity `transcript.jsonl` token telemetry.

    Reads real per-step `input_tokens` (uncached), `cache_read_tokens`, and `output_tokens`
    emitted by Antigravity App and `agy` CLI across all configured account profiles.
    Never modifies any profile files and never exposes secrets.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # path_str -> (mtime_ns, size, list_of_step_tuples)
        # step tuple: (ts, model_name, uncached_in, cached, out)
        self._file_cache: dict[str, tuple[int, int, list[tuple[float, str, int, int, int]]]] = {}

    def _parse_transcript_file(self, path: Path) -> list[tuple[float, str, int, int, int]]:
        try:
            st = path.stat()
        except OSError:
            return []
        key = str(path)
        sig_mtime = st.st_mtime_ns
        sig_size = st.st_size
        with self._lock:
            cached = self._file_cache.get(key)
            if cached is not None and cached[0] == sig_mtime and cached[1] == sig_size:
                return cached[2]

        fallback_ts = st.st_mtime
        by_step: dict[Any, tuple[float, str, int, int, int]] = {}
        anon_idx = 0
        try:
            with path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if (
                        '"input_tokens"' not in line
                        and '"output_tokens"' not in line
                        and '"cache_read_tokens"' not in line
                    ):
                        continue
                    try:
                        obj = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(obj, dict):
                        continue
                    it = _to_nonneg_int(obj.get("input_tokens"))
                    ot = _to_nonneg_int(obj.get("output_tokens"))
                    ct = _to_nonneg_int(obj.get("cache_read_tokens"))
                    if it is None and ot is None and ct is None:
                        continue
                    ts = _parse_iso_epoch(obj.get("created_at"), fallback_ts)
                    model = normalize_transcript_model(str(obj.get("model") or ""))
                    step_key = obj.get("step_index")
                    if step_key is None:
                        step_key = f"_anon_{anon_idx}"
                        anon_idx += 1
                    by_step[step_key] = (ts, model, it or 0, ct or 0, ot or 0)
        except OSError:
            return []

        steps = list(by_step.values())
        with self._lock:
            if len(self._file_cache) > 4000:
                self._file_cache.clear()
            self._file_cache[key] = (sig_mtime, sig_size, steps)
        return steps

    def scan(
        self,
        *,
        profiles_dir: Path | None = None,
        host_home: Path | None = None,
        fast_home_base: Path | None = None,
    ) -> tuple[list[tuple[str, str, float, str, int, int, int]], set[str]]:
        """Scan all profile brain logs and return deduplicated step rows & covered conv IDs.

        Each returned row is:
            ``(role, conv_id, ts, model_name, uncached_input, cache_read, output)``
        """
        role_roots: list[tuple[str, Path]] = []
        if host_home is not None and Path(host_home).is_dir():
            role_roots.append(("altoy", Path(host_home)))

        if profiles_dir is not None and Path(profiles_dir).is_dir():
            try:
                entries = sorted(Path(profiles_dir).iterdir(), key=lambda p: p.name)
            except OSError:
                entries = []
            for entry in entries:
                if (
                    not entry.is_dir()
                    or entry.name.startswith(".")
                    or entry.name in _IGNORED_SCAN_DIRS
                ):
                    continue
                role_roots.append((entry.name, entry))

        if fast_home_base is not None and Path(fast_home_base).is_dir():
            try:
                fentries = sorted(Path(fast_home_base).iterdir(), key=lambda p: p.name)
            except OSError:
                fentries = []
            for entry in fentries:
                if entry.is_dir() and not entry.name.startswith("."):
                    role_roots.append((entry.name, entry))

        # Deduplicate by (role, conv_id) — prefer the newest/largest transcript file if duplicated
        best_file: dict[tuple[str, str], tuple[int, Path]] = {}
        for role, root in role_roots:
            for rel in (
                Path(".gemini") / "antigravity" / "brain",
                Path(".gemini") / "antigravity-cli" / "brain",
            ):
                brain = root / rel
                if not brain.is_dir():
                    continue
                try:
                    conv_dirs = list(brain.iterdir())
                except OSError:
                    continue
                for cdir in conv_dirs:
                    if not cdir.is_dir():
                        continue
                    tf = cdir / ".system_generated" / "logs" / "transcript.jsonl"
                    if not tf.is_file():
                        continue
                    try:
                        sz = tf.stat().st_size
                    except OSError:
                        continue
                    key = (role, cdir.name)
                    prev = best_file.get(key)
                    if prev is None or sz > prev[0]:
                        best_file[key] = (sz, tf)

        rows: list[tuple[str, str, float, str, int, int, int]] = []
        covered_conv_ids: set[str] = set()
        for (role, conv_id), (_sz, tf) in best_file.items():
            steps = self._parse_transcript_file(tf)
            if not steps:
                continue
            covered_conv_ids.add(conv_id)
            for ts, model, uncached_in, cached, out in steps:
                rows.append((role, conv_id, ts, model, uncached_in, cached, out))

        return rows, covered_conv_ids


_TRANSCRIPT_SCANNER = AntigravityTranscriptScanner()


def _redact_obj(value: Any) -> Any:
    """Recursively redact secrets inside nested strings, lists, and dicts."""
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        return {str(k): _redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_obj(v) for v in value]
    return value


def _to_nonneg_int(value: Any) -> int | None:
    """Parse a non-negative integer token count, or return None if unavailable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if value.is_integer() and value >= 0:
            return int(value)
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
    return None


def _extract_usage_dict(obj: dict[str, Any]) -> dict[str, int | None] | None:
    """Extract real integer token usage fields from a parsed JSON event, if present."""
    sources: list[dict[str, Any]] = []
    for key in ("usage", "token_usage", "usageMetadata", "usage_metadata"):
        nested = obj.get(key)
        if isinstance(nested, dict):
            sources.append(nested)
    sources.append(obj)

    input_tok: int | None = None
    output_tok: int | None = None
    cached_tok: int | None = None
    total_tok: int | None = None

    for src in sources:
        if input_tok is None:
            for k in ("input_tokens", "prompt_tokens", "promptTokenCount"):
                val = _to_nonneg_int(src.get(k))
                if val is not None:
                    input_tok = val
                    break
        if output_tok is None:
            for k in ("output_tokens", "completion_tokens", "candidatesTokenCount"):
                val = _to_nonneg_int(src.get(k))
                if val is not None:
                    output_tok = val
                    break
        if cached_tok is None:
            for k in (
                "cached_tokens",
                "cache_read_input_tokens",
                "cache_read_tokens",
                "cachedContentTokenCount",
            ):
                val = _to_nonneg_int(src.get(k))
                if val is not None:
                    cached_tok = val
                    break
        if total_tok is None:
            for k in ("total_tokens", "totalTokenCount"):
                val = _to_nonneg_int(src.get(k))
                if val is not None:
                    total_tok = val
                    break

    if all(v is None for v in (input_tok, output_tok, cached_tok, total_tok)):
        return None
    if total_tok is None and (input_tok is not None or output_tok is not None):
        total_tok = (input_tok or 0) + (output_tok or 0)
    return {
        "input_tokens": input_tok,
        "output_tokens": output_tok,
        "cached_tokens": cached_tok,
        "total_tokens": total_tok,
    }


def _extract_content_text(value: Any) -> str:
    """Extract concatenated text from string or Anthropic/Gemini content block lists."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        if isinstance(value.get("content"), (str, list, dict)):
            return _extract_content_text(value["content"])
        return ""
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                item_type = str(item.get("type") or "").lower()
                if item_type in ("", "text", "output_text"):
                    txt = item.get("text")
                    if isinstance(txt, str):
                        parts.append(txt)
        return "".join(parts)
    return ""


def _extract_conversation_id(obj: dict[str, Any]) -> str:
    for key in ("conversation_id", "session_id", "conversationId", "sessionId"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return redact_secrets(val.strip())
    return ""


def _stringify_preview(value: Any, limit: int = 4000) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(_redact_obj(value), ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    text = redact_secrets(text)
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def parse_stream_json_line(line: str) -> dict[str, Any]:
    """Parse one `agy --output-format stream-json` NDJSON line safely with secret redaction.

    Returns a normalized dict with ``kind`` in:
    ``"text" | "tool" | "subagent" | "usage" | "result" | "raw"``.
    """
    raw_line = (line or "").rstrip("\r\n")
    stripped = raw_line.strip()
    if not stripped:
        return {"kind": "raw", "text": ""}

    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError):
        return {"kind": "raw", "text": redact_secrets(raw_line)}

    if not isinstance(parsed, dict):
        return {"kind": "raw", "text": redact_secrets(raw_line)}

    ev_type = str(parsed.get("type") or parsed.get("event") or "").strip().lower()
    usage = _extract_usage_dict(parsed)
    conv_id = _extract_conversation_id(parsed)

    # Init event emitted by `agy --output-format stream-json`
    if ev_type == "init":
        init_obj = parsed.get("init") if isinstance(parsed.get("init"), dict) else {}
        return {
            "kind": "init",
            "conversation_id": conv_id or _extract_conversation_id(init_obj),
            "model": redact_secrets(str(init_obj.get("model") or parsed.get("model") or "")),
            "effort": redact_secrets(str(init_obj.get("effort") or parsed.get("effort") or "")),
        }

    # Step update events emitted by `agy --output-format stream-json`
    if ev_type == "step_update":
        step = parsed.get("step_update") if isinstance(parsed.get("step_update"), dict) else parsed
        step_conv_id = conv_id or _extract_conversation_id(step)
        step_usage = _extract_usage_dict(step) or usage
        step_type = str(step.get("step_type") or "").strip().lower()
        step_state = str(step.get("state") or "").strip().lower()
        step_index = step.get("step_index")

        if step_type in ("user_input", "system", "metadata", "thinking", "thought", "reasoning"):
            if step_usage is not None and any(v for v in step_usage.values() if isinstance(v, int) and v > 0):
                return {"kind": "usage", "usage": step_usage, "conversation_id": step_conv_id}
            return {"kind": "ignore", "conversation_id": step_conv_id}

        if step_type in ("agent_response", "assistant_response", "response", "text"):
            delta = step.get("text_delta")
            if not isinstance(delta, str):
                delta = _extract_content_text(
                    step.get("text") if step.get("text") is not None else step.get("content")
                )
            if delta:
                return {
                    "kind": "text",
                    "text": redact_secrets(delta),
                    "usage": step_usage,
                    "conversation_id": step_conv_id,
                    "model": redact_secrets(str(step.get("model") or "")),
                    "effort": redact_secrets(str(step.get("effort") or "")),
                }
            if step_usage is not None:
                return {"kind": "usage", "usage": step_usage, "conversation_id": step_conv_id}
            return {"kind": "ignore", "conversation_id": step_conv_id}

        # Other step types represent tool/action execution steps
        dur_s = step.get("duration_seconds")
        dur_ms = int(float(dur_s) * 1000) if isinstance(dur_s, (int, float)) and dur_s >= 0 else None
        if step_state in ("done", "completed", "success"):
            norm_state = "done"
        elif step_state in ("error", "failed", "cancelled"):
            norm_state = "error"
        else:
            norm_state = "running"
        step_title = str(step.get("tool_name") or step.get("name") or step_type or "step").strip()
        step_sub = _stringify_preview(
            step.get("subtitle") or step.get("input") or step.get("args") or step.get("command") or "",
            limit=600,
        )
        step_out = _stringify_preview(
            step.get("output") or step.get("result") or step.get("error") or "",
            limit=4000,
        )
        return {
            "kind": "tool",
            "id": redact_secrets(str(step.get("id") or f"step_{step_index}")),
            "event_type": "step_update",
            "title": redact_secrets(step_title),
            "subtitle": step_sub,
            "status": norm_state,
            "output": step_out,
            "duration_ms": dur_ms,
            "conversation_id": step_conv_id,
        }

    # Result / completion event (handles both flat and nested `{"event":"result","result":{...}}`)
    if ev_type == "result":
        res_nested = parsed.get("result") if isinstance(parsed.get("result"), dict) else None
        res_src = res_nested if res_nested is not None else parsed
        res_conv_id = conv_id or _extract_conversation_id(res_src)
        res_usage = _extract_usage_dict(res_src) or usage

        if res_nested is not None:
            raw_res_content = (
                res_nested.get("response")
                if res_nested.get("response") is not None
                else res_nested.get("text")
                if res_nested.get("text") is not None
                else res_nested.get("content")
            )
        else:
            raw_res_content = (
                parsed.get("result")
                if parsed.get("result") is not None
                else parsed.get("text")
                if parsed.get("text") is not None
                else parsed.get("response")
                if parsed.get("response") is not None
                else parsed.get("content")
            )
        res_text = _extract_content_text(raw_res_content)

        err_val = res_src.get("error") if res_src.get("error") else parsed.get("error")
        err_text = _stringify_preview(err_val, limit=2000) if err_val else ""
        raw_status = str(res_src.get("status") or parsed.get("status") or "").strip().lower()
        is_error = bool(
            parsed.get("is_error")
            or res_src.get("is_error")
            or raw_status in ("error", "failed")
            or err_text
        )
        # Do not record synthetic all-zero usage from rejected/failed commands as measured tokens
        if is_error and res_usage is not None:
            if not any(v for v in res_usage.values() if isinstance(v, int) and v > 0):
                res_usage = None

        return {
            "kind": "result",
            "text": redact_secrets(res_text),
            "usage": res_usage,
            "conversation_id": res_conv_id,
            "is_error": is_error,
            "error": err_text,
            "status": redact_secrets(raw_status or ("error" if is_error else "done")),
            "model": redact_secrets(str(res_src.get("model") or parsed.get("model") or "")),
            "effort": redact_secrets(str(res_src.get("effort") or parsed.get("effort") or "")),
        }

    # Tool use / call / result events
    if ev_type in ("tool_use", "tool_call", "tool_result"):
        tool_obj = parsed.get("tool") if isinstance(parsed.get("tool"), dict) else {}
        call_id = str(
            parsed.get("id")
            or parsed.get("tool_call_id")
            or parsed.get("call_id")
            or tool_obj.get("id")
            or ""
        ).strip()
        name = str(
            parsed.get("name")
            or parsed.get("title")
            or parsed.get("tool_name")
            or (parsed.get("tool") if isinstance(parsed.get("tool"), str) else "")
            or tool_obj.get("name")
            or "tool"
        ).strip()
        raw_input = (
            parsed.get("input")
            if parsed.get("input") is not None
            else parsed.get("args")
            if parsed.get("args") is not None
            else parsed.get("arguments")
            if parsed.get("arguments") is not None
            else parsed.get("subtitle")
        )
        raw_output = (
            parsed.get("output")
            if parsed.get("output") is not None
            else parsed.get("result")
            if parsed.get("result") is not None
            else parsed.get("content")
            if ev_type == "tool_result"
            else ""
        )
        status = str(parsed.get("status") or ("done" if ev_type == "tool_result" else "running")).strip().lower()
        duration_ms = _to_nonneg_int(parsed.get("duration_ms"))
        return {
            "kind": "tool",
            "id": redact_secrets(call_id) or f"tool_{uuid.uuid4().hex[:8]}",
            "event_type": ev_type,
            "title": redact_secrets(name),
            "subtitle": _stringify_preview(raw_input, limit=600),
            "status": redact_secrets(status),
            "output": _stringify_preview(raw_output, limit=4000),
            "duration_ms": duration_ms,
        }

    # Subagent / delegated worker events
    if ev_type in ("subagent", "agent"):
        agent_id = str(
            parsed.get("id")
            or parsed.get("agent_id")
            or parsed.get("subagent_id")
            or parsed.get("conversation_id")
            or ""
        ).strip()
        role = str(parsed.get("role") or parsed.get("name") or "subagent").strip()
        squad = str(parsed.get("squad") or get_squad_for_role(role)).strip()
        raw_steps = parsed.get("steps")
        steps: list[Any] = []
        if isinstance(raw_steps, list):
            steps = _redact_obj(raw_steps)
        elif raw_steps:
            steps = [redact_secrets(str(raw_steps))]
        return {
            "kind": "subagent",
            "id": redact_secrets(agent_id) or f"agent_{uuid.uuid4().hex[:8]}",
            "conversation_id": conv_id,
            "role": redact_secrets(role),
            "squad": redact_secrets(squad),
            "email": redact_secrets(str(parsed.get("email") or "")),
            "model": redact_secrets(str(parsed.get("model") or "")),
            "effort": redact_secrets(str(parsed.get("effort") or "")),
            "status": redact_secrets(str(parsed.get("status") or "running").strip().lower()),
            "focus": redact_secrets(str(parsed.get("focus") or parsed.get("task") or "")),
            "steps": steps,
            "output_tail": _stringify_preview(
                parsed.get("output_tail") or parsed.get("output") or parsed.get("message") or "",
                limit=2000,
            ),
        }

    # Streaming text / assistant / content_block_delta events
    if ev_type in ("text", "delta", "assistant", "content_block_delta", "message"):
        text = ""
        if "delta" in parsed:
            text = _extract_content_text(parsed.get("delta"))
        if not text and "text" in parsed:
            text = _extract_content_text(parsed.get("text"))
        if not text and "content" in parsed:
            text = _extract_content_text(parsed.get("content"))
        if not text and isinstance(parsed.get("message"), dict):
            msg = parsed["message"]
            text = _extract_content_text(msg.get("content") or msg.get("text"))
        elif not text and isinstance(parsed.get("message"), str):
            text = parsed["message"]
        return {
            "kind": "text",
            "text": redact_secrets(text),
            "usage": usage,
            "conversation_id": conv_id,
            "model": redact_secrets(str(parsed.get("model") or "")),
            "effort": redact_secrets(str(parsed.get("effort") or "")),
        }

    # Dedicated usage event or JSON dict carrying real token counters
    if ev_type in ("usage", "token_usage") or usage is not None:
        return {
            "kind": "usage",
            "usage": usage
            or {
                "input_tokens": None,
                "output_tokens": None,
                "cached_tokens": None,
                "total_tokens": None,
            },
            "model": redact_secrets(str(parsed.get("model") or "")),
            "effort": redact_secrets(str(parsed.get("effort") or "")),
            "account_role": redact_secrets(str(parsed.get("account_role") or parsed.get("role") or "")),
            "conversation_id": conv_id,
        }

    return {
        "kind": "raw",
        "text": redact_secrets(json.dumps(_redact_obj(parsed), ensure_ascii=False)),
        "raw_type": redact_secrets(ev_type),
        "conversation_id": conv_id,
    }


class TokenTracker:
    """Thread-safe SQLite WAL store for conversations, turns, token usage, quotas, and subagents."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.init_db()

    def init_db(self) -> None:
        """Open SQLite WAL database and create schema + indexes without seeding fake rows."""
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
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    project TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'altoy',
                    model TEXT NOT NULL DEFAULT '',
                    effort TEXT NOT NULL DEFAULT 'High',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    agy_conversation_id TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS turns (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    effort TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'done',
                    parent_id TEXT,
                    tool_events_json TEXT NOT NULL DEFAULT '[]',
                    subagents_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    completed_at REAL
                );

                CREATE TABLE IF NOT EXISTS token_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    turn_id TEXT NOT NULL,
                    account_role TEXT NOT NULL DEFAULT 'altoy',
                    account_email TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    effort TEXT NOT NULL DEFAULT '',
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    cached_tokens INTEGER,
                    total_tokens INTEGER,
                    measurement_kind TEXT NOT NULL DEFAULT 'unavailable',
                    recorded_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quota_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    tier TEXT NOT NULL DEFAULT '',
                    gemini_weekly_pct INTEGER,
                    gemini_weekly_reset TEXT NOT NULL DEFAULT '',
                    gemini_5h_pct INTEGER,
                    gemini_5h_reset TEXT NOT NULL DEFAULT '',
                    claude_weekly_pct INTEGER,
                    claude_weekly_reset TEXT NOT NULL DEFAULT '',
                    recorded_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS subagent_runs (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL,
                    squad TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    effort TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'running',
                    focus TEXT NOT NULL DEFAULT '',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    output_tail TEXT NOT NULL DEFAULT '',
                    started_at REAL NOT NULL,
                    finished_at REAL
                );

                CREATE INDEX IF NOT EXISTS idx_conversations_order
                    ON conversations(archived, pinned DESC, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_turns_conv_created
                    ON turns(conversation_id, created_at ASC);
                CREATE INDEX IF NOT EXISTS idx_token_usage_conv
                    ON token_usage(conversation_id, recorded_at DESC);
                CREATE INDEX IF NOT EXISTS idx_token_usage_turn
                    ON token_usage(turn_id);
                CREATE INDEX IF NOT EXISTS idx_token_usage_account
                    ON token_usage(account_role, recorded_at DESC);
                CREATE INDEX IF NOT EXISTS idx_quota_snapshots_role_ts
                    ON quota_snapshots(role, recorded_at DESC);
                CREATE INDEX IF NOT EXISTS idx_subagent_runs_status_ts
                    ON subagent_runs(status, started_at DESC);
                CREATE INDEX IF NOT EXISTS idx_subagent_runs_conv
                    ON subagent_runs(conversation_id, started_at DESC);
                """
            )
            # Idempotent schema migrations for v2.5 upgrades
            conv_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(conversations)").fetchall()}
            if "working_dir" not in conv_cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN working_dir TEXT NOT NULL DEFAULT ''")
            turn_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(turns)").fetchall()}
            if "attachments_json" not in turn_cols:
                conn.execute("ALTER TABLE turns ADD COLUMN attachments_json TEXT NOT NULL DEFAULT '[]'")
            conn.commit()

    def _conn_req(self) -> sqlite3.Connection:
        if self._conn is None:
            self.init_db()
        assert self._conn is not None
        return self._conn

    # ------------------------------------------------------------------
    # Conversations CRUD
    # ------------------------------------------------------------------

    def create_conversation(
        self,
        title: str = "New Chat",
        project: str = "",
        role: str = "altoy",
        model: str = "",
        effort: str = "High",
        *,
        conv_id: str | None = None,
        pinned: bool = False,
        agy_conversation_id: str = "",
        working_dir: str = "",
    ) -> dict[str, Any]:
        now = time.time()
        cid = (conv_id or "").strip() or f"conv_{uuid.uuid4().hex[:12]}"
        clean_title = redact_secrets((title or "New Chat").strip())[:200] or "New Chat"
        clean_project = redact_secrets((project or "").strip())[:120]
        clean_role = redact_secrets((role or "altoy").strip())[:64] or "altoy"
        clean_model = redact_secrets((model or "").strip())[:120]
        clean_effort = redact_secrets((effort or "High").strip())[:24] or "High"
        clean_agy = redact_secrets((agy_conversation_id or "").strip())[:120]
        clean_wd = redact_secrets((working_dir or "").strip())[:512]

        with self._lock:
            conn = self._conn_req()
            conn.execute(
                """
                INSERT INTO conversations (
                    id, title, project, role, model, effort,
                    pinned, archived, created_at, updated_at, agy_conversation_id, working_dir
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    cid,
                    clean_title,
                    clean_project,
                    clean_role,
                    clean_model,
                    clean_effort,
                    1 if pinned else 0,
                    now,
                    now,
                    clean_agy,
                    clean_wd,
                ),
            )
            conn.commit()
        result = self.get_conversation(cid)
        assert result is not None
        return result

    def list_conversations(
        self,
        q: str = "",
        include_archived: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_archived:
            clauses.append("archived = 0")
        term = (q or "").strip().lower()
        if term:
            escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            clauses.append(
                "(LOWER(title) LIKE ? ESCAPE '\\' "
                "OR LOWER(project) LIKE ? ESCAPE '\\' "
                "OR LOWER(role) LIKE ? ESCAPE '\\' "
                "OR LOWER(model) LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        clamped = max(1, min(int(limit), 1000))
        params.append(clamped)
        sql = (
            f"SELECT c.*, "
            f"(SELECT COUNT(*) FROM turns t WHERE t.conversation_id = c.id) AS message_count "
            f"FROM conversations c {where_sql} "
            f"ORDER BY c.pinned DESC, c.updated_at DESC LIMIT ?"
        )
        with self._lock:
            rows = self._conn_req().execute(sql, params).fetchall()
        return [self._row_to_conversation(row) for row in rows]

    def get_conversation(self, conv_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn_req().execute(
                """
                SELECT c.*,
                (SELECT COUNT(*) FROM turns t WHERE t.conversation_id = c.id) AS message_count
                FROM conversations c WHERE c.id = ?
                """,
                (str(conv_id),),
            ).fetchone()
        return self._row_to_conversation(row) if row is not None else None

    def update_conversation(self, conv_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed_str = {"title", "project", "role", "model", "effort", "agy_conversation_id", "working_dir"}
        allowed_bool = {"pinned", "archived"}
        sets: list[str] = []
        params: list[Any] = []

        for key, val in fields.items():
            if key in allowed_str and val is not None:
                sets.append(f"{key} = ?")
                params.append(redact_secrets(str(val).strip()))
            elif key in allowed_bool and val is not None:
                sets.append(f"{key} = ?")
                params.append(1 if bool(val) else 0)
            elif key == "updated_at" and isinstance(val, (int, float)):
                sets.append("updated_at = ?")
                params.append(float(val))

        if not sets:
            return self.get_conversation(conv_id)
        if "updated_at" not in fields:
            sets.append("updated_at = ?")
            params.append(time.time())
        params.append(str(conv_id))

        with self._lock:
            conn = self._conn_req()
            cur = conn.execute(
                f"UPDATE conversations SET {', '.join(sets)} WHERE id = ?",
                params,
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_conversation(conv_id)

    def delete_conversation(self, conv_id: str) -> bool:
        cid = str(conv_id)
        with self._lock:
            conn = self._conn_req()
            conn.execute("DELETE FROM turns WHERE conversation_id = ?", (cid,))
            conn.execute("DELETE FROM token_usage WHERE conversation_id = ?", (cid,))
            conn.execute("DELETE FROM subagent_runs WHERE conversation_id = ?", (cid,))
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (cid,))
            conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Turns / Messages
    # ------------------------------------------------------------------

    def add_turn(
        self,
        conversation_id: str,
        role: str,
        content: str = "",
        model: str = "",
        effort: str = "",
        status: str = "done",
        parent_id: str | None = None,
        tool_events: list[dict[str, Any]] | None = None,
        subagents: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        *,
        turn_id: str | None = None,
        completed_at: float | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        tid = (turn_id or "").strip() or f"turn_{uuid.uuid4().hex[:12]}"
        clean_content = redact_secrets(str(content or ""))
        clean_tools = _redact_obj(tool_events or [])
        clean_agents = _redact_obj(subagents or [])
        clean_meta = _redact_obj(metadata or {})
        clean_att = _redact_obj(attachments or [])
        done_ts = completed_at if completed_at is not None else (now if status != "streaming" else None)

        with self._lock:
            conn = self._conn_req()
            conn.execute(
                """
                INSERT INTO turns (
                    id, conversation_id, role, content, model, effort, status,
                    parent_id, tool_events_json, subagents_json, metadata_json,
                    attachments_json, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    str(conversation_id),
                    redact_secrets(str(role or "user")),
                    clean_content,
                    redact_secrets(str(model or "")),
                    redact_secrets(str(effort or "")),
                    redact_secrets(str(status or "done")),
                    parent_id,
                    json.dumps(clean_tools, ensure_ascii=False),
                    json.dumps(clean_agents, ensure_ascii=False),
                    json.dumps(clean_meta, ensure_ascii=False),
                    json.dumps(clean_att, ensure_ascii=False),
                    now,
                    done_ts,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, str(conversation_id)),
            )
            conn.commit()
        msg = self.get_turn(tid)
        assert msg is not None
        return msg

    def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        return self.add_turn(conversation_id, role, content, **kwargs)

    def get_message(self, conv_id: str, message_id: str) -> dict[str, Any] | None:
        turn = self.get_turn(message_id)
        if turn is None or turn["conversation_id"] != str(conv_id):
            return None
        return turn

    def delete_messages_from(self, conv_id: str, message_id: str) -> int:
        """Delete `message_id` and all subsequent turns in `conv_id` (for Edit & Regenerate)."""
        cid = str(conv_id)
        mid = str(message_id)
        with self._lock:
            conn = self._conn_req()
            rows = conn.execute(
                "SELECT id FROM turns WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
                (cid,),
            ).fetchall()
            ids = [str(r["id"]) for r in rows]
            if mid not in ids:
                return 0
            to_delete = ids[ids.index(mid) :]
            placeholders = ", ".join("?" for _ in to_delete)
            conn.execute(f"DELETE FROM token_usage WHERE turn_id IN ({placeholders})", to_delete)
            cur = conn.execute(f"DELETE FROM turns WHERE id IN ({placeholders})", to_delete)
            conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), cid))
            conn.commit()
            return int(cur.rowcount or 0)

    def branch_conversation(
        self,
        conv_id: str,
        up_to_message_id: str = "",
        *,
        title: str = "",
    ) -> dict[str, Any] | None:
        """Clone conversation + messages up to `up_to_message_id` into a new branched conversation."""
        src = self.get_conversation(conv_id)
        if src is None:
            return None
        msgs = self.get_messages(conv_id)
        if up_to_message_id:
            cut: list[dict[str, Any]] = []
            for m in msgs:
                cut.append(m)
                if m["id"] == up_to_message_id:
                    break
            msgs = cut

        branch_title = (title or "").strip() or f"{src['title']} (Branch)"
        created = self.create_conversation(
            title=branch_title,
            project=src.get("project", ""),
            role=src.get("role", "altoy"),
            model=src.get("model", ""),
            effort=src.get("effort", "High"),
            working_dir=src.get("working_dir", ""),
        )
        new_id = created["id"]
        for m in msgs:
            self.add_turn(
                new_id,
                m["role"],
                m["content"],
                model=m.get("model", ""),
                effort=m.get("effort", ""),
                status=m.get("status", "done"),
                tool_events=m.get("tool_events") or [],
                subagents=m.get("subagents") or [],
                metadata=m.get("metadata") or {},
                attachments=m.get("attachments") or [],
                completed_at=m.get("completed_at"),
            )
        return self.get_conversation(new_id)

    def export_conversation(self, conv_id: str, fmt: str = "md") -> tuple[str, str, str] | None:
        """Export a conversation as clean Markdown or HTML-escaped standalone HTML."""
        conv = self.get_conversation(conv_id)
        if conv is None:
            return None
        msgs = self.get_messages(conv_id)
        slug = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in conv["title"]).strip("_")[:48] or conv_id
        clean_fmt = (fmt or "md").strip().lower()

        if clean_fmt == "html":
            parts = [
                "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
                f"<title>{html.escape(conv['title'])}</title>",
                "<style>body{font-family:system-ui,sans-serif;max-width:860px;margin:28px auto;padding:0 18px;"
                "background:#0f1116;color:#e5e7eb;line-height:1.6}h1{font-size:20px;margin-bottom:4px}"
                ".meta{color:#9ca3af;font-size:12px;margin-bottom:20px}.msg{padding:14px 16px;border-radius:10px;"
                "margin:12px 0;border:1px solid #262b36;background:#161a23}.msg-user{background:#1b2230}"
                ".role{font-size:12px;font-weight:700;color:#60a5fa;margin-bottom:6px;text-transform:uppercase}"
                "pre{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:13px;margin:0}</style></head><body>",
                f"<h1>{html.escape(conv['title'])}</h1>",
                f"<div class='meta'>Model: {html.escape(conv.get('model') or 'auto')} · "
                f"Role: {html.escape(conv.get('role') or 'altoy')}</div>",
            ]
            for m in msgs:
                cls = "msg msg-user" if m["role"] == "user" else "msg"
                hdr = f"{m['role']}" + (f" · {m['model']}" if m.get("model") else "")
                parts.append(
                    f"<div class='{cls}' dir='auto'><div class='role'>{html.escape(hdr)}</div>"
                    f"<pre>{html.escape(m.get('content') or '')}</pre></div>"
                )
            parts.append("</body></html>")
            return f"{slug}.html", "text/html; charset=utf-8", "\n".join(parts)

        lines = [
            f"# {conv['title']}",
            "",
            f"- **Role:** `{conv.get('role') or 'altoy'}`",
            f"- **Model:** `{conv.get('model') or 'auto'}` ({conv.get('effort') or 'High'})",
        ]
        if conv.get("working_dir"):
            lines.append(f"- **Workspace:** `{conv['working_dir']}`")
        lines.append("")
        for m in msgs:
            who = "You" if m["role"] == "user" else f"Assistant ({m.get('model') or conv.get('model') or 'AI'})"
            lines.append(f"## {who}")
            lines.append("")
            lines.append(str(m.get("content") or ""))
            if m.get("attachments"):
                att_names = ", ".join(str(a.get("filename") or "file") for a in m["attachments"])
                lines.append(f"\n_Attachments: {att_names}_")
            lines.append("")
        return f"{slug}.md", "text/markdown; charset=utf-8", "\n".join(lines)

    def global_search(self, query: str, *, limit: int = 30) -> dict[str, Any]:
        """Search conversation titles AND full message contents using parameterized LIKE."""
        term = (query or "").strip().lower()
        if not term:
            return {"conversations": [], "messages": []}
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        clamped = max(1, min(int(limit), 100))
        convs = self.list_conversations(q=term, include_archived=False, limit=clamped)
        with self._lock:
            rows = self._conn_req().execute(
                """
                SELECT t.id, t.conversation_id, t.role, t.content, t.model, t.created_at, c.title AS conv_title
                FROM turns t
                JOIN conversations c ON c.id = t.conversation_id
                WHERE c.archived = 0 AND LOWER(t.content) LIKE ? ESCAPE '\\'
                ORDER BY t.created_at DESC
                LIMIT ?
                """,
                (like, clamped),
            ).fetchall()
        messages = []
        for r in rows:
            txt = str(r["content"] or "")
            idx = txt.lower().find(term)
            start = max(0, idx - 60) if idx >= 0 else 0
            snippet = txt[start : start + 220].replace("\n", " ")
            messages.append(
                {
                    "id": str(r["id"]),
                    "conversation_id": str(r["conversation_id"]),
                    "conversation_title": str(r["conv_title"] or "Conversation"),
                    "role": str(r["role"]),
                    "model": str(r["model"] or ""),
                    "snippet": snippet,
                    "created_at": float(r["created_at"]),
                }
            )
        return {"conversations": convs, "messages": messages}

    def compute_daily_analytics(
        self,
        records: list[AccountRecord],
        *,
        days: int = 14,
        profiles_dir: Path | None = None,
        host_home: Path | None = None,
        fast_home_base: Path | None = None,
    ) -> dict[str, Any]:
        """Compute daily bucketed real token usage across all accounts and local sessions."""
        num_days = max(1, min(int(days or 14), 90))
        today = datetime.now(timezone.utc).date()
        day_keys = [(today - timedelta(days=offset)).isoformat() for offset in range(num_days - 1, -1, -1)]
        day_buckets: dict[str, dict[str, Any]] = {
            dk: {
                "date": dk,
                "total_tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_tokens": 0,
                "non_cached_tokens": 0,
                "turns": 0,
            }
            for dk in day_keys
        }
        model_totals: dict[str, int] = {}
        acc_totals: dict[str, int] = {}
        earliest_day = today - timedelta(days=num_days - 1)
        earliest_ts = datetime.combine(earliest_day, datetime.min.time(), tzinfo=timezone.utc).timestamp()

        transcript_rows, covered_convs = _TRANSCRIPT_SCANNER.scan(
            profiles_dir=profiles_dir,
            host_home=host_home,
            fast_home_base=fast_home_base,
        )
        for role, _cid, ts, model_name, uncached_in, cached, out in transcript_rows:
            if ts < earliest_ts:
                continue
            dk = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            b = day_buckets.get(dk)
            if b is None:
                continue
            tot = uncached_in + cached + out
            b["input_tokens"] += uncached_in + cached
            b["output_tokens"] += out
            b["cached_tokens"] += cached
            b["non_cached_tokens"] += uncached_in + out
            b["total_tokens"] += tot
            b["turns"] += 1
            model_totals[model_name] = model_totals.get(model_name, 0) + tot
            acc_totals[role] = acc_totals.get(role, 0) + tot

        with self._lock:
            urows = self._conn_req().execute(
                """
                SELECT u.*, c.agy_conversation_id
                FROM token_usage u
                LEFT JOIN conversations c ON c.id = u.conversation_id
                WHERE u.measurement_kind = 'measured' AND u.recorded_at >= ?
                """,
                (earliest_ts,),
            ).fetchall()
        for r in urows:
            agy_cid = str(r["agy_conversation_id"] or "")
            if agy_cid and agy_cid in covered_convs:
                continue
            dk = datetime.fromtimestamp(float(r["recorded_at"]), tz=timezone.utc).date().isoformat()
            b = day_buckets.get(dk)
            if b is None:
                continue
            in_t = int(r["input_tokens"] or 0)
            out_t = int(r["output_tokens"] or 0)
            c_t = int(r["cached_tokens"] or 0)
            tot = int(r["total_tokens"] or (in_t + out_t))
            b["input_tokens"] += in_t
            b["output_tokens"] += out_t
            b["cached_tokens"] += c_t
            b["non_cached_tokens"] += max(0, in_t - c_t) + out_t
            b["total_tokens"] += tot
            b["turns"] += 1
            m_name = normalize_transcript_model(str(r["model"] or "unknown"))
            role = str(r["account_role"] or "altoy")
            model_totals[m_name] = model_totals.get(m_name, 0) + tot
            acc_totals[role] = acc_totals.get(role, 0) + tot

        day_list = [day_buckets[dk] for dk in day_keys]
        top_models = [
            {"model": m, "total_tokens": t}
            for m, t in sorted(model_totals.items(), key=lambda kv: kv[1], reverse=True)[:8]
        ]
        top_accounts = [
            {"role": r, "total_tokens": t}
            for r, t in sorted(acc_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]
        ]
        _ = records
        return {
            "days": day_list,
            "window_days": num_days,
            "top_models": top_models,
            "top_accounts": top_accounts,
            "total_window_tokens": sum(d["total_tokens"] for d in day_list),
        }

    def get_turn(self, turn_id: str) -> dict[str, Any] | None:
        with self._lock:
            conn = self._conn_req()
            row = conn.execute("SELECT * FROM turns WHERE id = ?", (str(turn_id),)).fetchone()
            if row is None:
                return None
            usage_row = conn.execute(
                "SELECT * FROM token_usage WHERE turn_id = ? ORDER BY id DESC LIMIT 1",
                (str(turn_id),),
            ).fetchone()
        return self._row_to_turn(row, usage_row)

    def update_turn(
        self,
        turn_id: str,
        *,
        content: str | None = None,
        status: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        tool_events: list[dict[str, Any]] | None = None,
        subagents: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        completed_at: float | None = None,
    ) -> dict[str, Any] | None:
        sets: list[str] = []
        params: list[Any] = []
        if content is not None:
            sets.append("content = ?")
            params.append(redact_secrets(str(content)))
        if status is not None:
            sets.append("status = ?")
            params.append(redact_secrets(str(status)))
        if model is not None:
            sets.append("model = ?")
            params.append(redact_secrets(str(model)))
        if effort is not None:
            sets.append("effort = ?")
            params.append(redact_secrets(str(effort)))
        if tool_events is not None:
            sets.append("tool_events_json = ?")
            params.append(json.dumps(_redact_obj(tool_events), ensure_ascii=False))
        if subagents is not None:
            sets.append("subagents_json = ?")
            params.append(json.dumps(_redact_obj(subagents), ensure_ascii=False))
        if metadata is not None:
            sets.append("metadata_json = ?")
            params.append(json.dumps(_redact_obj(metadata), ensure_ascii=False))
        if completed_at is not None:
            sets.append("completed_at = ?")
            params.append(float(completed_at))

        if not sets:
            return self.get_turn(turn_id)

        params.append(str(turn_id))
        with self._lock:
            conn = self._conn_req()
            cur = conn.execute(f"UPDATE turns SET {', '.join(sets)} WHERE id = ?", params)
            if cur.rowcount == 0:
                conn.commit()
                return None
            row = conn.execute(
                "SELECT conversation_id FROM turns WHERE id = ?",
                (str(turn_id),),
            ).fetchone()
            if row is not None:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (time.time(), str(row["conversation_id"])),
                )
            conn.commit()
        return self.get_turn(turn_id)

    def get_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        cid = str(conversation_id)
        with self._lock:
            conn = self._conn_req()
            rows = conn.execute(
                "SELECT * FROM turns WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
                (cid,),
            ).fetchall()
            usage_rows = conn.execute(
                """
                SELECT * FROM token_usage
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (cid,),
            ).fetchall()
        usage_by_turn: dict[str, sqlite3.Row] = {}
        for urow in usage_rows:
            usage_by_turn[str(urow["turn_id"])] = urow
        return [self._row_to_turn(row, usage_by_turn.get(str(row["id"]))) for row in rows]

    # ------------------------------------------------------------------
    # Token usage & quota snapshots (honest measurement only!)
    # ------------------------------------------------------------------

    def record_token_usage(
        self,
        conversation_id: str,
        turn_id: str,
        account_role: str = "altoy",
        account_email: str = "",
        model: str = "",
        effort: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cached_tokens: int | None = None,
        total_tokens: int | None = None,
        *,
        measurement_kind: str | None = None,
    ) -> dict[str, Any]:
        """Record token usage honestly: stores 'measured' only when at least one real int exists."""
        in_tok = _to_nonneg_int(input_tokens)
        out_tok = _to_nonneg_int(output_tokens)
        cache_tok = _to_nonneg_int(cached_tokens)
        tot_tok = _to_nonneg_int(total_tokens)

        has_real = any(v is not None for v in (in_tok, out_tok, cache_tok, tot_tok))
        if has_real:
            if tot_tok is None and (in_tok is not None or out_tok is not None):
                tot_tok = (in_tok or 0) + (out_tok or 0)
            kind = measurement_kind if measurement_kind in _VALID_MEASUREMENT_KINDS else "measured"
            if kind == "unavailable":
                kind = "measured"
        else:
            in_tok = None
            out_tok = None
            cache_tok = None
            tot_tok = None
            kind = "unavailable"

        now = time.time()
        clean_role = redact_secrets(str(account_role or "altoy"))
        clean_email = redact_secrets(str(account_email or ""))
        clean_model = redact_secrets(str(model or ""))
        clean_effort = redact_secrets(str(effort or ""))

        with self._lock:
            conn = self._conn_req()
            cur = conn.execute(
                """
                INSERT INTO token_usage (
                    conversation_id, turn_id, account_role, account_email,
                    model, effort, input_tokens, output_tokens, cached_tokens,
                    total_tokens, measurement_kind, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(conversation_id),
                    str(turn_id),
                    clean_role,
                    clean_email,
                    clean_model,
                    clean_effort,
                    in_tok,
                    out_tok,
                    cache_tok,
                    tot_tok,
                    kind,
                    now,
                ),
            )
            row_id = int(cur.lastrowid or 0)
            conn.commit()

        return {
            "id": row_id,
            "conversation_id": str(conversation_id),
            "turn_id": str(turn_id),
            "account_role": clean_role,
            "account_email": clean_email,
            "model": clean_model,
            "effort": clean_effort,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cached_tokens": cache_tok,
            "total_tokens": tot_tok,
            "measurement_kind": kind,
            "recorded_at": now,
        }

    def record_quota_snapshot(self, records: list[AccountRecord]) -> int:
        """Record a snapshot of real official account quota slots."""
        if not records:
            return 0
        now = time.time()
        rows: list[tuple[Any, ...]] = []
        for rec in records:
            if rec.placeholder and not rec.gemini_weekly.available and not rec.gemini_5h.available:
                continue
            rows.append(
                (
                    redact_secrets(rec.role),
                    redact_secrets(rec.email),
                    redact_secrets(rec.tier),
                    rec.gemini_weekly.percent if rec.gemini_weekly.available else None,
                    redact_secrets(rec.gemini_weekly.reset),
                    rec.gemini_5h.percent if rec.gemini_5h.available else None,
                    redact_secrets(rec.gemini_5h.reset),
                    rec.claude_weekly.percent if rec.claude_weekly.available else None,
                    redact_secrets(rec.claude_weekly.reset),
                    now,
                )
            )
        if not rows:
            return 0
        with self._lock:
            conn = self._conn_req()
            conn.executemany(
                """
                INSERT INTO quota_snapshots (
                    role, email, tier,
                    gemini_weekly_pct, gemini_weekly_reset,
                    gemini_5h_pct, gemini_5h_reset,
                    claude_weekly_pct, claude_weekly_reset,
                    recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    # ------------------------------------------------------------------
    # Subagent runs
    # ------------------------------------------------------------------

    def upsert_subagent_run(
        self,
        run_id: str,
        *,
        conversation_id: str = "",
        role: str = "subagent",
        squad: str = "",
        email: str = "",
        model: str = "",
        effort: str = "",
        status: str = "running",
        focus: str = "",
        steps: list[Any] | None = None,
        output_tail: str = "",
        started_at: float | None = None,
        finished_at: float | None = None,
    ) -> dict[str, Any]:
        rid = redact_secrets(str(run_id).strip()) or f"agent_{uuid.uuid4().hex[:8]}"
        now = time.time()
        clean_role = redact_secrets(str(role or "subagent"))
        clean_squad = redact_secrets(str(squad or get_squad_for_role(clean_role)))
        clean_status = redact_secrets(str(status or "running").strip().lower())
        clean_steps = _redact_obj(steps if steps is not None else [])
        clean_tail = redact_secrets(str(output_tail or ""))[-4000:]

        with self._lock:
            conn = self._conn_req()
            existing = conn.execute("SELECT * FROM subagent_runs WHERE id = ?", (rid,)).fetchone()
            if existing is None:
                start_ts = float(started_at) if started_at is not None else now
                end_ts = finished_at if finished_at is not None else (
                    now if clean_status not in _ACTIVE_SUBAGENT_STATUSES else None
                )
                conn.execute(
                    """
                    INSERT INTO subagent_runs (
                        id, conversation_id, role, squad, email, model, effort,
                        status, focus, steps_json, output_tail, started_at, finished_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rid,
                        redact_secrets(str(conversation_id or "")),
                        clean_role,
                        clean_squad,
                        redact_secrets(str(email or "")),
                        redact_secrets(str(model or "")),
                        redact_secrets(str(effort or "")),
                        clean_status,
                        redact_secrets(str(focus or "")),
                        json.dumps(clean_steps, ensure_ascii=False),
                        clean_tail,
                        start_ts,
                        end_ts,
                    ),
                )
            else:
                merged_conv = (
                    redact_secrets(str(conversation_id))
                    if conversation_id
                    else str(existing["conversation_id"])
                )
                merged_email = redact_secrets(str(email)) if email else str(existing["email"])
                merged_model = redact_secrets(str(model)) if model else str(existing["model"])
                merged_effort = redact_secrets(str(effort)) if effort else str(existing["effort"])
                merged_focus = redact_secrets(str(focus)) if focus else str(existing["focus"])
                merged_steps = (
                    json.dumps(clean_steps, ensure_ascii=False)
                    if steps is not None
                    else str(existing["steps_json"])
                )
                merged_tail = clean_tail if output_tail else str(existing["output_tail"])
                end_ts = finished_at
                if end_ts is None and clean_status not in _ACTIVE_SUBAGENT_STATUSES:
                    end_ts = existing["finished_at"] if existing["finished_at"] is not None else now
                conn.execute(
                    """
                    UPDATE subagent_runs SET
                        conversation_id = ?, role = ?, squad = ?, email = ?,
                        model = ?, effort = ?, status = ?, focus = ?,
                        steps_json = ?, output_tail = ?, finished_at = ?
                    WHERE id = ?
                    """,
                    (
                        merged_conv,
                        clean_role,
                        clean_squad,
                        merged_email,
                        merged_model,
                        merged_effort,
                        clean_status,
                        merged_focus,
                        merged_steps,
                        merged_tail,
                        end_ts,
                        rid,
                    ),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM subagent_runs WHERE id = ?", (rid,)).fetchone()
        assert row is not None
        return self._row_to_subagent(row)

    def list_subagent_runs(self, active_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 500))
        with self._lock:
            conn = self._conn_req()
            if active_only:
                placeholders = ",".join("?" for _ in _ACTIVE_SUBAGENT_STATUSES)
                rows = conn.execute(
                    f"SELECT * FROM subagent_runs WHERE status IN ({placeholders}) "
                    "ORDER BY started_at DESC LIMIT ?",
                    (*sorted(_ACTIVE_SUBAGENT_STATUSES), clamped),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM subagent_runs ORDER BY started_at DESC LIMIT ?",
                    (clamped,),
                ).fetchall()
        return [self._row_to_subagent(row) for row in rows]

    # ------------------------------------------------------------------
    # Token & Quota Aggregation
    # ------------------------------------------------------------------

    def compute_token_summary(
        self,
        accounts: list[AccountRecord] | None = None,
        *,
        profiles_dir: Path | None = None,
        host_home: Path | None = None,
        fast_home_base: Path | None = None,
        report_updated_at: int | None = None,
        report_updated_at_iso: str = "",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Compute honest multi-account token totals + official quota summary.

        When `profiles_dir`, `host_home`, or `fast_home_base` is provided, also
        reads Antigravity's real per-account `transcript.jsonl` logs (read-only,
        mtime-cached) and deduplicates against `studio_history.db` so every account's
        real consumption is reflected without double-counting or fabrication.
        """
        now = float(now_ts) if now_ts is not None else time.time()
        account_list = list(accounts or [])
        email_by_role: dict[str, str] = {rec.role: rec.email for rec in account_list if rec.role}

        with self._lock:
            conn = self._conn_req()
            raw_usage_rows = conn.execute(
                """
                SELECT
                    u.id,
                    u.conversation_id,
                    u.turn_id,
                    u.account_role,
                    u.account_email,
                    u.model,
                    u.effort,
                    u.input_tokens,
                    u.output_tokens,
                    u.cached_tokens,
                    u.total_tokens,
                    u.measurement_kind,
                    u.recorded_at,
                    COALESCE(c.agy_conversation_id, '') AS agy_conversation_id
                FROM token_usage u
                LEFT JOIN conversations c ON c.id = u.conversation_id
                ORDER BY u.id ASC
                """
            ).fetchall()

            by_conv_rows = conn.execute(
                """
                SELECT
                    u.conversation_id,
                    COALESCE(c.title, u.conversation_id) AS title,
                    COALESCE(NULLIF(c.model, ''), MAX(u.model), '') AS model,
                    COALESCE(SUM(u.input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(u.output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(u.cached_tokens), 0) AS cached_tokens,
                    COALESCE(SUM(u.total_tokens), 0) AS total_tokens,
                    SUM(CASE WHEN u.measurement_kind = 'measured' THEN 1 ELSE 0 END) AS measured_turns,
                    SUM(CASE WHEN u.measurement_kind = 'estimated' THEN 1 ELSE 0 END) AS estimated_turns,
                    SUM(CASE WHEN u.measurement_kind = 'unavailable' THEN 1 ELSE 0 END) AS unavailable_turns
                FROM token_usage u
                LEFT JOIN conversations c ON c.id = u.conversation_id
                GROUP BY u.conversation_id
                ORDER BY total_tokens DESC, MAX(u.recorded_at) DESC
                LIMIT 50
                """
            ).fetchall()

            snap_rows = conn.execute(
                """
                SELECT * FROM quota_snapshots
                ORDER BY recorded_at DESC, id DESC
                LIMIT 100
                """
            ).fetchall()

            usage_hist_rows = conn.execute(
                """
                SELECT * FROM token_usage
                ORDER BY recorded_at DESC, id DESC
                LIMIT 50
                """
            ).fetchall()

        scan_enabled = any(p is not None for p in (profiles_dir, host_home, fast_home_base))
        transcript_rows: list[tuple[str, str, float, str, int, int, int]] = []
        covered_agy_convs: set[str] = set()
        if scan_enabled:
            transcript_rows, covered_agy_convs = _TRANSCRIPT_SCANNER.scan(
                profiles_dir=profiles_dir,
                host_home=host_home,
                fast_home_base=fast_home_base,
            )

        # Unified event records:
        # (source, role, email, conv_key, ts, model, input_total, uncached_in, cached, output, total, kind)
        events: list[tuple[str, str, str, str, float, str, int, int, int, int, int, str]] = []

        for role, conv_id, ts, model_name, uncached_in, cache_read, out_tok in transcript_rows:
            prompt_total = uncached_in + cache_read
            total_tok = prompt_total + out_tok
            events.append(
                (
                    "transcript",
                    role,
                    email_by_role.get(role, ""),
                    f"{role}:{conv_id}",
                    ts,
                    model_name,
                    prompt_total,
                    uncached_in,
                    cache_read,
                    out_tok,
                    total_tok,
                    "measured",
                )
            )

        for row in raw_usage_rows:
            agy_cid = str(row["agy_conversation_id"] or "").strip()
            if scan_enabled and agy_cid and agy_cid in covered_agy_convs:
                # Already counted accurately step-by-step from Antigravity transcript.jsonl
                continue
            role = str(row["account_role"] or "altoy")
            email = str(row["account_email"] or email_by_role.get(role, ""))
            conv_key = f"studio:{row['conversation_id']}"
            ts = float(row["recorded_at"] or 0.0)
            model_raw = str(row["model"] or "").strip()
            model_name = normalize_transcript_model(model_raw) if model_raw else "unknown"
            kind = str(row["measurement_kind"] or "unavailable")
            raw_in = int(row["input_tokens"] or 0)
            raw_out = int(row["output_tokens"] or 0)
            raw_cache = int(row["cached_tokens"] or 0)
            raw_tot = int(row["total_tokens"] or 0)
            if kind == "measured":
                if raw_tot == 0 and (raw_in or raw_out):
                    raw_tot = raw_in + raw_out
                uncached_in = max(0, raw_in - raw_cache) if raw_in >= raw_cache else raw_in
                prompt_total = raw_in if raw_in >= raw_cache else (raw_in + raw_cache)
                total_tok = raw_tot if raw_tot >= (raw_in + raw_out) else (prompt_total + raw_out)
            else:
                prompt_total = 0
                uncached_in = 0
                raw_cache = 0
                raw_out = 0
                total_tok = 0
            events.append(
                (
                    "studio",
                    role,
                    email,
                    conv_key,
                    ts,
                    model_name,
                    prompt_total,
                    uncached_in,
                    raw_cache,
                    raw_out,
                    total_tok,
                    kind,
                )
            )

        def _aggregate_window(cutoff_ts: float | None) -> dict[str, Any]:
            gt_in = gt_uncached = gt_out = gt_cache = gt_total = 0
            gt_meas = gt_est = gt_unavail = 0
            gt_t_turns = gt_s_turns = 0
            gt_convs: set[str] = set()

            acc_map: dict[str, dict[str, Any]] = {}
            acc_convs: dict[str, set[str]] = {}
            mod_map: dict[str, dict[str, Any]] = {}

            for (
                source,
                role,
                email,
                conv_key,
                ts,
                model_name,
                prompt_total,
                uncached_in,
                cached_tok,
                out_tok,
                total_tok,
                kind,
            ) in events:
                if cutoff_ts is not None and ts < cutoff_ts:
                    continue

                if role not in acc_map:
                    acc_map[role] = {
                        "account_role": role,
                        "account_email": email or email_by_role.get(role, ""),
                        "input_tokens": 0,
                        "uncached_input_tokens": 0,
                        "output_tokens": 0,
                        "cached_tokens": 0,
                        "non_cached_tokens": 0,
                        "total_tokens": 0,
                        "measured_turns": 0,
                        "estimated_turns": 0,
                        "unavailable_turns": 0,
                        "conversations_count": 0,
                    }
                    acc_convs[role] = set()
                elif email and not acc_map[role]["account_email"]:
                    acc_map[role]["account_email"] = email

                if model_name not in mod_map:
                    mod_map[model_name] = {
                        "model": model_name,
                        "input_tokens": 0,
                        "uncached_input_tokens": 0,
                        "output_tokens": 0,
                        "cached_tokens": 0,
                        "non_cached_tokens": 0,
                        "total_tokens": 0,
                        "measured_turns": 0,
                        "estimated_turns": 0,
                        "unavailable_turns": 0,
                    }

                a_ent = acc_map[role]
                m_ent = mod_map[model_name]

                if kind == "measured":
                    non_cached = uncached_in + out_tok
                    gt_in += prompt_total
                    gt_uncached += uncached_in
                    gt_out += out_tok
                    gt_cache += cached_tok
                    gt_total += total_tok
                    gt_meas += 1
                    if source == "transcript":
                        gt_t_turns += 1
                    else:
                        gt_s_turns += 1
                    gt_convs.add(conv_key)
                    acc_convs[role].add(conv_key)

                    a_ent["input_tokens"] += prompt_total
                    a_ent["uncached_input_tokens"] += uncached_in
                    a_ent["output_tokens"] += out_tok
                    a_ent["cached_tokens"] += cached_tok
                    a_ent["non_cached_tokens"] += non_cached
                    a_ent["total_tokens"] += total_tok
                    a_ent["measured_turns"] += 1

                    m_ent["input_tokens"] += prompt_total
                    m_ent["uncached_input_tokens"] += uncached_in
                    m_ent["output_tokens"] += out_tok
                    m_ent["cached_tokens"] += cached_tok
                    m_ent["non_cached_tokens"] += non_cached
                    m_ent["total_tokens"] += total_tok
                    m_ent["measured_turns"] += 1
                elif kind == "estimated":
                    gt_est += 1
                    a_ent["estimated_turns"] += 1
                    m_ent["estimated_turns"] += 1
                else:
                    gt_unavail += 1
                    a_ent["unavailable_turns"] += 1
                    m_ent["unavailable_turns"] += 1

            def _ent_kind(ent: dict[str, Any]) -> str:
                if ent["measured_turns"] > 0:
                    return "measured"
                if ent["estimated_turns"] > 0:
                    return "estimated"
                return "unavailable"

            for r_key, ent in acc_map.items():
                ent["conversations_count"] = len(acc_convs[r_key])
                ent["measurement_kind"] = _ent_kind(ent)
            for ent in mod_map.values():
                ent["measurement_kind"] = _ent_kind(ent)

            by_account_list = sorted(
                acc_map.values(),
                key=lambda x: (-int(x["total_tokens"]), str(x["account_role"])),
            )
            by_model_list = sorted(
                mod_map.values(),
                key=lambda x: (-int(x["total_tokens"]), str(x["model"])),
            )

            if gt_t_turns > 0 and gt_s_turns > 0:
                source_label = "All Accounts + CLI"
            elif gt_t_turns > 0:
                source_label = "All Accounts (Logs)"
            elif gt_s_turns > 0:
                source_label = "Local CLI"
            else:
                source_label = "Unavailable"

            gt_dict = {
                "input_tokens": gt_in,
                "uncached_input_tokens": gt_uncached,
                "output_tokens": gt_out,
                "cached_tokens": gt_cache,
                "non_cached_tokens": gt_uncached + gt_out,
                "total_tokens": gt_total,
                "measured_turns": gt_meas,
                "estimated_turns": gt_est,
                "unavailable_turns": gt_unavail,
                "conversations_count": len(gt_convs),
                "transcript_turns": gt_t_turns,
                "studio_turns": gt_s_turns,
                "measurement_kind": "measured" if gt_meas > 0 else "unavailable",
                "source_label": source_label,
            }
            return {
                "grand_total": gt_dict,
                "by_account": by_account_list,
                "by_model": by_model_list,
            }

        windows: dict[str, dict[str, Any]] = {}
        for win_key, span_s in _WINDOW_SECONDS.items():
            cutoff = (now - span_s) if span_s is not None else None
            windows[win_key] = _aggregate_window(cutoff)

        all_time = windows["all_time"]
        grand_total = all_time["grand_total"]
        by_account = all_time["by_account"]
        by_model = all_time["by_model"]

        # Map per-account window stats for instant UI lookup
        acc_by_win: dict[str, dict[str, dict[str, Any]]] = {
            win_key: {item["account_role"]: item for item in win_val["by_account"]}
            for win_key, win_val in windows.items()
        }
        for item in by_account:
            r = item["account_role"]
            item["tokens_7d"] = int((acc_by_win["7d"].get(r) or {}).get("total_tokens", 0))
            item["tokens_24h"] = int((acc_by_win["24h"].get(r) or {}).get("total_tokens", 0))
            item["tokens_5h"] = int((acc_by_win["5h"].get(r) or {}).get("total_tokens", 0))

        def _row_kind(row: sqlite3.Row) -> str:
            if int(row["measured_turns"] or 0) > 0:
                return "measured"
            if int(row["estimated_turns"] or 0) > 0:
                return "estimated"
            return "unavailable"

        by_conversation = [
            {
                "conversation_id": str(r["conversation_id"]),
                "title": str(r["title"] or r["conversation_id"]),
                "model": str(r["model"] or ""),
                "input_tokens": int(r["input_tokens"] or 0),
                "output_tokens": int(r["output_tokens"] or 0),
                "cached_tokens": int(r["cached_tokens"] or 0),
                "total_tokens": int(r["total_tokens"] or 0),
                "measured_turns": int(r["measured_turns"] or 0),
                "estimated_turns": int(r["estimated_turns"] or 0),
                "unavailable_turns": int(r["unavailable_turns"] or 0),
                "measurement_kind": _row_kind(r),
            }
            for r in by_conv_rows
        ]

        # Official multi-account quota summary from real AccountRecord objects
        total_accounts = len(account_list)
        connected_accounts = 0
        paid_accounts = 0
        free_accounts = 0
        weekly_vals: list[int] = []
        five_h_vals: list[int] = []
        claude_vals: list[int] = []
        quota_accounts: list[dict[str, Any]] = []
        latest_checked = int(report_updated_at or 0)

        for rec in account_list:
            if rec.checked_at > latest_checked:
                latest_checked = rec.checked_at
            if rec.state == "active":
                connected_accounts += 1
                tier_low = (rec.tier or "").lower()
                if ("paid" in tier_low) or ("pro" in tier_low) or ("ultra" in tier_low):
                    paid_accounts += 1
                else:
                    free_accounts += 1
            if rec.gemini_weekly.available:
                weekly_vals.append(rec.gemini_weekly.percent)
            if rec.gemini_5h.available:
                five_h_vals.append(rec.gemini_5h.percent)
            if rec.claude_weekly.available:
                claude_vals.append(rec.claude_weekly.percent)

            has_official = (
                rec.gemini_weekly.available
                or rec.gemini_5h.available
                or rec.claude_weekly.available
            )
            acc_all = acc_by_win["all_time"].get(rec.role) or {}
            acc_7d = acc_by_win["7d"].get(rec.role) or {}
            acc_24h = acc_by_win["24h"].get(rec.role) or {}
            acc_5h = acc_by_win["5h"].get(rec.role) or {}
            quota_accounts.append(
                {
                    "role": rec.role,
                    "squad": rec.squad,
                    "email": rec.email,
                    "state": rec.state,
                    "tier": rec.tier,
                    "checked_at": rec.checked_at,
                    "gemini_weekly_pct": rec.gemini_weekly.percent if rec.gemini_weekly.available else None,
                    "gemini_weekly_exact": rec.gemini_weekly.remaining_exact if rec.gemini_weekly.available else None,
                    "gemini_weekly_used_pct": rec.gemini_weekly.used_percent if rec.gemini_weekly.available else None,
                    "gemini_weekly_text": rec.gemini_weekly.text,
                    "gemini_weekly_reset": rec.gemini_weekly.reset,
                    "gemini_weekly_reset_short": rec.gemini_weekly.reset_short,
                    "gemini_5h_pct": rec.gemini_5h.percent if rec.gemini_5h.available else None,
                    "gemini_5h_exact": rec.gemini_5h.remaining_exact if rec.gemini_5h.available else None,
                    "gemini_5h_used_pct": rec.gemini_5h.used_percent if rec.gemini_5h.available else None,
                    "gemini_5h_text": rec.gemini_5h.text,
                    "gemini_5h_reset": rec.gemini_5h.reset,
                    "gemini_5h_reset_short": rec.gemini_5h.reset_short,
                    "claude_weekly_pct": rec.claude_weekly.percent if rec.claude_weekly.available else None,
                    "claude_weekly_exact": rec.claude_weekly.remaining_exact if rec.claude_weekly.available else None,
                    "claude_weekly_used_pct": rec.claude_weekly.used_percent if rec.claude_weekly.available else None,
                    "claude_weekly_text": rec.claude_weekly.text,
                    "claude_weekly_reset": rec.claude_weekly.reset,
                    "claude_weekly_reset_short": rec.claude_weekly.reset_short,
                    "tokens_all_time": int(acc_all.get("total_tokens", 0)),
                    "tokens_non_cached": int(acc_all.get("non_cached_tokens", 0)),
                    "tokens_7d": int(acc_7d.get("total_tokens", 0)),
                    "tokens_24h": int(acc_24h.get("total_tokens", 0)),
                    "tokens_5h": int(acc_5h.get("total_tokens", 0)),
                    "conversations_count": int(acc_all.get("conversations_count", 0)),
                    "measured_turns": int(acc_all.get("measured_turns", 0)),
                    "measurement_kind": "official_quota" if has_official else "unavailable",
                }
            )

        avg_weekly = round(sum(weekly_vals) / len(weekly_vals), 1) if weekly_vals else None
        avg_5h = round(sum(five_h_vals) / len(five_h_vals), 1) if five_h_vals else None
        avg_claude = round(sum(claude_vals) / len(claude_vals), 1) if claude_vals else None
        report_age_s = max(0, int(now - latest_checked)) if latest_checked > 0 else None
        is_stale = bool(report_age_s is not None and report_age_s > _STALE_REPORT_SECONDS)

        quota_summary = {
            "total_accounts": total_accounts,
            "connected_accounts": connected_accounts,
            "paid_accounts": paid_accounts,
            "free_accounts": free_accounts,
            "avg_gemini_weekly_pct": avg_weekly,
            "avg_gemini_weekly_used_pct": round(100.0 - avg_weekly, 1) if avg_weekly is not None else None,
            "min_gemini_weekly_pct": min(weekly_vals) if weekly_vals else None,
            "combined_gemini_weekly_pct_points": sum(weekly_vals),
            "total_gemini_weekly_capacity_points": len(weekly_vals) * 100,
            "avg_gemini_5h_pct": avg_5h,
            "avg_gemini_5h_used_pct": round(100.0 - avg_5h, 1) if avg_5h is not None else None,
            "avg_claude_weekly_pct": avg_claude,
            "avg_claude_weekly_used_pct": round(100.0 - avg_claude, 1) if avg_claude is not None else None,
            "report_updated_at": latest_checked,
            "report_updated_at_iso": report_updated_at_iso
            or (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(latest_checked)) if latest_checked > 0 else ""),
            "report_age_seconds": report_age_s,
            "is_stale": is_stale,
            "measurement_kind": "official_quota" if (weekly_vals or five_h_vals or claude_vals) else "unavailable",
            "accounts": quota_accounts,
        }

        history = [
            {
                "id": int(r["id"]),
                "role": str(r["role"]),
                "email": str(r["email"] or ""),
                "tier": str(r["tier"] or ""),
                "gemini_weekly_pct": r["gemini_weekly_pct"],
                "gemini_weekly_reset": str(r["gemini_weekly_reset"] or ""),
                "gemini_5h_pct": r["gemini_5h_pct"],
                "gemini_5h_reset": str(r["gemini_5h_reset"] or ""),
                "claude_weekly_pct": r["claude_weekly_pct"],
                "claude_weekly_reset": str(r["claude_weekly_reset"] or ""),
                "measurement_kind": "official_quota",
                "recorded_at": float(r["recorded_at"]),
            }
            for r in snap_rows
        ]
        recent_usage = [self._row_to_usage(r) for r in usage_hist_rows]

        return {
            "grand_total": grand_total,
            "windows": windows,
            "by_account": by_account,
            "by_model": by_model,
            "by_conversation": by_conversation,
            "quota_summary": quota_summary,
            "history": history,
            "recent_usage": recent_usage,
        }

    # ------------------------------------------------------------------
    # Row mappers & lifecycle
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_conversation(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": str(row["id"]),
            "title": str(row["title"]),
            "project": str(row["project"] or ""),
            "role": str(row["role"] or "altoy"),
            "model": str(row["model"] or ""),
            "effort": str(row["effort"] or "High"),
            "pinned": bool(row["pinned"]),
            "archived": bool(row["archived"]),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
            "agy_conversation_id": str(row["agy_conversation_id"] or ""),
            "working_dir": str(row["working_dir"] or "") if "working_dir" in keys else "",
            "message_count": int(row["message_count"]) if "message_count" in keys else 0,
        }

    @staticmethod
    def _row_to_usage(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "conversation_id": str(row["conversation_id"]),
            "turn_id": str(row["turn_id"]),
            "account_role": str(row["account_role"]),
            "account_email": str(row["account_email"] or ""),
            "model": str(row["model"] or ""),
            "effort": str(row["effort"] or ""),
            "input_tokens": row["input_tokens"],
            "output_tokens": row["output_tokens"],
            "cached_tokens": row["cached_tokens"],
            "total_tokens": row["total_tokens"],
            "measurement_kind": str(row["measurement_kind"]),
            "recorded_at": float(row["recorded_at"]),
        }

    @classmethod
    def _row_to_turn(cls, row: sqlite3.Row, usage_row: sqlite3.Row | None = None) -> dict[str, Any]:
        try:
            tool_events = json.loads(row["tool_events_json"] or "[]")
            if not isinstance(tool_events, list):
                tool_events = []
        except (TypeError, ValueError):
            tool_events = []
        try:
            subagents = json.loads(row["subagents_json"] or "[]")
            if not isinstance(subagents, list):
                subagents = []
        except (TypeError, ValueError):
            subagents = []
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
            if not isinstance(metadata, dict):
                metadata = {}
        except (TypeError, ValueError):
            metadata = {}
        try:
            att_raw = row["attachments_json"] if "attachments_json" in row.keys() else "[]"
            attachments = json.loads(att_raw or "[]")
            if not isinstance(attachments, list):
                attachments = []
        except (TypeError, ValueError):
            attachments = []

        return {
            "id": str(row["id"]),
            "conversation_id": str(row["conversation_id"]),
            "role": str(row["role"]),
            "content": str(row["content"] or ""),
            "model": str(row["model"] or ""),
            "effort": str(row["effort"] or ""),
            "status": str(row["status"] or "done"),
            "parent_id": row["parent_id"],
            "tool_events": tool_events,
            "subagents": subagents,
            "metadata": metadata,
            "attachments": attachments,
            "token_usage": cls._row_to_usage(usage_row) if usage_row is not None else None,
            "created_at": float(row["created_at"]),
            "completed_at": float(row["completed_at"]) if row["completed_at"] is not None else None,
        }

    @staticmethod
    def _row_to_subagent(row: sqlite3.Row) -> dict[str, Any]:
        try:
            steps = json.loads(row["steps_json"] or "[]")
            if not isinstance(steps, list):
                steps = []
        except (TypeError, ValueError):
            steps = []
        started = float(row["started_at"])
        finished = float(row["finished_at"]) if row["finished_at"] is not None else None
        elapsed = round((finished if finished is not None else time.time()) - started, 1)
        return {
            "id": str(row["id"]),
            "conversation_id": str(row["conversation_id"] or ""),
            "role": str(row["role"]),
            "squad": str(row["squad"] or ""),
            "email": str(row["email"] or ""),
            "model": str(row["model"] or ""),
            "effort": str(row["effort"] or ""),
            "status": str(row["status"]),
            "focus": str(row["focus"] or ""),
            "steps": steps,
            "output_tail": str(row["output_tail"] or ""),
            "started_at": started,
            "finished_at": finished,
            "elapsed_s": max(0.0, elapsed),
            "kind": "subagent",
        }

    def close(self) -> None:
        """Close the SQLite connection cleanly."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def __enter__(self) -> TokenTracker:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
