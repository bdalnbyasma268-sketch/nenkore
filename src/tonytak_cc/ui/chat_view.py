"""ChatGPT / Claude-inspired AI Commander & Team Event Bus Chat UI (PyQt5).

Self-contained module depending only on stdlib, PyQt5, optional Pygments, and
shared contracts in ``tonytak_cc.core.interfaces``.
"""

from __future__ import annotations

import html
import re
from typing import Any

from PyQt5.QtCore import (
    QEvent,
    QStringListModel,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QDesktopServices,
    QKeyEvent,
    QTextCursor,
)
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc.core.interfaces import (
    ALLOWED_EFFORTS,
    DARK_PALETTE,
    EFFORT_HINTS,
    LIGHT_PALETTE,
    MESSAGE_TYPES,
    OUTGOING_SENDERS,
    ROLE_COLORS,
    SQUAD_CHANNELS,
    WORKER_ROLES,
    ChatMessage,
    WorkerStatus,
    get_squad_for_role,
    redact_secrets,
)

try:
    from pygments import highlight as _pygments_highlight
    from pygments.formatters import HtmlFormatter as _HtmlFormatter
    from pygments.lexers import TextLexer as _TextLexer
    from pygments.lexers import get_lexer_by_name as _get_lexer_by_name
    from pygments.util import ClassNotFound as _PygmentsClassNotFound

    _HAS_PYGMENTS = True
except ImportError:
    _HAS_PYGMENTS = False


# ---------------------------------------------------------------------------
# Constants & Channel Topology
# ---------------------------------------------------------------------------

AI_CHANNEL_ID = "ai_commander"
ALL_CHANNEL_ID = "all"
MAX_CANVAS_WIDTH = 860
SIDEBAR_WIDTH = 266

DETAIL_METADATA_KEYS: tuple[str, ...] = (
    "worker_output",
    "details",
    "stderr",
    "command",
    "duration_s",
    "returncode",
    "raw",
)

ROLE_MENTIONS: tuple[str, ...] = (
    "@all",
    "@architect",
    "@docs",
    "@frontend",
    "@media_qa",
    *(f"@worker_{i}" for i in range(1, 11)),
    "@admin",
    "@server",
)

MSG_TYPE_LABELS: dict[str, str] = {
    "chat": "CHAT",
    "task": "TASK",
    "handoff": "HANDOFF",
    "bug_report": "BUG REPORT",
    "status": "STATUS",
}

FILTER_PILLS: tuple[tuple[str, str], ...] = (
    ("all", "All"),
    ("chat", "Chat"),
    ("task", "Task"),
    ("handoff", "Handoff"),
    ("bug_report", "Bug"),
    ("status", "Status"),
)

QUICK_PROMPTS: tuple[str, ...] = (
    "Summarize the status of Squads 1, 2, and 3",
    "List any open bug reports or blockers",
    "Draft a concise architecture review checklist",
    "Suggest the best model & effort allocation per role",
)

SQUAD_CHANNEL_MEMBERS: dict[str, tuple[str, ...]] = {
    cid: members for cid, _, members in SQUAD_CHANNELS
}
SQUAD_CHANNEL_TITLES: dict[str, str] = {
    cid: title for cid, title, _ in SQUAD_CHANNELS
}


def _palette_for(mode: str) -> dict[str, str]:
    return LIGHT_PALETTE if str(mode).lower() == "light" else DARK_PALETTE


def _channel_meta(channel_id: str) -> tuple[str, str, str]:
    """Return (title, subtitle, accent_hex) for a channel id."""
    cid = (channel_id or AI_CHANNEL_ID).strip()
    if cid == AI_CHANNEL_ID:
        return (
            "AI Commander",
            "Direct AI Commander · Runs agy with live streaming",
            "#10b981",
        )
    if cid == ALL_CHANNEL_ID:
        return (
            "All-Team Feed",
            "SQLite WAL Event Bus + legacy group_chat.log bridge",
            "#38bdf8",
        )
    if cid in SQUAD_CHANNEL_TITLES:
        members = ", ".join(f"@{m}" for m in SQUAD_CHANNEL_MEMBERS.get(cid, ()))
        color = {
            "squad_1": "#38bdf8",
            "squad_2": "#a78bfa",
            "squad_3": "#fbbf24",
        }.get(cid, "#38bdf8")
        return (SQUAD_CHANNEL_TITLES[cid], f"Squad channel · {members}", color)
    role = cid.lstrip("@")
    squad = get_squad_for_role(role)
    return (f"@{role}", f"Agent feed · {squad}", ROLE_COLORS.get(role, "#38bdf8"))


def _role_initials(name: str) -> str:
    clean = (name or "?").strip().lstrip("@").lower()
    if clean in ("ai_commander", "ai", "assistant"):
        return "AI"
    if clean in ("admin", "altoy", "owner", "user"):
        return "YO"
    if clean.startswith("worker_"):
        suffix = clean.split("_", 1)[1]
        return f"W{suffix[:2]}"
    parts = [p for p in re.split(r"[_\-\s]+", clean) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return clean[:2].upper() or "?"


def _short_squad_label(squad: str) -> str:
    if not squad:
        return ""
    if "Commander" in squad:
        return "Commander"
    if ":" in squad:
        return squad.split(":", 1)[0].strip()
    return squad


def _short_timestamp(ts: str) -> str:
    text = (ts or "").strip()
    if not text:
        return ""
    if "T" in text:
        part = text.split("T", 1)[1]
        return part[:5]
    if " " in text:
        return text.split(" ", 1)[1][:5]
    return text[:8]


def _coerce_message(raw: ChatMessage | dict[str, Any]) -> ChatMessage:
    if isinstance(raw, ChatMessage):
        sender = (raw.sender or "system").strip()
        is_out = raw.is_outgoing or sender.lower() in OUTGOING_SENDERS
        return ChatMessage(
            id=int(raw.id or 0),
            ts=str(raw.ts or ""),
            epoch=float(raw.epoch or 0.0),
            sender=sender,
            recipient=str(raw.recipient or ""),
            channel=str(raw.channel or ALL_CHANNEL_ID),
            msg_type=str(raw.msg_type or "chat").lower(),
            content=str(raw.content or ""),
            parent_id=raw.parent_id,
            metadata=dict(raw.metadata) if isinstance(raw.metadata, dict) else {},
            source=str(raw.source or "bus"),
            role_color=raw.role_color or ROLE_COLORS.get(sender.lower(), ""),
            squad_label=raw.squad_label or get_squad_for_role(sender.lower()),
            is_outgoing=is_out,
        )
    data = raw if isinstance(raw, dict) else {}
    sender = str(data.get("sender") or "system").strip()
    is_out = bool(data.get("is_outgoing", False)) or sender.lower() in OUTGOING_SENDERS
    meta = data.get("metadata")
    parent_val = data.get("parent_id")
    parent_id = int(parent_val) if parent_val not in (None, "", 0) else None
    return ChatMessage(
        id=int(data.get("id") or 0),
        ts=str(data.get("ts") or ""),
        epoch=float(data.get("epoch") or 0.0),
        sender=sender,
        recipient=str(data.get("recipient") or ""),
        channel=str(data.get("channel") or ALL_CHANNEL_ID),
        msg_type=str(data.get("msg_type") or "chat").lower(),
        content=str(data.get("content") or ""),
        parent_id=parent_id,
        metadata=dict(meta) if isinstance(meta, dict) else {},
        source=str(data.get("source") or "bus"),
        role_color=str(data.get("role_color") or ROLE_COLORS.get(sender.lower(), "")),
        squad_label=str(data.get("squad_label") or get_squad_for_role(sender.lower())),
        is_outgoing=is_out,
    )


def _coerce_worker_status(status: WorkerStatus | dict[str, Any]) -> WorkerStatus:
    if isinstance(status, WorkerStatus):
        return status
    data = status if isinstance(status, dict) else {}
    return WorkerStatus(
        busy=bool(data.get("busy", False)),
        role=str(data.get("role") or ""),
        model=str(data.get("model") or ""),
        working_dir=str(data.get("working_dir") or ""),
        started_at=str(data.get("started_at") or ""),
        started_epoch=float(data.get("started_epoch") or 0.0),
        pid=int(data.get("pid") or 0),
        meta=dict(data.get("meta")) if isinstance(data.get("meta"), dict) else {},
    )


# ---------------------------------------------------------------------------
# Pure-Stdlib Markdown Parser & Syntax Highlighter (optional Pygments)
# ---------------------------------------------------------------------------

_FENCE_OPEN_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([^\s`~]*).*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_UL_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^\s*\d+\.\s+(.*)$")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_LINK_RE = re.compile(r"\[([^\[\]\n]+)\]\(([^()\s]+)\)")
_BARE_URL_RE = re.compile(r"(?<!['\"=>])((?:https?://|file:///)[^\s<>'\"`)\]]+)")
_BOLD_ITALIC_RE = re.compile(r"\*\*\*(.+?)\*\*\*")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|(?<!\w)__(.+?)__(?!\w)")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)|(?<!\w)_([^_\n]+?)_(?!\w)")
_STRIKE_RE = re.compile(r"~~(.+?)~~")
_SAFE_URL_SCHEMES = ("http://", "https://", "file://", "mailto:")

_FALLBACK_PY_KW = re.compile(
    r"\b(def|class|return|import|from|as|if|elif|else|for|while|in|try|except|"
    r"finally|with|async|await|yield|lambda|and|or|not|is|None|True|False|"
    r"function|const|let|var|export|default|interface|type|new|echo|fi|then|"
    r"do|done|SELECT|FROM|WHERE|INSERT|UPDATE|DELETE|CREATE|TABLE)\b"
)
_FALLBACK_STRING = re.compile(r"(&quot;.*?&quot;|&#x27;.*?&#x27;)")
_FALLBACK_COMMENT = re.compile(r"((?:#|//).*)$", re.MULTILINE)


def split_markdown_segments(text: str) -> list[dict[str, str]]:
    """Split markdown text into ordered ``text`` and fenced ``code`` segments.

    Handles bare fences, language info strings, multiple code blocks, and
    unclosed fences emitted during live AI streaming.
    """
    if not text:
        return []
    segments: list[dict[str, str]] = []
    text_lines: list[str] = []
    code_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_lang = ""

    def _flush_text() -> None:
        nonlocal text_lines
        if text_lines:
            joined = "\n".join(text_lines)
            if joined.strip():
                segments.append({"type": "text", "content": joined.strip("\n")})
            text_lines = []

    def _flush_code() -> None:
        nonlocal code_lines, fence_lang
        segments.append(
            {
                "type": "code",
                "language": fence_lang,
                "content": "\n".join(code_lines),
            }
        )
        code_lines = []
        fence_lang = ""

    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not in_fence:
            match = _FENCE_OPEN_RE.match(line)
            if match:
                _flush_text()
                marker = match.group(1)
                fence_char = marker[0]
                fence_len = len(marker)
                fence_lang = (match.group(2) or "").strip().lower()
                in_fence = True
                code_lines = []
            else:
                text_lines.append(line)
        else:
            stripped = line.strip()
            if (
                len(stripped) >= fence_len
                and set(stripped) == {fence_char}
            ):
                _flush_code()
                in_fence = False
                fence_char = ""
                fence_len = 0
            else:
                code_lines.append(line)

    if in_fence:
        # Gracefully emit unclosed fence during live streaming.
        _flush_code()
    else:
        _flush_text()
    return segments


def _is_safe_url(url: str) -> bool:
    low = (url or "").strip().lower()
    return any(low.startswith(scheme) for scheme in _SAFE_URL_SCHEMES)


def _highlight_code_html(code: str, language: str = "", theme: str = "dark") -> str:
    """Return syntax-highlighted HTML fragment safe for Qt rich-text ``<pre>``."""
    safe_code = redact_secrets(code or "")
    if _HAS_PYGMENTS and safe_code:
        style_name = "monokai" if str(theme).lower() != "light" else "monokai"
        try:
            lexer = (
                _get_lexer_by_name(language, stripall=False)
                if language
                else _TextLexer(stripall=False)
            )
        except _PygmentsClassNotFound:
            lexer = _TextLexer(stripall=False)
        try:
            formatter = _HtmlFormatter(
                noclasses=True,
                nowrap=True,
                style=style_name,
            )
            highlighted = _pygments_highlight(safe_code, lexer, formatter)
            return highlighted.rstrip("\n")
        except Exception:
            pass

    escaped = html.escape(safe_code, quote=True)
    if language in ("", "text", "plain", "txt"):
        return escaped
    # Lightweight deterministic fallback highlighter when Pygments is unavailable.
    tokens: list[str] = []

    def _stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"\x00TK{idx}\x00"

    def _color_comment(match: re.Match[str]) -> str:
        return _stash(f'<span style="color:#64748b;font-style:italic;">{match.group(1)}</span>')

    def _color_string(match: re.Match[str]) -> str:
        return _stash(f'<span style="color:#a5d6ff;">{match.group(1)}</span>')

    def _color_kw(match: re.Match[str]) -> str:
        return f'<span style="color:#ff7b72;font-weight:600;">{match.group(1)}</span>'

    out = _FALLBACK_COMMENT.sub(_color_comment, escaped)
    out = _FALLBACK_STRING.sub(_color_string, out)
    out = _FALLBACK_PY_KW.sub(_color_kw, out)
    for idx, frag in enumerate(tokens):
        out = out.replace(f"\x00TK{idx}\x00", frag)
    return out


def _render_inline_markdown(raw_text: str, pal: dict[str, str]) -> str:
    """Escape untrusted inline text and convert Markdown inline syntax to HTML."""
    stashed: list[str] = []

    def _stash(fragment: str) -> str:
        idx = len(stashed)
        stashed.append(fragment)
        return f"\x00INL{idx}\x00"

    # Extract inline code spans before escaping so backtick contents stay verbatim.
    def _replace_code(match: re.Match[str]) -> str:
        code_html = html.escape(match.group(1), quote=True)
        return _stash(
            f'<code style="background-color:{pal["bg_elevated"]};'
            f'color:{pal["accent"]};'
            f'font-family:\'JetBrains Mono\',\'Fira Code\',\'DejaVu Sans Mono\',monospace;'
            f'font-size:92%;">&nbsp;{code_html}&nbsp;</code>'
        )

    # Extract markdown links before escaping text/URL.
    def _replace_md_link(match: re.Match[str]) -> str:
        label = html.escape(match.group(1), quote=True)
        url = match.group(2).strip()
        if not _is_safe_url(url):
            return _stash(f"{label} ({html.escape(url, quote=True)})")
        href = html.escape(url, quote=True)
        return _stash(
            f'<a href="{href}" style="color:{pal["accent"]};text-decoration:underline;">'
            f"{label}</a>"
        )

    work = _INLINE_CODE_RE.sub(_replace_code, raw_text)
    work = _MD_LINK_RE.sub(_replace_md_link, work)

    # Escape all remaining raw text against HTML/XSS injection.
    work = html.escape(work, quote=True)

    # Convert bare safe URLs (including file:// links).
    def _replace_bare_url(match: re.Match[str]) -> str:
        raw_url = match.group(1)
        trailing = ""
        while raw_url and raw_url[-1] in ".,;:!?":
            trailing = raw_url[-1] + trailing
            raw_url = raw_url[:-1]
        unescaped_check = html.unescape(raw_url)
        if not _is_safe_url(unescaped_check):
            return match.group(1)
        return _stash(
            f'<a href="{raw_url}" style="color:{pal["accent"]};text-decoration:underline;">'
            f"{raw_url}</a>{trailing}"
        )

    work = _BARE_URL_RE.sub(_replace_bare_url, work)
    work = _BOLD_ITALIC_RE.sub(r"<b><i>\1</i></b>", work)
    work = _BOLD_RE.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", work)
    work = _ITALIC_RE.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", work)
    work = _STRIKE_RE.sub(r"<s>\1</s>", work)

    for idx, frag in enumerate(stashed):
        work = work.replace(f"\x00INL{idx}\x00", frag)
    return work


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _parse_alignments(sep_line: str) -> list[str]:
    aligns: list[str] = []
    for cell in _split_table_row(sep_line):
        c = cell.strip()
        if c.startswith(":") and c.endswith(":"):
            aligns.append("center")
        elif c.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")
    return aligns


def _render_prose_html(text: str, pal: dict[str, str]) -> str:
    """Render a prose-only markdown segment (no fenced code blocks) to safe HTML."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if _HR_RE.match(stripped):
            blocks.append(f'<hr style="border:0;border-top:1px solid {pal["border"]};margin:8px 0;">')
            i += 1
            continue

        # Headings
        h_match = _HEADING_RE.match(stripped)
        if h_match:
            level = min(4, len(h_match.group(1)))
            sizes = {1: "17px", 2: "15px", 3: "14px", 4: "13px"}
            body = _render_inline_markdown(h_match.group(2).strip(), pal)
            blocks.append(
                f'<h{level} style="margin:8px 0 4px 0;font-size:{sizes[level]};'
                f'font-weight:700;color:{pal["text_primary"]};">{body}</h{level}>'
            )
            i += 1
            continue

        # GitHub-flavored table
        if (
            "|" in line
            and i + 1 < total
            and _TABLE_SEP_RE.match(lines[i + 1])
        ):
            headers = _split_table_row(line)
            aligns = _parse_alignments(lines[i + 1])
            i += 2
            rows: list[list[str]] = []
            while i < total and "|" in lines[i] and lines[i].strip():
                rows.append(_split_table_row(lines[i]))
                i += 1
            th_cells = []
            for col_idx, cell in enumerate(headers):
                align = aligns[col_idx] if col_idx < len(aligns) else "left"
                th_cells.append(
                    f'<th align="{align}" style="padding:6px 10px;'
                    f'background-color:{pal["bg_elevated"]};'
                    f'border:1px solid {pal["border"]};'
                    f'color:{pal["text_primary"]};font-weight:600;">'
                    f"{_render_inline_markdown(cell, pal)}</th>"
                )
            tr_html = [f"<tr>{''.join(th_cells)}</tr>"]
            for row in rows:
                td_cells = []
                for col_idx in range(len(headers)):
                    cell = row[col_idx] if col_idx < len(row) else ""
                    align = aligns[col_idx] if col_idx < len(aligns) else "left"
                    td_cells.append(
                        f'<td align="{align}" style="padding:5px 10px;'
                        f'border:1px solid {pal["border"]};'
                        f'color:{pal["text_primary"]};">'
                        f"{_render_inline_markdown(cell, pal)}</td>"
                    )
                tr_html.append(f"<tr>{''.join(td_cells)}</tr>")
            blocks.append(
                f'<table cellspacing="0" cellpadding="0" '
                f'style="border-collapse:collapse;margin:8px 0;'
                f'border:1px solid {pal["border"]};">{"".join(tr_html)}</table>'
            )
            continue

        # Blockquote
        if _QUOTE_RE.match(line):
            q_lines: list[str] = []
            while i < total and _QUOTE_RE.match(lines[i]):
                q_lines.append(_QUOTE_RE.match(lines[i]).group(1))  # type: ignore[union-attr]
                i += 1
            q_html = "<br>".join(_render_inline_markdown(ql, pal) for ql in q_lines)
            blocks.append(
                f'<blockquote style="margin:6px 0;padding:4px 10px;'
                f'border-left:3px solid {pal["accent"]};'
                f'color:{pal["text_secondary"]};">{q_html}</blockquote>'
            )
            continue

        # Unordered list
        if _UL_RE.match(line):
            items: list[str] = []
            while i < total and _UL_RE.match(lines[i]):
                item_txt = _UL_RE.match(lines[i]).group(1)  # type: ignore[union-attr]
                items.append(
                    f'<li style="margin:2px 0;">{_render_inline_markdown(item_txt, pal)}</li>'
                )
                i += 1
            blocks.append(
                f'<ul style="margin:4px 0 6px 18px;padding:0;">{"".join(items)}</ul>'
            )
            continue

        # Ordered list
        if _OL_RE.match(line):
            items = []
            while i < total and _OL_RE.match(lines[i]):
                item_txt = _OL_RE.match(lines[i]).group(1)  # type: ignore[union-attr]
                items.append(
                    f'<li style="margin:2px 0;">{_render_inline_markdown(item_txt, pal)}</li>'
                )
                i += 1
            blocks.append(
                f'<ol style="margin:4px 0 6px 18px;padding:0;">{"".join(items)}</ol>'
            )
            continue

        # Paragraph
        p_lines: list[str] = []
        while i < total:
            cur = lines[i]
            if not cur.strip():
                break
            if (
                _HEADING_RE.match(cur.strip())
                or _HR_RE.match(cur.strip())
                or _UL_RE.match(cur)
                or _OL_RE.match(cur)
                or _QUOTE_RE.match(cur)
                or ("|" in cur and i + 1 < total and _TABLE_SEP_RE.match(lines[i + 1]))
            ):
                break
            p_lines.append(_render_inline_markdown(cur, pal))
            i += 1
        if p_lines:
            blocks.append(f'<p style="margin:4px 0;line-height:1.48;">{"<br>".join(p_lines)}</p>')

    return "".join(blocks)


def render_markdown_to_html(text: str, theme: str = "dark") -> str:
    """Convert Markdown text (including fenced code blocks) to safe Qt HTML.

    Supports headings, bold/italic/strikethrough, inline code, blockquotes,
    unordered/ordered lists, horizontal rules, GFM tables, safe ``http(s)`` /
    ``file://`` links, and syntax-highlighted fenced code blocks (via Pygments
    when available, with stdlib fallback). All untrusted HTML is escaped and
    secrets are redacted.
    """
    if not text:
        return ""
    pal = _palette_for(theme)
    safe_text = redact_secrets(text)
    segments = split_markdown_segments(safe_text)
    parts: list[str] = []
    for seg in segments:
        if seg["type"] == "code":
            lang = seg.get("language") or "text"
            lang_badge = html.escape(lang.upper(), quote=True)
            highlighted = _highlight_code_html(seg["content"], seg.get("language", ""), theme=theme)
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="0" '
                f'style="margin:6px 0;border:1px solid {pal["border"]};'
                f'background-color:{pal["code_bg"]};">'
                f'<tr><td style="padding:4px 10px;background-color:#111827;'
                f'color:#94a3b8;font-size:10px;font-weight:700;">{lang_badge}</td></tr>'
                f'<tr><td style="padding:8px 10px;">'
                f'<pre style="margin:0;color:#e2e8f0;'
                f'font-family:\'JetBrains Mono\',\'Fira Code\',\'DejaVu Sans Mono\',monospace;'
                f'font-size:12px;white-space:pre-wrap;">{highlighted}</pre>'
                f"</td></tr></table>"
            )
        else:
            parts.append(_render_prose_html(seg["content"], pal))
    return (
        f'<div style="color:{pal["text_primary"]};font-size:13px;">'
        f'{"".join(parts)}</div>'
    )


# ---------------------------------------------------------------------------
# Sub-Widgets
# ---------------------------------------------------------------------------


class _CodeBlockWidget(QFrame):
    """Fenced code block widget with language badge and one-click Copy button."""

    def __init__(
        self,
        code: str,
        language: str = "",
        theme: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("codeBlockCard")
        self._raw_code = code
        self._language = (language or "").strip().lower()
        self._theme = theme
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_text)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        self._header = QFrame(self)
        self._header.setObjectName("codeBlockHeader")
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(12, 6, 8, 6)
        header_layout.setSpacing(8)

        self.lang_label = QLabel(self._language or "text", self._header)
        self.lang_label.setObjectName("codeBlockLang")
        header_layout.addWidget(self.lang_label)
        header_layout.addStretch(1)

        self.copy_btn = QPushButton("Copy", self._header)
        self.copy_btn.setObjectName("codeCopyBtn")
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFixedHeight(24)
        self.copy_btn.clicked.connect(self._copy_to_clipboard)
        header_layout.addWidget(self.copy_btn)

        layout.addWidget(self._header)

        self.code_label = QLabel(self)
        self.code_label.setObjectName("codeBlockBody")
        self.code_label.setTextFormat(Qt.RichText)
        self.code_label.setWordWrap(True)
        self.code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.code_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        layout.addWidget(self.code_label)

        self.update_content(code, language, theme)

    def raw_code(self) -> str:
        return self._raw_code

    def update_content(self, code: str, language: str = "", theme: str | None = None) -> None:
        self._raw_code = code
        self._language = (language or "").strip().lower()
        if theme is not None:
            self._theme = theme
        self.lang_label.setText(self._language or "text")
        highlighted = _highlight_code_html(code, self._language, theme=self._theme)
        self.code_label.setText(
            f'<pre style="margin:0;color:#e2e8f0;'
            f'font-family:\'JetBrains Mono\',\'Fira Code\',\'DejaVu Sans Mono\',monospace;'
            f'font-size:12px;line-height:1.45;white-space:pre-wrap;">{highlighted}</pre>'
        )
        self.apply_theme(self._theme)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        pal = _palette_for(theme)
        border = pal["border_strong"] if theme == "light" else pal["border"]
        header_bg = "#1e293b" if theme == "light" else "#0f172a"
        self.setStyleSheet(
            f"""
            QFrame#codeBlockCard {{
                background-color: {pal["code_bg"]};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QFrame#codeBlockHeader {{
                background-color: {header_bg};
                border-bottom: 1px solid {border};
                border-top-left-radius: 9px;
                border-top-right-radius: 9px;
            }}
            QLabel#codeBlockLang {{
                color: #94a3b8;
                border: none;
                font-size: 11px;
                font-weight: 600;
                font-family: 'JetBrains Mono', 'Fira Code', 'DejaVu Sans Mono', monospace;
            }}
            QPushButton#codeCopyBtn {{
                background-color: transparent;
                color: #cbd5e1;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#codeCopyBtn:hover {{
                background-color: #334155;
                color: #f8fafc;
            }}
            QLabel#codeBlockBody {{
                border: none;
                padding: 10px 12px;
                background-color: transparent;
            }}
            """
        )

    def _copy_to_clipboard(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._raw_code)
        self.copy_btn.setText("Copied ✓")
        self._copy_reset_timer.start(1600)

    def _reset_copy_text(self) -> None:
        self.copy_btn.setText("Copy")


class _CollapsibleDetails(QFrame):
    """Collapsible execution/worker output panel with automatic secret redaction."""

    def __init__(
        self,
        metadata: dict[str, Any],
        theme: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("detailsCard")
        self._theme = theme
        self._expanded = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        summary_bits: list[str] = []
        if "returncode" in metadata and metadata["returncode"] is not None:
            summary_bits.append(f"exit {metadata['returncode']}")
        if "duration_s" in metadata and metadata["duration_s"] not in (None, ""):
            dur = metadata["duration_s"]
            summary_bits.append(f"{dur:.1f}s" if isinstance(dur, float) else f"{dur}s")
        suffix = f" · {' · '.join(summary_bits)}" if summary_bits else ""
        self._base_title = f"Execution details{suffix}"

        self.toggle_btn = QPushButton(f"▸ {self._base_title}", self)
        self.toggle_btn.setObjectName("detailsToggleBtn")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(False)
        self.toggle_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.toggle_btn.clicked.connect(self._on_toggled)
        layout.addWidget(self.toggle_btn)

        self.body_label = QLabel(self)
        self.body_label.setObjectName("detailsBody")
        self.body_label.setWordWrap(True)
        self.body_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body_label.setText(self._format_metadata(metadata))
        self.body_label.setVisible(False)
        layout.addWidget(self.body_label)

        self.apply_theme(theme)

    @staticmethod
    def has_details(metadata: dict[str, Any] | None) -> bool:
        if not isinstance(metadata, dict):
            return False
        for key in DETAIL_METADATA_KEYS:
            val = metadata.get(key)
            if val is not None and str(val).strip() != "":
                return True
        return False

    @staticmethod
    def _format_metadata(metadata: dict[str, Any]) -> str:
        sections: list[str] = []
        ordered_labels = (
            ("command", "Command"),
            ("returncode", "Exit Code"),
            ("duration_s", "Duration"),
            ("worker_output", "Worker Output"),
            ("stderr", "Stderr"),
            ("details", "Details"),
            ("raw", "Raw"),
        )
        for key, label in ordered_labels:
            if key not in metadata or metadata[key] is None:
                continue
            val = metadata[key]
            text = str(val).strip()
            if not text:
                continue
            safe_val = redact_secrets(text)
            if key == "duration_s" and isinstance(val, (int, float)):
                safe_val = f"{val:.2f}s"
            sections.append(f"{label}:\n{safe_val}" if "\n" in safe_val else f"{label}: {safe_val}")
        return "\n\n".join(sections)

    def is_expanded(self) -> bool:
        return self._expanded

    def _on_toggled(self, checked: bool) -> None:
        self._expanded = checked
        arrow = "▾" if checked else "▸"
        self.toggle_btn.setText(f"{arrow} {self._base_title}")
        self.body_label.setVisible(checked)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        pal = _palette_for(theme)
        self.setStyleSheet(
            f"""
            QFrame#detailsCard {{
                background-color: {pal["bg_base"]};
                border: 1px solid {pal["border"]};
                border-radius: 8px;
            }}
            QPushButton#detailsToggleBtn {{
                background-color: transparent;
                color: {pal["text_secondary"]};
                border: none;
                padding: 6px 10px;
                font-size: 11px;
                font-weight: 600;
                text-align: left;
            }}
            QPushButton#detailsToggleBtn:hover {{
                color: {pal["text_primary"]};
            }}
            QLabel#detailsBody {{
                color: {pal["text_secondary"]};
                border: none;
                border-top: 1px solid {pal["border"]};
                padding: 8px 10px;
                font-family: 'JetBrains Mono', 'Fira Code', 'DejaVu Sans Mono', monospace;
                font-size: 11px;
            }}
            """
        )


class _ChannelButton(QPushButton):
    """Sidebar channel row button with colored dot, label, and count badge."""

    def __init__(
        self,
        channel_id: str,
        label: str,
        color: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.channel_id = channel_id
        self._label_text = label
        self._dot_color = color
        self._active = False
        self._count = 0
        self._theme = "dark"
        self.setObjectName("channelRowBtn")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(34)

        row = QHBoxLayout(self)
        row.setContentsMargins(9, 0, 7, 0)
        row.setSpacing(6)

        self._dot = QLabel("●", self)
        self._dot.setFixedWidth(12)
        self._dot.setAlignment(Qt.AlignCenter)
        self._dot.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(self._dot)

        self._title = QLabel(label, self)
        self._title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addWidget(self._title, 1)

        self._badge = QLabel("", self)
        self._badge.setAlignment(Qt.AlignCenter)
        self._badge.setMinimumWidth(20)
        self._badge.setFixedHeight(18)
        self._badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._badge.setVisible(False)
        row.addWidget(self._badge)

        self.apply_theme("dark")

    def matches_filter(self, needle: str) -> bool:
        q = (needle or "").strip().lower()
        if not q:
            return True
        return q in self._label_text.lower() or q in self.channel_id.lower()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.apply_theme(self._theme)

    def set_count(self, count: int) -> None:
        self._count = max(0, int(count or 0))
        if self._count > 0:
            self._badge.setText("99+" if self._count > 99 else str(self._count))
            self._badge.setVisible(True)
            self.setToolTip(f"{self._label_text} ({self._count} messages)")
        else:
            self._badge.setVisible(False)
            self.setToolTip(self._label_text)

    def count(self) -> int:
        return self._count

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        pal = _palette_for(theme)
        bg = pal["accent_soft"] if self._active else "transparent"
        border = pal["accent"] if self._active else "transparent"
        text_color = pal["text_primary"] if self._active else pal["text_secondary"]
        weight = "600" if self._active else "500"
        hover_bg = pal["accent_soft"] if self._active else pal["bg_hover"]
        badge_bg = pal["accent"] if self._active else pal["bg_elevated"]
        badge_fg = "#082f49" if (self._active and theme != "light") else (
            "#ffffff" if self._active else pal["text_secondary"]
        )
        self.setStyleSheet(
            f"""
            QPushButton#channelRowBtn {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 8px;
                text-align: left;
            }}
            QPushButton#channelRowBtn:hover {{
                background-color: {hover_bg};
            }}
            """
        )
        self._dot.setStyleSheet(
            f"color: {self._dot_color}; font-size: 10px; background: transparent; border: none;"
        )
        self._title.setStyleSheet(
            f"color: {text_color}; font-size: 12px; font-weight: {weight};"
            f" background: transparent; border: none;"
        )
        self._badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_fg}; border: none;"
            f" font-size: 10px; font-weight: 700; border-radius: 9px; padding: 0 5px;"
        )


class _MessageCard(QFrame):
    """Rendered message card supporting Markdown, code blocks, details, and replies."""

    reply_requested = pyqtSignal(object)  # emits ChatMessage
    file_link_clicked = pyqtSignal(str)

    def __init__(
        self,
        message: ChatMessage,
        theme: str = "dark",
        streaming: bool = False,
        show_reply: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.message = message
        self._theme = theme
        self._streaming = streaming
        self._show_reply = show_reply
        self._code_widgets: list[_CodeBlockWidget] = []
        self._details_widget: _CollapsibleDetails | None = None

        self._is_ai = not message.is_outgoing and (
            message.source == "ai_commander"
            or message.sender.lower() in ("ai_commander", "assistant")
        )
        self._is_user = message.is_outgoing and not self._is_ai
        self.setObjectName("msgCardUser" if self._is_user else "msgCardAgent")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(12)
        outer.setAlignment(Qt.AlignTop)
        outer.setSizeConstraint(QLayout.SetMinimumSize)

        # Circular monogram avatar
        self._avatar = QLabel(_role_initials(message.sender), self)
        self._avatar.setFixedSize(32, 32)
        self._avatar.setAlignment(Qt.AlignCenter)
        outer.addWidget(self._avatar, 0, Qt.AlignTop)

        # Right column: header + rich segments + collapsible details
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        outer.addLayout(col, 1)

        # Header row
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        col.addLayout(header)

        display_name = self._display_sender()
        self._sender_lbl = QLabel(display_name, self)
        self._sender_lbl.setObjectName("msgSenderName")
        header.addWidget(self._sender_lbl)

        self._squad_pill: QLabel | None = None
        short_squad = _short_squad_label(message.squad_label)
        if short_squad and not self._is_user and not self._is_ai:
            self._squad_pill = QLabel(short_squad, self)
            header.addWidget(self._squad_pill)

        self._recipient_lbl: QLabel | None = None
        if message.recipient and not self._is_ai and message.recipient != AI_CHANNEL_ID:
            self._recipient_lbl = QLabel(f"→ {message.recipient}", self)
            header.addWidget(self._recipient_lbl)

        self._type_pill: QLabel | None = None
        if (
            not self._is_ai
            and message.msg_type
            and (message.msg_type != "chat" or not self._is_user)
            and message.channel != AI_CHANNEL_ID
        ):
            self._type_pill = QLabel(
                MSG_TYPE_LABELS.get(message.msg_type, message.msg_type.upper()),
                self,
            )
            header.addWidget(self._type_pill)

        self._parent_pill: QLabel | None = None
        if message.parent_id:
            self._parent_pill = QLabel(f"↩ #{message.parent_id}", self)
            header.addWidget(self._parent_pill)

        self._streaming_pill = QLabel("Streaming…", self)
        self._streaming_pill.setVisible(streaming)
        header.addWidget(self._streaming_pill)

        header.addStretch(1)

        self._ts_lbl = QLabel(_short_timestamp(message.ts), self)
        self._ts_lbl.setToolTip(message.ts)
        header.addWidget(self._ts_lbl)

        self._reply_btn: QPushButton | None = None
        if show_reply and message.id > 0:
            self._reply_btn = QPushButton("Reply", self)
            self._reply_btn.setObjectName("msgReplyBtn")
            self._reply_btn.setCursor(Qt.PointingHandCursor)
            self._reply_btn.setFixedHeight(22)
            self._reply_btn.clicked.connect(lambda: self.reply_requested.emit(self.message))
            header.addWidget(self._reply_btn)

        # Content segments host
        self._content_host = QWidget(self)
        self._content_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._content_layout = QVBoxLayout(self._content_host)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(8)
        self._content_layout.setSizeConstraint(QLayout.SetMinimumSize)
        col.addWidget(self._content_host)

        # Details host
        self._details_host = QWidget(self)
        self._details_layout = QVBoxLayout(self._details_host)
        self._details_layout.setContentsMargins(0, 2, 0, 0)
        self._details_layout.setSpacing(0)
        col.addWidget(self._details_host)

        self._rebuild_details()
        self.apply_theme(theme)

    def _display_sender(self) -> str:
        low = self.message.sender.lower()
        if self._is_ai:
            return "AI Commander"
        if low in OUTGOING_SENDERS:
            return f"You ({self.message.sender})"
        return self.message.sender

    def _accent_color(self) -> str:
        if self._is_ai:
            return "#10b981"
        if self.message.role_color:
            return self.message.role_color
        return ROLE_COLORS.get(self.message.sender.lower(), "#38bdf8")

    def code_blocks(self) -> list[_CodeBlockWidget]:
        return list(self._code_widgets)

    def details_widget(self) -> _CollapsibleDetails | None:
        return self._details_widget

    def set_content(
        self,
        content: str,
        metadata: dict[str, Any] | None = None,
        streaming: bool = False,
    ) -> None:
        self.message.content = content
        if metadata is not None:
            self.message.metadata = dict(metadata)
        self._streaming = streaming
        self._streaming_pill.setVisible(streaming)
        self._rebuild_content()
        if metadata is not None:
            self._rebuild_details()
        self.apply_theme(self._theme)

    def matches_filter(self, msg_type: str, search: str) -> bool:
        if msg_type and msg_type != "all" and self.message.msg_type != msg_type:
            return False
        q = (search or "").strip().lower()
        if not q:
            return True
        haystack = " ".join(
            [
                self.message.sender,
                self.message.recipient,
                self.message.msg_type,
                self.message.content,
            ]
        ).lower()
        return q in haystack

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _rebuild_content(self) -> None:
        self._clear_layout(self._content_layout)
        self._code_widgets.clear()
        pal = _palette_for(self._theme)
        safe_content = redact_secrets(self.message.content or "")
        segments = split_markdown_segments(safe_content)
        if not segments and self._streaming:
            lbl = QLabel("▍", self._content_host)
            lbl.setStyleSheet(f"color: {pal['accent']}; font-size: 14px;")
            self._content_layout.addWidget(lbl)
            return

        for seg in segments:
            if seg["type"] == "code":
                block = _CodeBlockWidget(
                    seg["content"],
                    language=seg.get("language", ""),
                    theme=self._theme,
                    parent=self._content_host,
                )
                self._code_widgets.append(block)
                self._content_layout.addWidget(block)
            else:
                rich_html = _render_prose_html(seg["content"], pal)
                lbl = QLabel(
                    f'<div style="color:{pal["text_primary"]};font-size:13.5px;">{rich_html}</div>',
                    self._content_host,
                )
                lbl.setObjectName("msgProseLabel")
                lbl.setTextFormat(Qt.RichText)
                lbl.setWordWrap(True)
                lbl.setOpenExternalLinks(False)
                lbl.setTextInteractionFlags(
                    Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse
                )
                lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
                lbl.linkActivated.connect(self._on_link_activated)
                self._content_layout.addWidget(lbl)

    def _rebuild_details(self) -> None:
        self._clear_layout(self._details_layout)
        self._details_widget = None
        if _CollapsibleDetails.has_details(self.message.metadata):
            self._details_widget = _CollapsibleDetails(
                self.message.metadata,
                theme=self._theme,
                parent=self._details_host,
            )
            self._details_layout.addWidget(self._details_widget)
            self._details_host.setVisible(True)
        else:
            self._details_host.setVisible(False)
        self._content_layout.activate()
        self._content_host.updateGeometry()
        if self.layout() is not None:
            self.layout().activate()
        self.updateGeometry()

    def _on_link_activated(self, url: str) -> None:
        low = (url or "").strip().lower()
        if low.startswith("file://"):
            self.file_link_clicked.emit(url)
        elif low.startswith(("http://", "https://", "mailto:")):
            QDesktopServices.openUrl(QUrl(url))

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        pal = _palette_for(theme)
        accent = self._accent_color()

        card_bg = pal["bg_elevated"] if self._is_user else pal["bg_surface"]
        card_border = pal["border_strong"] if self._is_user else pal["border"]
        self.setStyleSheet(
            f"""
            QFrame#msgCardUser {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: 14px;
            }}
            QFrame#msgCardAgent {{
                background-color: {card_bg};
                border: 1px solid {card_border};
                border-radius: 14px;
            }}
            QLabel#msgSenderName {{
                color: {pal["text_primary"]};
                border: none;
                font-size: 13px;
                font-weight: 700;
            }}
            QLabel#msgProseLabel {{
                border: none;
                background-color: transparent;
            }}
            QPushButton#msgReplyBtn {{
                background-color: transparent;
                color: {pal["text_muted"]};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 1px 8px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton#msgReplyBtn:hover {{
                color: {pal["text_primary"]};
                background-color: {pal["bg_hover"]};
                border-color: {pal["border"]};
            }}
            """
        )

        avatar_bg = QColor(accent)
        avatar_bg.setAlpha(45)
        rgba = f"rgba({avatar_bg.red()}, {avatar_bg.green()}, {avatar_bg.blue()}, 0.18)"
        self._avatar.setStyleSheet(
            f"""
            background-color: {rgba};
            color: {accent};
            border: 1px solid {accent};
            border-radius: 16px;
            font-size: 11px;
            font-weight: 700;
            """
        )

        if self._squad_pill is not None:
            self._squad_pill.setStyleSheet(
                f"background-color: {pal['bg_elevated']}; color: {pal['text_secondary']};"
                f" border-radius: 5px; padding: 1px 6px; font-size: 10px; font-weight: 600;"
            )
        if self._recipient_lbl is not None:
            self._recipient_lbl.setStyleSheet(
                f"color: {pal['text_muted']}; font-size: 11px; font-weight: 500;"
            )
        if self._type_pill is not None:
            badge_styles = {
                "task": (pal["accent_soft"], pal["accent"]),
                "handoff": (pal["purple_soft"], pal["purple"]),
                "bug_report": (pal["danger_soft"], pal["danger"]),
                "status": (pal["warning_soft"], pal["warning"]),
                "chat": (pal["bg_elevated"], pal["text_secondary"]),
            }
            bg, fg = badge_styles.get(self.message.msg_type, badge_styles["chat"])
            self._type_pill.setStyleSheet(
                f"background-color: {bg}; color: {fg};"
                f" border-radius: 5px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )
        if self._parent_pill is not None:
            self._parent_pill.setStyleSheet(
                f"background-color: {pal['bg_elevated']}; color: {pal['accent']};"
                f" border-radius: 5px; padding: 1px 6px; font-size: 10px; font-weight: 600;"
            )
        self._streaming_pill.setStyleSheet(
            f"background-color: {pal['success_soft']}; color: {pal['success']};"
            f" border-radius: 5px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        self._ts_lbl.setStyleSheet(f"color: {pal['text_muted']}; font-size: 11px;")

        # Rebuild prose & code widgets so inline colors follow the active theme cleanly.
        if self._details_widget is not None:
            self._details_widget.apply_theme(theme)
        self._rebuild_content()
        self._content_layout.activate()
        self._content_host.updateGeometry()
        if self.layout() is not None:
            self.layout().activate()
        self.updateGeometry()


class _EmptyStateCard(QFrame):
    """Welcome empty state with quick prompt chips in AI Commander mode."""

    prompt_clicked = pyqtSignal(str)

    def __init__(self, theme: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("emptyStateCard")
        self._theme = theme
        self._is_ai = True
        self._chip_buttons: list[QPushButton] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 36, 28, 36)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignCenter)

        self._badge = QLabel("AI", self)
        self._badge.setFixedSize(48, 48)
        self._badge.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._badge, 0, Qt.AlignHCenter)

        self._title = QLabel("AI Commander", self)
        self._title.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title)

        self._subtitle = QLabel("", self)
        self._subtitle.setAlignment(Qt.AlignCenter)
        self._subtitle.setWordWrap(True)
        self._subtitle.setMaximumWidth(520)
        layout.addWidget(self._subtitle, 0, Qt.AlignHCenter)

        self._chips_host = QWidget(self)
        chips_grid = QVBoxLayout(self._chips_host)
        chips_grid.setContentsMargins(0, 8, 0, 0)
        chips_grid.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(8)
        row_bot = QHBoxLayout()
        row_bot.setSpacing(8)
        for idx, text in enumerate(QUICK_PROMPTS):
            btn = QPushButton(text, self._chips_host)
            btn.setObjectName("quickPromptChip")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, t=text: self.prompt_clicked.emit(t))
            self._chip_buttons.append(btn)
            if idx < 2:
                row_top.addWidget(btn)
            else:
                row_bot.addWidget(btn)
        chips_grid.addLayout(row_top)
        chips_grid.addLayout(row_bot)
        layout.addWidget(self._chips_host)

        self.set_mode(AI_CHANNEL_ID)
        self.apply_theme(theme)

    def set_mode(self, channel_id: str) -> None:
        self._is_ai = channel_id == AI_CHANNEL_ID
        title, subtitle, color = _channel_meta(channel_id)
        if self._is_ai:
            self._badge.setText("AI")
            self._title.setText("How can I help command your team today?")
            self._subtitle.setText(
                "Chat directly with agy using your selected model and reasoning effort. "
                "Responses stream live with syntax-highlighted code blocks."
            )
            self._chips_host.setVisible(True)
        else:
            self._badge.setText(_role_initials(channel_id if channel_id != ALL_CHANNEL_ID else "all"))
            self._title.setText(f"No messages in {title} yet")
            self._subtitle.setText(
                f"{subtitle}. Post a message below using @mentions or structured message types."
            )
            self._chips_host.setVisible(False)
        self._badge_color = color
        self.apply_theme(self._theme)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        pal = _palette_for(theme)
        color = getattr(self, "_badge_color", pal["success"])
        qc = QColor(color)
        rgba = f"rgba({qc.red()}, {qc.green()}, {qc.blue()}, 0.16)"
        self.setStyleSheet(
            f"""
            QFrame#emptyStateCard {{
                background-color: transparent;
                border: none;
            }}
            QPushButton#quickPromptChip {{
                background-color: {pal["bg_surface"]};
                color: {pal["text_primary"]};
                border: 1px solid {pal["border"]};
                border-radius: 10px;
                padding: 9px 14px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton#quickPromptChip:hover {{
                background-color: {pal["bg_elevated"]};
                border-color: {pal["accent"]};
            }}
            """
        )
        self._badge.setStyleSheet(
            f"background-color: {rgba}; color: {color}; border: 1px solid {color};"
            f" border-radius: 24px; font-size: 16px; font-weight: 700;"
        )
        self._title.setStyleSheet(
            f"color: {pal['text_primary']}; font-size: 19px; font-weight: 700;"
        )
        self._subtitle.setStyleSheet(
            f"color: {pal['text_secondary']}; font-size: 13px;"
        )


class _ComposerTextEdit(QTextEdit):
    """Auto-expanding multi-line composer with Enter-to-send & @role autocomplete."""

    send_triggered = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("composerTextEdit")
        self.setAcceptRichText(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setPlaceholderText("Message AI Commander…")
        self._min_height = 44
        self._max_height = 180
        self.setFixedHeight(self._min_height)

        self._model = QStringListModel(list(ROLE_MENTIONS), self)
        self._completer = QCompleter(self._model, self)
        self._completer.setWidget(self)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.PopupCompletion)
        self._completer.setFilterMode(Qt.MatchContains)
        self._completer.activated.connect(self._insert_completion)

        self.textChanged.connect(self._adjust_height)

    def completer(self) -> QCompleter:
        return self._completer

    def mention_suggestions(self) -> list[str]:
        return list(self._model.stringList())

    def _current_mention_prefix(self) -> str:
        cursor = self.textCursor()
        block_text = cursor.block().text()
        col = cursor.positionInBlock()
        before = block_text[:col]
        match = re.search(r"(?:^|\s)(@[A-Za-z0-9_]*)$", before)
        return match.group(1) if match else ""

    def _insert_completion(self, completion: str) -> None:
        prefix = self._current_mention_prefix()
        cursor = self.textCursor()
        if prefix:
            cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefix))
            cursor.removeSelectedText()
        cursor.insertText(f"{completion} ")
        self.setTextCursor(cursor)

    def _update_completer_popup(self) -> None:
        prefix = self._current_mention_prefix()
        if not prefix:
            self._completer.popup().hide()
            return
        self._completer.setCompletionPrefix(prefix)
        popup = self._completer.popup()
        if self._completer.completionCount() == 0:
            popup.hide()
            return
        popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(
            popup.sizeHintForColumn(0)
            + popup.verticalScrollBar().sizeHint().width()
            + 24
        )
        self._completer.complete(rect)

    def _adjust_height(self) -> None:
        doc = self.document()
        doc.setTextWidth(max(120, self.viewport().width()))
        doc_h = int(doc.size().height()) + 14
        target = max(self._min_height, min(self._max_height, doc_h))
        if self.height() != target:
            self.setFixedHeight(target)

    def resizeEvent(self, event: QEvent) -> None:
        super().resizeEvent(event)
        self._adjust_height()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        popup = self._completer.popup()
        if popup.isVisible():
            if event.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Tab):
                idx = popup.currentIndex()
                if idx.isValid():
                    self._insert_completion(str(idx.data()))
                    popup.hide()
                    event.accept()
                    return
            elif event.key() == Qt.Key_Escape:
                popup.hide()
                event.accept()
                return
            elif event.key() in (Qt.Key_Up, Qt.Key_Down):
                super().keyPressEvent(event)
                return

        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if event.modifiers() & Qt.ShiftModifier:
                self.insertPlainText("\n")
                event.accept()
                return
            self.send_triggered.emit()
            event.accept()
            return

        super().keyPressEvent(event)
        self._update_completer_popup()


# ---------------------------------------------------------------------------
# Main ChatView Widget
# ---------------------------------------------------------------------------


class ChatView(QWidget):
    """ChatGPT / Claude-style AI Commander & multi-channel Team Event Bus view."""

    send_ai_requested = pyqtSignal(str, str, str, bool)
    send_team_requested = pyqtSignal(str, str, str, str, str, object)
    channel_changed = pyqtSignal(str)
    cancel_ai_requested = pyqtSignal()
    file_link_clicked = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatViewRoot")

        self._theme = "dark"
        self._current_channel = AI_CHANNEL_ID
        self._messages: list[ChatMessage] = []
        self._message_cards: list[_MessageCard] = []
        self._channel_buttons: dict[str, _ChannelButton] = {}
        self._filter_buttons: dict[str, QPushButton] = {}
        self._active_type_filter = "all"
        self._reply_parent: ChatMessage | None = None
        self._sidebar_collapsed = False

        # Live AI streaming state
        self._stream_buffer = ""
        self._stream_card: _MessageCard | None = None
        self._stream_message: ChatMessage | None = None

        # Thinking banner animation timer (only active while thinking=True)
        self._thinking_active = False
        self._thinking_base_label = "AI Commander is thinking"
        self._thinking_dots = 0
        self._thinking_timer = QTimer(self)
        self._thinking_timer.setInterval(380)
        self._thinking_timer.timeout.connect(self._tick_thinking)

        self._build_ui()
        self._apply_channel_ui(self._current_channel)
        self.apply_theme("dark")

    # -- UI Construction -----------------------------------------------------

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Left Channel Sidebar ----
        self.sidebar = QFrame(self)
        self.sidebar.setObjectName("chatSidebar")
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(10, 12, 10, 10)
        sb_layout.setSpacing(8)

        sb_header = QHBoxLayout()
        sb_header.setContentsMargins(4, 0, 2, 0)
        self._sb_title = QLabel("Conversations", self.sidebar)
        self._sb_title.setObjectName("sidebarTitle")
        sb_header.addWidget(self._sb_title, 1)

        self._collapse_btn = QToolButton(self.sidebar)
        self._collapse_btn.setObjectName("sidebarToggleBtn")
        self._collapse_btn.setText("«")
        self._collapse_btn.setToolTip("Collapse sidebar")
        self._collapse_btn.setCursor(Qt.PointingHandCursor)
        self._collapse_btn.clicked.connect(self._toggle_sidebar)
        sb_header.addWidget(self._collapse_btn)
        sb_layout.addLayout(sb_header)

        self.channel_search_edit = QLineEdit(self.sidebar)
        self.channel_search_edit.setObjectName("sidebarSearch")
        self.channel_search_edit.setPlaceholderText("Filter channels…")
        self.channel_search_edit.setClearButtonEnabled(True)
        self.channel_search_edit.textChanged.connect(self._filter_sidebar_channels)
        sb_layout.addWidget(self.channel_search_edit)

        sb_scroll = QScrollArea(self.sidebar)
        sb_scroll.setObjectName("sidebarScroll")
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        sb_list_host = QWidget(sb_scroll)
        sb_list_host.setObjectName("sidebarListHost")
        self._sb_list_layout = QVBoxLayout(sb_list_host)
        self._sb_list_layout.setContentsMargins(0, 2, 0, 2)
        self._sb_list_layout.setSpacing(2)

        self._section_labels: list[QLabel] = []
        self._add_sidebar_section("AI ASSISTANT")
        self._add_channel_button(AI_CHANNEL_ID, "AI Commander", "#10b981")

        self._add_sidebar_section("TEAM FEEDS")
        self._add_channel_button(ALL_CHANNEL_ID, "All-Team Feed", "#38bdf8")

        self._add_sidebar_section("SQUAD CHANNELS")
        for cid, title, _ in SQUAD_CHANNELS:
            _, _, accent = _channel_meta(cid)
            self._add_channel_button(cid, title, accent)

        self._add_sidebar_section("AGENTS / ROLES")
        for role in WORKER_ROLES:
            self._add_channel_button(role, f"@{role}", ROLE_COLORS.get(role, "#38bdf8"))

        self._sb_list_layout.addStretch(1)
        sb_scroll.setWidget(sb_list_host)
        sb_layout.addWidget(sb_scroll, 1)

        # Bottom Worker Status Pill
        self.worker_status_card = QFrame(self.sidebar)
        self.worker_status_card.setObjectName("workerStatusCard")
        ws_layout = QVBoxLayout(self.worker_status_card)
        ws_layout.setContentsMargins(10, 8, 10, 8)
        ws_layout.setSpacing(2)

        ws_top = QHBoxLayout()
        ws_top.setSpacing(6)
        self._ws_dot = QLabel("●", self.worker_status_card)
        self._ws_dot.setFixedWidth(10)
        ws_top.addWidget(self._ws_dot)
        self.worker_status_label = QLabel("Workers Idle", self.worker_status_card)
        self.worker_status_label.setObjectName("workerStatusTitle")
        ws_top.addWidget(self.worker_status_label, 1)
        ws_layout.addLayout(ws_top)

        self.worker_status_detail = QLabel("No active task", self.worker_status_card)
        self.worker_status_detail.setObjectName("workerStatusDetail")
        self.worker_status_detail.setWordWrap(True)
        ws_layout.addWidget(self.worker_status_detail)

        sb_layout.addWidget(self.worker_status_card)
        root.addWidget(self.sidebar)

        # ---- Right Main Pane ----
        main_pane = QWidget(self)
        main_pane.setObjectName("chatMainPane")
        main_layout = QVBoxLayout(main_pane)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Top Chat Header Bar (clean 2-row layout prevents control overlap at narrow widths)
        self.header_bar = QFrame(main_pane)
        self.header_bar.setObjectName("chatHeaderBar")
        self.header_bar.setMinimumHeight(62)
        h_outer = QVBoxLayout(self.header_bar)
        h_outer.setContentsMargins(16, 8, 16, 8)
        h_outer.setSpacing(6)

        h_layout = QHBoxLayout()
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(10)

        self._expand_btn = QToolButton(self.header_bar)
        self._expand_btn.setObjectName("sidebarToggleBtn")
        self._expand_btn.setText("»")
        self._expand_btn.setToolTip("Show conversations sidebar")
        self._expand_btn.setCursor(Qt.PointingHandCursor)
        self._expand_btn.setVisible(False)
        self._expand_btn.clicked.connect(self._toggle_sidebar)
        h_layout.addWidget(self._expand_btn)

        self._header_dot = QLabel("●", self.header_bar)
        self._header_dot.setFixedWidth(14)
        h_layout.addWidget(self._header_dot)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        self.header_title = QLabel("AI Commander", self.header_bar)
        self.header_title.setObjectName("chatHeaderTitle")
        title_col.addWidget(self.header_title)
        self.header_subtitle = QLabel("", self.header_bar)
        self.header_subtitle.setObjectName("chatHeaderSubtitle")
        title_col.addWidget(self.header_subtitle)
        h_layout.addLayout(title_col, 1)
        h_outer.addLayout(h_layout)

        # AI Commander Controls
        self._ai_controls = QWidget(self.header_bar)
        ai_ctrl_layout = QHBoxLayout(self._ai_controls)
        ai_ctrl_layout.setContentsMargins(0, 0, 0, 0)
        ai_ctrl_layout.setSpacing(8)

        self._model_caption = QLabel("Model", self._ai_controls)
        self._model_caption.setObjectName("headerCaption")
        ai_ctrl_layout.addWidget(self._model_caption)

        self.model_combo = QComboBox(self._ai_controls)
        self.model_combo.setObjectName("headerCombo")
        self.model_combo.setMinimumWidth(180)
        self.model_combo.setMaximumWidth(260)
        self.model_combo.addItem("Gemini Hydrogen")
        ai_ctrl_layout.addWidget(self.model_combo)

        self._effort_caption = QLabel("Thinking", self._ai_controls)
        self._effort_caption.setObjectName("headerCaption")
        ai_ctrl_layout.addWidget(self._effort_caption)

        self.effort_combo = QComboBox(self._ai_controls)
        self.effort_combo.setObjectName("headerCombo")
        self.effort_combo.setMinimumWidth(96)
        for idx, effort in enumerate(ALLOWED_EFFORTS):
            self.effort_combo.addItem(effort)
            self.effort_combo.setItemData(idx, EFFORT_HINTS.get(effort, ""), Qt.ToolTipRole)
        self.effort_combo.setCurrentText("High")
        self.effort_combo.currentTextChanged.connect(self._update_effort_tooltip)
        self._update_effort_tooltip("High")
        ai_ctrl_layout.addWidget(self.effort_combo)

        self.continue_checkbox = QCheckBox("Continue", self._ai_controls)
        self.continue_checkbox.setObjectName("continuePill")
        self.continue_checkbox.setToolTip("Continue previous agy session (--continue)")
        self.continue_checkbox.setCursor(Qt.PointingHandCursor)
        ai_ctrl_layout.addWidget(self.continue_checkbox)

        ai_ctrl_layout.addStretch(1)

        self.new_chat_btn = QPushButton("New Chat", self._ai_controls)
        self.new_chat_btn.setObjectName("headerActionBtn")
        self.new_chat_btn.setCursor(Qt.PointingHandCursor)
        self.new_chat_btn.clicked.connect(self._on_new_chat)
        ai_ctrl_layout.addWidget(self.new_chat_btn)

        h_outer.addWidget(self._ai_controls)

        # Team / Squad / Role Controls
        self._team_controls = QWidget(self.header_bar)
        team_ctrl_layout = QHBoxLayout(self._team_controls)
        team_ctrl_layout.setContentsMargins(0, 0, 0, 0)
        team_ctrl_layout.setSpacing(6)

        for key, label in FILTER_PILLS:
            pill = QPushButton(label, self._team_controls)
            pill.setObjectName("filterPill")
            pill.setCheckable(True)
            pill.setChecked(key == "all")
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda _=False, k=key: self._set_type_filter(k))
            self._filter_buttons[key] = pill
            team_ctrl_layout.addWidget(pill)

        team_ctrl_layout.addStretch(1)

        self.team_search_edit = QLineEdit(self._team_controls)
        self.team_search_edit.setObjectName("headerSearch")
        self.team_search_edit.setPlaceholderText("Search messages…")
        self.team_search_edit.setClearButtonEnabled(True)
        self.team_search_edit.setMinimumWidth(160)
        self.team_search_edit.setMaximumWidth(230)
        self.team_search_edit.textChanged.connect(lambda _text: self._apply_message_filters())
        team_ctrl_layout.addWidget(self.team_search_edit)

        h_outer.addWidget(self._team_controls)
        main_layout.addWidget(self.header_bar)

        # ---- Centered Conversation Canvas ----
        self.scroll_area = QScrollArea(main_pane)
        self.scroll_area.setObjectName("chatScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        canvas_host = QWidget(self.scroll_area)
        canvas_host.setObjectName("chatCanvasHost")
        canvas_outer = QHBoxLayout(canvas_host)
        canvas_outer.setContentsMargins(24, 18, 24, 18)
        canvas_outer.setSpacing(0)
        canvas_outer.addStretch(1)

        self._messages_column = QWidget(canvas_host)
        self._messages_column.setObjectName("messagesColumn")
        self._messages_column.setMaximumWidth(MAX_CANVAS_WIDTH)
        self._messages_column.setMinimumWidth(300)
        self._messages_column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._messages_layout = QVBoxLayout(self._messages_column)
        self._messages_layout.setContentsMargins(0, 0, 0, 0)
        self._messages_layout.setSpacing(14)
        self._messages_layout.setSizeConstraint(QLayout.SetMinimumSize)

        self._empty_card = _EmptyStateCard(theme=self._theme, parent=self._messages_column)
        self._empty_card.prompt_clicked.connect(self._on_quick_prompt_clicked)
        self._messages_layout.addWidget(self._empty_card)

        self._messages_layout.addStretch(1)
        canvas_outer.addWidget(self._messages_column, 100)
        canvas_outer.addStretch(1)

        self.scroll_area.setWidget(canvas_host)
        main_layout.addWidget(self.scroll_area, 1)

        # ---- Centered Composer Shell ----
        self.composer_shell = QFrame(main_pane)
        self.composer_shell.setObjectName("chatComposerShell")
        shell_outer = QHBoxLayout(self.composer_shell)
        shell_outer.setContentsMargins(24, 8, 24, 14)
        shell_outer.setSpacing(0)
        shell_outer.addStretch(1)

        composer_col = QWidget(self.composer_shell)
        composer_col.setMaximumWidth(MAX_CANVAS_WIDTH)
        composer_col.setMinimumWidth(300)
        composer_col.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        c_layout = QVBoxLayout(composer_col)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(8)

        # Thinking / Streaming Banner
        self._thinking_banner = QFrame(composer_col)
        self._thinking_banner.setObjectName("thinkingBanner")
        self._thinking_banner.setVisible(False)
        tb_layout = QHBoxLayout(self._thinking_banner)
        tb_layout.setContentsMargins(12, 7, 10, 7)
        tb_layout.setSpacing(10)

        self._thinking_dot = QLabel("◉", self._thinking_banner)
        tb_layout.addWidget(self._thinking_dot)
        self.thinking_label = QLabel("AI Commander is thinking...", self._thinking_banner)
        self.thinking_label.setObjectName("thinkingLabel")
        tb_layout.addWidget(self.thinking_label, 1)

        self.cancel_btn = QPushButton("Stop", self._thinking_banner)
        self.cancel_btn.setObjectName("stopThinkingBtn")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setFixedHeight(26)
        self.cancel_btn.clicked.connect(self.cancel_ai_requested.emit)
        tb_layout.addWidget(self.cancel_btn)
        c_layout.addWidget(self._thinking_banner)

        # Active Reply Indicator Pill
        self._reply_banner = QFrame(composer_col)
        self._reply_banner.setObjectName("replyBanner")
        self._reply_banner.setVisible(False)
        rb_layout = QHBoxLayout(self._reply_banner)
        rb_layout.setContentsMargins(12, 5, 8, 5)
        rb_layout.setSpacing(8)

        self.reply_label = QLabel("", self._reply_banner)
        self.reply_label.setObjectName("replyLabel")
        rb_layout.addWidget(self.reply_label, 1)

        self.clear_reply_btn = QToolButton(self._reply_banner)
        self.clear_reply_btn.setObjectName("clearReplyBtn")
        self.clear_reply_btn.setText("×")
        self.clear_reply_btn.setToolTip("Cancel reply")
        self.clear_reply_btn.setCursor(Qt.PointingHandCursor)
        self.clear_reply_btn.clicked.connect(self._clear_reply)
        rb_layout.addWidget(self.clear_reply_btn)
        c_layout.addWidget(self._reply_banner)

        # Team-mode compact meta row
        self._team_meta_bar = QWidget(composer_col)
        meta_layout = QHBoxLayout(self._team_meta_bar)
        meta_layout.setContentsMargins(4, 0, 4, 0)
        meta_layout.setSpacing(8)

        self._from_lbl = QLabel("From", self._team_meta_bar)
        self._from_lbl.setObjectName("metaCaption")
        meta_layout.addWidget(self._from_lbl)
        self.sender_combo = QComboBox(self._team_meta_bar)
        self.sender_combo.setObjectName("metaCombo")
        self.sender_combo.addItems(["admin", "owner", "user"])
        meta_layout.addWidget(self.sender_combo)

        self._to_lbl = QLabel("To", self._team_meta_bar)
        self._to_lbl.setObjectName("metaCaption")
        meta_layout.addWidget(self._to_lbl)
        self.recipient_combo = QComboBox(self._team_meta_bar)
        self.recipient_combo.setObjectName("metaCombo")
        self.recipient_combo.addItems(["all", *WORKER_ROLES, "server", "system"])
        meta_layout.addWidget(self.recipient_combo)

        self._type_lbl = QLabel("Type", self._team_meta_bar)
        self._type_lbl.setObjectName("metaCaption")
        meta_layout.addWidget(self._type_lbl)
        self.msg_type_combo = QComboBox(self._team_meta_bar)
        self.msg_type_combo.setObjectName("metaCombo")
        self.msg_type_combo.addItems(list(MESSAGE_TYPES))
        meta_layout.addWidget(self.msg_type_combo)

        meta_layout.addStretch(1)
        self._mention_hint = QLabel("Tip: type @ to mention a role", self._team_meta_bar)
        self._mention_hint.setObjectName("composerHint")
        meta_layout.addWidget(self._mention_hint)
        c_layout.addWidget(self._team_meta_bar)

        # Rounded Composer Input Box
        self._composer_box = QFrame(composer_col)
        self._composer_box.setObjectName("composerBox")
        box_layout = QHBoxLayout(self._composer_box)
        box_layout.setContentsMargins(14, 8, 10, 8)
        box_layout.setSpacing(10)

        self.composer = _ComposerTextEdit(self._composer_box)
        self.composer.send_triggered.connect(self._on_send_clicked)
        box_layout.addWidget(self.composer, 1)

        self.send_btn = QPushButton("Send ↑", self._composer_box)
        self.send_btn.setObjectName("sendPillBtn")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setFixedHeight(36)
        self.send_btn.setMinimumWidth(84)
        self.send_btn.clicked.connect(self._on_send_clicked)
        box_layout.addWidget(self.send_btn, 0, Qt.AlignBottom)

        c_layout.addWidget(self._composer_box)

        self._footer_hint = QLabel(
            "Enter to send · Shift+Enter for new line · @ to mention a role",
            composer_col,
        )
        self._footer_hint.setObjectName("composerHint")
        self._footer_hint.setAlignment(Qt.AlignCenter)
        c_layout.addWidget(self._footer_hint)

        shell_outer.addWidget(composer_col, 100)
        shell_outer.addStretch(1)
        main_layout.addWidget(self.composer_shell)

        root.addWidget(main_pane, 1)

    def _add_sidebar_section(self, title: str) -> None:
        lbl = QLabel(title, self.sidebar)
        lbl.setObjectName("sidebarSection")
        self._section_labels.append(lbl)
        self._sb_list_layout.addWidget(lbl)

    def _add_channel_button(self, channel_id: str, label: str, color: str) -> None:
        btn = _ChannelButton(channel_id, label, color, self.sidebar)
        btn.clicked.connect(lambda _=False, cid=channel_id: self.set_active_channel(cid))
        self._channel_buttons[channel_id] = btn
        self._sb_list_layout.addWidget(btn)

    # -- Public API ----------------------------------------------------------

    def current_channel(self) -> str:
        """Return currently active channel id."""
        return self._current_channel

    def set_active_channel(self, channel_id: str) -> None:
        """Switch active channel, updating sidebar highlights and header controls."""
        cid = (channel_id or AI_CHANNEL_ID).strip()
        changed = cid != self._current_channel
        self._current_channel = cid
        self._apply_channel_ui(cid)
        if changed:
            self._clear_reply()
            self.channel_changed.emit(cid)

    def set_channel_counts(self, counts: dict[str, int]) -> None:
        """Update unread/message count badges across sidebar channel buttons."""
        mapping = counts if isinstance(counts, dict) else {}
        for cid, btn in self._channel_buttons.items():
            btn.set_count(int(mapping.get(cid, 0) or 0))

    def set_messages(self, messages: list[ChatMessage] | list[dict[str, Any]]) -> None:
        """Replace displayed conversation messages and re-render cleanly."""
        self._clear_message_cards()
        self._stream_card = None
        self._stream_buffer = ""
        self._stream_message = None
        self._messages = [_coerce_message(m) for m in (messages or [])]
        for msg in self._messages:
            self._insert_message_card(msg, streaming=False)
        self._refresh_empty_state()
        self._apply_message_filters()
        self._scroll_to_bottom(force=True)

    def append_message(self, message: ChatMessage | dict[str, Any]) -> None:
        """Append a single message card to the conversation canvas."""
        was_near_bottom = self._is_near_bottom()
        msg = _coerce_message(message)
        self._messages.append(msg)
        self._insert_message_card(msg, streaming=False)
        self._refresh_empty_state()
        self._apply_message_filters()
        if was_near_bottom or msg.is_outgoing:
            self._scroll_to_bottom(force=True)

    def append_ai_stream_chunk(self, chunk: str) -> None:
        """Append a live streaming text chunk to the active AI Commander card."""
        if not chunk:
            return
        was_near_bottom = self._is_near_bottom()
        self._stream_buffer += chunk
        if self._stream_message is None:
            self._stream_message = ChatMessage(
                sender="ai_commander",
                recipient="admin",
                channel=AI_CHANNEL_ID,
                msg_type="chat",
                content=self._stream_buffer,
                source="ai_commander",
                role_color="#10b981",
                squad_label="Supreme Commander",
                is_outgoing=False,
            )
            self._messages.append(self._stream_message)
            self._stream_card = self._insert_message_card(self._stream_message, streaming=True)
            self._refresh_empty_state()
        else:
            self._stream_message.content = self._stream_buffer
            if self._stream_card is not None:
                self._stream_card.set_content(self._stream_buffer, streaming=True)
        if was_near_bottom or self._current_channel == AI_CHANNEL_ID:
            self._scroll_to_bottom(force=False)

    def finalize_ai_response(
        self,
        full_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Finalize an active AI stream (or append a completed AI message)."""
        final_content = full_text if full_text else self._stream_buffer
        meta_dict = dict(metadata) if isinstance(metadata, dict) else None

        if self._stream_message is not None and self._stream_card is not None:
            self._stream_message.content = final_content
            if meta_dict is not None:
                self._stream_message.metadata = meta_dict
            self._stream_card.set_content(
                final_content,
                metadata=meta_dict,
                streaming=False,
            )
        else:
            msg = ChatMessage(
                sender="ai_commander",
                recipient="admin",
                channel=AI_CHANNEL_ID,
                msg_type="chat",
                content=final_content,
                metadata=meta_dict or {},
                source="ai_commander",
                role_color="#10b981",
                squad_label="Supreme Commander",
                is_outgoing=False,
            )
            self._messages.append(msg)
            self._insert_message_card(msg, streaming=False)
            self._refresh_empty_state()

        self._stream_buffer = ""
        self._stream_card = None
        self._stream_message = None
        self._apply_message_filters()
        self._scroll_to_bottom(force=True)

    def set_worker_status(self, status: WorkerStatus | dict[str, Any]) -> None:
        """Update the live worker status pill at the bottom of the sidebar."""
        ws = _coerce_worker_status(status)
        pal = _palette_for(self._theme)
        if ws.busy:
            role_txt = ws.role or "worker"
            self.worker_status_label.setText(f"Busy · {role_txt}")
            details = [part for part in (ws.model, ws.started_at) if part]
            self.worker_status_detail.setText(" · ".join(details) if details else "Running task…")
            self._ws_dot.setStyleSheet(f"color: {pal['warning']}; font-size: 10px;")
        else:
            self.worker_status_label.setText("Workers Idle")
            self.worker_status_detail.setText("No active task")
            self._ws_dot.setStyleSheet(f"color: {pal['success']}; font-size: 10px;")

    def set_thinking(self, active: bool, label: str = "") -> None:
        """Show/hide the thinking banner with animated dots and Stop button."""
        self._thinking_active = bool(active)
        self._thinking_banner.setVisible(self._thinking_active)
        if self._thinking_active:
            raw_label = (label or "AI Commander is thinking").rstrip(". ")
            self._thinking_base_label = raw_label or "AI Commander is thinking"
            self._thinking_dots = 0
            self.thinking_label.setText(f"{self._thinking_base_label}...")
            self._thinking_timer.start()
        else:
            self._thinking_timer.stop()

    def set_available_models(
        self,
        models: list[str],
        selected_model: str = "",
        selected_effort: str = "High",
    ) -> None:
        """Populate AI Commander model and thinking/reasoning effort selectors."""
        deduped: list[str] = []
        seen: set[str] = set()
        for item in models or []:
            name = str(item or "").strip()
            if name and name not in seen:
                seen.add(name)
                deduped.append(name)
        if not deduped:
            deduped = ["Gemini Hydrogen"]

        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(deduped)
        if selected_model and selected_model.strip() in deduped:
            self.model_combo.setCurrentText(selected_model.strip())
        elif selected_model and selected_model.strip():
            self.model_combo.addItem(selected_model.strip())
            self.model_combo.setCurrentText(selected_model.strip())
        self.model_combo.blockSignals(False)

        eff_target = (selected_effort or "High").strip().lower()
        for idx, effort in enumerate(ALLOWED_EFFORTS):
            if effort.lower() == eff_target:
                self.effort_combo.setCurrentIndex(idx)
                break
        self._update_effort_tooltip(self.effort_combo.currentText())

    def apply_theme(self, mode: str) -> None:
        """Apply dark or light palette stylesheet across ChatView and children."""
        self._theme = "light" if str(mode).lower() == "light" else "dark"
        pal = _palette_for(self._theme)
        self.setStyleSheet(
            f"""
            QWidget#chatViewRoot {{
                background-color: {pal["bg_base"]};
                color: {pal["text_primary"]};
            }}
            QFrame#chatSidebar {{
                background-color: {pal["bg_surface"]};
                border-right: 1px solid {pal["border"]};
            }}
            QLabel#sidebarTitle {{
                color: {pal["text_primary"]};
                font-size: 14px;
                font-weight: 700;
            }}
            QLabel#sidebarSection {{
                color: {pal["text_muted"]};
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.8px;
                padding: 10px 6px 3px 6px;
            }}
            QScrollArea#sidebarScroll, QWidget#sidebarListHost {{
                background-color: transparent;
                border: none;
            }}
            QLineEdit#sidebarSearch, QLineEdit#headerSearch {{
                background-color: {pal["bg_elevated"]};
                color: {pal["text_primary"]};
                border: 1px solid {pal["border"]};
                border-radius: 8px;
                padding: 5px 10px;
                font-size: 12px;
            }}
            QLineEdit#sidebarSearch:focus, QLineEdit#headerSearch:focus {{
                border-color: {pal["accent"]};
            }}
            QFrame#workerStatusCard {{
                background-color: {pal["bg_elevated"]};
                border: 1px solid {pal["border"]};
                border-radius: 10px;
            }}
            QLabel#workerStatusTitle {{
                color: {pal["text_primary"]};
                font-size: 12px;
                font-weight: 600;
            }}
            QLabel#workerStatusDetail {{
                color: {pal["text_secondary"]};
                font-size: 11px;
            }}
            QToolButton#sidebarToggleBtn {{
                background-color: transparent;
                color: {pal["text_secondary"]};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 2px 6px;
                font-size: 14px;
                font-weight: 700;
            }}
            QToolButton#sidebarToggleBtn:hover {{
                background-color: {pal["bg_hover"]};
                color: {pal["text_primary"]};
            }}
            QWidget#chatMainPane, QScrollArea#chatScrollArea, QWidget#chatCanvasHost,
            QWidget#messagesColumn {{
                background-color: {pal["bg_base"]};
                border: none;
            }}
            QFrame#chatHeaderBar {{
                background-color: {pal["bg_surface"]};
                border-bottom: 1px solid {pal["border"]};
            }}
            QLabel#chatHeaderTitle {{
                color: {pal["text_primary"]};
                font-size: 15px;
                font-weight: 700;
            }}
            QLabel#chatHeaderSubtitle {{
                color: {pal["text_secondary"]};
                font-size: 11.5px;
            }}
            QLabel#headerCaption, QLabel#metaCaption {{
                color: {pal["text_muted"]};
                font-size: 11px;
                font-weight: 600;
            }}
            QComboBox#headerCombo, QComboBox#metaCombo {{
                background-color: {pal["bg_elevated"]};
                color: {pal["text_primary"]};
                border: 1px solid {pal["border"]};
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 500;
            }}
            QComboBox#headerCombo:hover, QComboBox#metaCombo:hover {{
                border-color: {pal["accent"]};
            }}
            QCheckBox#continuePill {{
                background-color: {pal["bg_elevated"]};
                color: {pal["text_secondary"]};
                border: 1px solid {pal["border"]};
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 500;
            }}
            QCheckBox#continuePill:checked {{
                background-color: {pal["accent_soft"]};
                color: {pal["accent"]};
                border-color: {pal["accent"]};
            }}
            QPushButton#headerActionBtn {{
                background-color: {pal["bg_elevated"]};
                color: {pal["text_primary"]};
                border: 1px solid {pal["border"]};
                border-radius: 8px;
                padding: 5px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#headerActionBtn:hover {{
                background-color: {pal["bg_hover"]};
                border-color: {pal["accent"]};
            }}
            QPushButton#filterPill {{
                background-color: transparent;
                color: {pal["text_secondary"]};
                border: 1px solid {pal["border"]};
                border-radius: 12px;
                padding: 3px 10px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#filterPill:hover {{
                background-color: {pal["bg_hover"]};
                color: {pal["text_primary"]};
            }}
            QPushButton#filterPill:checked {{
                background-color: {pal["accent_soft"]};
                color: {pal["accent"]};
                border-color: {pal["accent"]};
            }}
            QFrame#chatComposerShell {{
                background-color: {pal["bg_base"]};
                border-top: 1px solid {pal["border"]};
            }}
            QFrame#composerBox {{
                background-color: {pal["bg_surface"]};
                border: 1.5px solid {pal["border_strong"]};
                border-radius: 16px;
            }}
            QTextEdit#composerTextEdit {{
                background-color: transparent;
                color: {pal["text_primary"]};
                border: none;
                font-size: 13.5px;
                padding: 4px 2px;
            }}
            QPushButton#sendPillBtn {{
                background-color: {pal["accent"]};
                color: {"#ffffff" if self._theme == "light" else "#082f49"};
                border: none;
                border-radius: 18px;
                padding: 0 16px;
                font-size: 12.5px;
                font-weight: 700;
            }}
            QPushButton#sendPillBtn:hover {{
                background-color: {pal["accent_hover"]};
            }}
            QFrame#thinkingBanner {{
                background-color: {pal["accent_soft"]};
                border: 1px solid {pal["accent"]};
                border-radius: 10px;
            }}
            QLabel#thinkingLabel {{
                color: {pal["text_primary"]};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#stopThinkingBtn {{
                background-color: {pal["danger_soft"]};
                color: {pal["danger"]};
                border: 1px solid {pal["danger"]};
                border-radius: 13px;
                padding: 2px 12px;
                font-size: 11px;
                font-weight: 700;
            }}
            QPushButton#stopThinkingBtn:hover {{
                background-color: {pal["danger"]};
                color: #ffffff;
            }}
            QFrame#replyBanner {{
                background-color: {pal["bg_elevated"]};
                border: 1px solid {pal["border_strong"]};
                border-radius: 9px;
            }}
            QLabel#replyLabel {{
                color: {pal["text_secondary"]};
                font-size: 11.5px;
            }}
            QToolButton#clearReplyBtn {{
                background-color: transparent;
                color: {pal["text_muted"]};
                border: none;
                font-size: 15px;
                font-weight: 700;
            }}
            QToolButton#clearReplyBtn:hover {{
                color: {pal["text_primary"]};
            }}
            QLabel#composerHint {{
                color: {pal["text_muted"]};
                font-size: 10.5px;
            }}
            """
        )

        # Propagate theme to dynamic child widgets
        _, _, header_color = _channel_meta(self._current_channel)
        self._header_dot.setStyleSheet(f"color: {header_color}; font-size: 12px;")
        self._thinking_dot.setStyleSheet(f"color: {pal['accent']}; font-size: 12px;")

        for btn in self._channel_buttons.values():
            btn.apply_theme(self._theme)
        self._empty_card.apply_theme(self._theme)
        for card in self._message_cards:
            card.apply_theme(self._theme)
        self._messages_layout.activate()
        self._messages_column.updateGeometry()

        # Refresh worker status dot color under new palette
        if self.worker_status_label.text().startswith("Busy"):
            self._ws_dot.setStyleSheet(f"color: {pal['warning']}; font-size: 10px;")
        else:
            self._ws_dot.setStyleSheet(f"color: {pal['success']}; font-size: 10px;")

    # -- Internal Slots & Helpers --------------------------------------------

    def _apply_channel_ui(self, channel_id: str) -> None:
        is_ai = channel_id == AI_CHANNEL_ID
        title, subtitle, accent = _channel_meta(channel_id)
        self.header_title.setText(title)
        self.header_subtitle.setText(subtitle)
        self._header_dot.setStyleSheet(f"color: {accent}; font-size: 12px;")

        self._ai_controls.setVisible(is_ai)
        self._team_controls.setVisible(not is_ai)
        self._team_meta_bar.setVisible(not is_ai)
        self.composer.setPlaceholderText(
            "Message AI Commander…" if is_ai else f"Post to {title}… (use @ to mention)"
        )

        if not is_ai:
            role_target = channel_id.lstrip("@")
            if role_target in WORKER_ROLES:
                self.recipient_combo.setCurrentText(role_target)
            elif channel_id in SQUAD_CHANNEL_TITLES or channel_id == ALL_CHANNEL_ID:
                self.recipient_combo.setCurrentText("all")

        for cid, btn in self._channel_buttons.items():
            btn.set_active(cid == channel_id)

        self._empty_card.set_mode(channel_id)
        self._refresh_empty_state()
        self._apply_message_filters()

    def _toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        self.sidebar.setVisible(not self._sidebar_collapsed)
        self._expand_btn.setVisible(self._sidebar_collapsed)

    def _filter_sidebar_channels(self, text: str) -> None:
        for btn in self._channel_buttons.values():
            btn.setVisible(btn.matches_filter(text))

    def _update_effort_tooltip(self, effort: str) -> None:
        self.effort_combo.setToolTip(EFFORT_HINTS.get(effort, ""))

    def _set_type_filter(self, msg_type: str) -> None:
        self._active_type_filter = msg_type
        for key, pill in self._filter_buttons.items():
            pill.setChecked(key == msg_type)
        self._apply_message_filters()

    def _apply_message_filters(self) -> None:
        is_ai = self._current_channel == AI_CHANNEL_ID
        active_type = "all" if is_ai else self._active_type_filter
        query = "" if is_ai else self.team_search_edit.text()
        for card in self._message_cards:
            card.setVisible(card.matches_filter(active_type, query))

    def _clear_message_cards(self) -> None:
        for card in self._message_cards:
            self._messages_layout.removeWidget(card)
            card.hide()
            card.setParent(None)
            card.deleteLater()
        self._message_cards.clear()

    def _insert_message_card(
        self,
        message: ChatMessage,
        streaming: bool = False,
    ) -> _MessageCard:
        show_reply = self._current_channel != AI_CHANNEL_ID
        card = _MessageCard(
            message,
            theme=self._theme,
            streaming=streaming,
            show_reply=show_reply,
            parent=self._messages_column,
        )
        card.reply_requested.connect(self._on_reply_requested)
        card.file_link_clicked.connect(self.file_link_clicked.emit)
        # Insert just before the trailing stretch item.
        insert_pos = max(0, self._messages_layout.count() - 1)
        self._messages_layout.insertWidget(insert_pos, card)
        self._message_cards.append(card)
        return card

    def _refresh_empty_state(self) -> None:
        self._empty_card.setVisible(len(self._message_cards) == 0)

    def _on_new_chat(self) -> None:
        self.continue_checkbox.setChecked(False)
        self._clear_reply()
        self.set_messages([])

    def _on_quick_prompt_clicked(self, prompt: str) -> None:
        self.composer.setPlainText(prompt)
        self.composer.setFocus()
        cursor = self.composer.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.composer.setTextCursor(cursor)

    def _on_reply_requested(self, message: ChatMessage) -> None:
        self._reply_parent = message
        snippet = (message.content or "").replace("\n", " ").strip()
        if len(snippet) > 70:
            snippet = snippet[:67] + "…"
        self.reply_label.setText(f"Replying to #{message.id} · @{message.sender}: {snippet}")
        self._reply_banner.setVisible(True)
        self.composer.setFocus()

    def _clear_reply(self) -> None:
        self._reply_parent = None
        self._reply_banner.setVisible(False)
        self.reply_label.setText("")

    def _on_send_clicked(self) -> None:
        content = self.composer.toPlainText().strip()
        if not content:
            return
        self.composer.completer().popup().hide()
        self.composer.clear()
        if self._current_channel == AI_CHANNEL_ID:
            model = self.model_combo.currentText().strip()
            effort = self.effort_combo.currentText().strip() or "High"
            cont = self.continue_checkbox.isChecked()
            self.send_ai_requested.emit(content, model, effort, cont)
        else:
            sender = self.sender_combo.currentText().strip() or "admin"
            recipient = self.recipient_combo.currentText().strip() or "all"
            msg_type = self.msg_type_combo.currentText().strip() or "chat"
            parent_id = self._reply_parent.id if self._reply_parent is not None else None
            self._clear_reply()
            self.send_team_requested.emit(
                sender,
                recipient,
                self._current_channel,
                msg_type,
                content,
                parent_id,
            )

    def _tick_thinking(self) -> None:
        if not self._thinking_active:
            self._thinking_timer.stop()
            return
        self._thinking_dots = (self._thinking_dots + 1) % 4
        dots = "." * self._thinking_dots
        self.thinking_label.setText(f"{self._thinking_base_label}{dots}")

    def _is_near_bottom(self) -> bool:
        bar = self.scroll_area.verticalScrollBar()
        return bar.maximum() - bar.value() <= 120

    def _scroll_to_bottom(self, force: bool = False) -> None:
        def _do_scroll() -> None:
            bar = self.scroll_area.verticalScrollBar()
            if force or (bar.maximum() - bar.value() <= 200):
                bar.setValue(bar.maximum())

        QTimer.singleShot(0, _do_scroll)

    def message_cards(self) -> list[_MessageCard]:
        """Return currently mounted message card widgets (helper for tests/QA)."""
        return list(self._message_cards)
