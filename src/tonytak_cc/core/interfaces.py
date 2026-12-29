"""Shared data contracts, constants, protocols, and security helpers (stdlib only).

All parallel modules (Core, Comms/Orchestrator, UI Views, Chat View) depend on this
module so there are zero cross-module races or circular imports.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

# ---------------------------------------------------------------------------
# Squad & role topology
# ---------------------------------------------------------------------------

SQUADS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Supreme Commander", ("altoy",)),
    ("Squad 1: Architecture & Docs", ("architect", "docs", "worker_1")),
    ("Squad 2: Engineering & Build", ("frontend", "worker_2", "worker_3", "worker_7")),
    ("Squad 3: Media & QA", ("media_qa", "worker_9", "worker_10")),
)
OTHER_SQUAD_NAME = "Other / System"

PRIMARY_ROLES: tuple[str, ...] = tuple(role for _, roles in SQUADS for role in roles)
WORKER_ROLES: tuple[str, ...] = tuple(
    role for squad_name, roles in SQUADS if squad_name != "Supreme Commander" for role in roles
)
ROLE_TO_SQUAD: dict[str, str] = {
    role: squad_name for squad_name, roles in SQUADS for role in roles
}

SQUAD_CHANNELS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("squad_1", "Squad 1 · Arch & Docs", ("architect", "docs", "worker_1")),
    ("squad_2", "Squad 2 · Engineering", ("frontend", "worker_2", "worker_3", "worker_7")),
    ("squad_3", "Squad 3 · Media & QA", ("media_qa", "worker_9", "worker_10")),
)

KNOWN_SENDERS: tuple[str, ...] = (
    "admin",
    "owner",
    "user",
    "system",
    "architect",
    "server",
    "frontend",
    "media_qa",
    "docs",
    *(f"worker_{i}" for i in range(1, 13)),
)
OUTGOING_SENDERS: frozenset[str] = frozenset({"admin", "altoy", "owner", "user"})

# ---------------------------------------------------------------------------
# Model catalog & Thinking / Reasoning levels
# ---------------------------------------------------------------------------

ALLOWED_EFFORTS: tuple[str, ...] = ("Low", "Medium", "High", "XHigh")
VALID_CONF_EFFORTS: tuple[str, ...] = ("", "Low", "Medium", "High", "XHigh")

EFFORT_HINTS: dict[str, str] = {
    "Low": "Fastest response, minimal reasoning tokens",
    "Medium": "Balanced speed and reasoning depth",
    "High": "Deep reasoning for complex engineering tasks",
    "XHigh": "Maximum thinking budget (slowest, highest accuracy)",
}

# Canonical base model families shown in UI; locked vs available determined per account.
CANONICAL_MODELS: tuple[str, ...] = (
    "Gemini Neon",
    "Gemini Carbon",
    "Gemini Hydrogen",
    "Gemini Helium",
    "Orchestrator (Neon)",
    "Orchestrator (Carbon)",
    "Claude Sonnet 5.5",
    "Claude Opus 5.5",
)

# Models generally available on Free / Google AI Plus vs requiring Paid Pro / Ultra.
FREE_TIER_BASE_MODELS: frozenset[str] = frozenset(
    {
        "Gemini Hydrogen",
        "Gemini Helium",
    }
)
PAID_ONLY_BASE_MODELS: frozenset[str] = frozenset(
    {
        "Gemini Neon",
        "Gemini Carbon",
        "Orchestrator (Neon)",
        "Orchestrator (Carbon)",
        "Claude Sonnet 5.5",
        "Claude Opus 5.5",
    }
)

# ---------------------------------------------------------------------------
# Message types & live account states
# ---------------------------------------------------------------------------

MessageType = Literal["chat", "task", "handoff", "bug_report", "status"]
MESSAGE_TYPES: tuple[str, ...] = ("chat", "task", "handoff", "bug_report", "status")

AccountState = Literal[
    "active",
    "needs_verification",
    "not_signed_in",
    "unlinked_chrome",
    "error",
    "not_checked",
]

ACCOUNT_STATE_LABELS: dict[str, str] = {
    "active": "Connected (Active)",
    "needs_verification": "Needs Verification",
    "not_signed_in": "Not Signed In",
    "unlinked_chrome": "Unlinked Chrome Account",
    "error": "Error",
    "not_checked": "Not Checked",
}

# ---------------------------------------------------------------------------
# Theme palette tokens (Dark & Light) shared across all UI components
# ---------------------------------------------------------------------------

DARK_PALETTE: dict[str, str] = {
    "bg_base": "#0b1120",
    "bg_surface": "#111827",
    "bg_elevated": "#1e293b",
    "bg_hover": "#263348",
    "border": "#283548",
    "border_strong": "#3b4d68",
    "text_primary": "#f1f5f9",
    "text_secondary": "#94a3b8",
    "text_muted": "#64748b",
    "accent": "#38bdf8",
    "accent_hover": "#0ea5e9",
    "accent_soft": "#0c2d48",
    "success": "#10b981",
    "success_soft": "#064e3b",
    "warning": "#f59e0b",
    "warning_soft": "#451a03",
    "danger": "#ef4444",
    "danger_soft": "#450a0a",
    "purple": "#a78bfa",
    "purple_soft": "#2e1065",
    "code_bg": "#060b14",
}

LIGHT_PALETTE: dict[str, str] = {
    "bg_base": "#f8fafc",
    "bg_surface": "#ffffff",
    "bg_elevated": "#f1f5f9",
    "bg_hover": "#e2e8f0",
    "border": "#cbd5e1",
    "border_strong": "#94a3b8",
    "text_primary": "#0f172a",
    "text_secondary": "#475569",
    "text_muted": "#64748b",
    "accent": "#0284c7",
    "accent_hover": "#0369a1",
    "accent_soft": "#e0f2fe",
    "success": "#059669",
    "success_soft": "#d1fae5",
    "warning": "#d97706",
    "warning_soft": "#fef3c7",
    "danger": "#dc2626",
    "danger_soft": "#fee2e2",
    "purple": "#7c3aed",
    "purple_soft": "#ede9fe",
    "code_bg": "#0f172a",
}

ROLE_COLORS: dict[str, str] = {
    "admin": "#10b981",
    "altoy": "#10b981",
    "owner": "#10b981",
    "user": "#10b981",
    "architect": "#38bdf8",
    "docs": "#60a5fa",
    "worker_1": "#22d3ee",
    "frontend": "#a78bfa",
    "worker_2": "#c084fc",
    "worker_3": "#818cf8",
    "worker_7": "#e879f9",
    "media_qa": "#fbbf24",
    "worker_9": "#f59e0b",
    "worker_10": "#fb923c",
    "server": "#f472b6",
    "system": "#94a3b8",
}

# ---------------------------------------------------------------------------
# Security redaction (NEVER expose raw OAuth tokens anywhere)
# ---------------------------------------------------------------------------

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ya29\.[A-Za-z0-9._-]+"),
    re.compile(r"1//[A-Za-z0-9._-]+"),
    re.compile(r"(?i)(access_token|refresh_token|id_token|client_secret|authorization)\s*[:=]\s*['\"]?([^\s'\",}]+)"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
)


def redact_secrets(text: str) -> str:
    """Redact OAuth tokens, JWTs, and API keys from any log, UI, or error string."""
    if not text:
        return ""
    out = text
    out = _SECRET_PATTERNS[0].sub("[REDACTED_OAUTH_TOKEN]", out)
    out = _SECRET_PATTERNS[1].sub("[REDACTED_REFRESH_TOKEN]", out)
    out = _SECRET_PATTERNS[2].sub(r"\1=[REDACTED]", out)
    out = _SECRET_PATTERNS[3].sub("[REDACTED_JWT]", out)
    out = _SECRET_PATTERNS[4].sub("[REDACTED_API_KEY]", out)
    return out


_EFFORT_SUFFIX_RE = re.compile(r"\s+\((Low|Medium|High|XHigh|Max)\)\s*$", re.IGNORECASE)
_PCT_DIGITS_RE = re.compile(r"(\d+)")
_VERIFY_URL_RE = re.compile(r"https://accounts\.google\.com/v3/signin/continue[^\s)'\"<>]+")

# Known per-model effort variants supported by `agy --model "<Model> (<Effort>)"`.
# Empty tuple means the model accepts NO effort suffix and NO `--effort` flag.
MODEL_EFFORT_SUPPORT: dict[str, tuple[str, ...]] = {
    "orchestrator (neon)": (),
    "orchestrator (carbon)": (),
    "gemini neon": ("Low", "Medium", "High", "XHigh"),
    "gemini helium": ("Low", "Medium", "High", "XHigh"),
    "gemini hydrogen": ("Low", "Medium", "High", "XHigh"),
    "gemini carbon": ("Low", "Medium", "High"),
    "claude opus 5.5": ("Low", "Medium", "High"),
    "claude sonnet 5.5": ("Low", "Medium", "High"),
}
_EFFORT_CANONICAL: dict[str, str] = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "XHigh",
    "max": "XHigh",
    "none": "",
    "": "",
}


def get_squad_for_role(role: str) -> str:
    """Return display squad name for a role."""
    return ROLE_TO_SQUAD.get(role.strip(), OTHER_SQUAD_NAME)


def strip_effort_suffix(label: str) -> str:
    """Remove trailing '(Low|Medium|High|XHigh)' suffix from a model label."""
    return _EFFORT_SUFFIX_RE.sub("", (label or "").strip()).strip()


def normalize_effort(effort: str) -> str:
    """Normalize an effort string to Low/Medium/High/XHigh or empty string."""
    clean = (effort or "").strip()
    if not clean:
        return ""
    return _EFFORT_CANONICAL.get(clean.lower(), clean)


def _pick_supported_effort(desired: str, supported: tuple[str, ...]) -> str:
    if not supported:
        return ""
    if desired and desired in supported:
        return desired
    # Clamp XHigh -> High -> Medium -> Low gracefully
    for fallback in ("High", "Medium", "Low", "XHigh"):
        if fallback in supported:
            return fallback
    return supported[0]


def resolve_agy_model_arg(
    model: str,
    effort: str = "",
    available_models: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Resolve (cli_model_arg, effective_effort) compatible with `agy --model`.

    The `agy` CLI encodes thinking effort inside the model display label
    (e.g. ``Gemini Helium (High)``) and rejects separate ``--effort`` flags
    on current models, including effort-less models such as
    ``Orchestrator (Neon)`` and ``Orchestrator (Carbon)``.
    """
    clean_model = (model or "").strip()
    clean_effort = normalize_effort(effort)
    if not clean_model:
        return "", ""

    exact_by_low: dict[str, str] = {}
    variants_by_base: dict[str, dict[str, str]] = {}
    bare_by_base: dict[str, str] = {}

    for item in available_models or ():
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        mid = str(item.get("id") or "").strip()
        target = label or mid
        if not target:
            continue
        if label:
            exact_by_low[label.lower()] = label
        if mid:
            exact_by_low[mid.lower()] = label or mid

        eff_match = _EFFORT_SUFFIX_RE.search(target)
        if eff_match:
            eff_name = normalize_effort(eff_match.group(1))
            base = strip_effort_suffix(target).lower()
            if base and eff_name:
                variants_by_base.setdefault(base, {})[eff_name] = target
        else:
            bare_by_base[target.lower()] = target

    # 1. Exact match against discovered catalog (label or id)
    if clean_model.lower() in exact_by_low:
        exact_label = exact_by_low[clean_model.lower()]
        eff_match = _EFFORT_SUFFIX_RE.search(exact_label)
        if eff_match:
            return exact_label, normalize_effort(eff_match.group(1))
        return exact_label, ""

    # 2. Caller already passed a model with trailing '(Low|Medium|High|XHigh)'
    embedded = _EFFORT_SUFFIX_RE.search(clean_model)
    if embedded:
        base_name = strip_effort_suffix(clean_model)
        desired = normalize_effort(embedded.group(1))
    else:
        # Non-effort parenthesized models such as 'Orchestrator (Neon)'
        if "(" in clean_model and ")" in clean_model:
            return clean_model, ""
        base_name = clean_model
        desired = clean_effort

    base_low = base_name.lower()
    if base_low in variants_by_base:
        vmap = variants_by_base[base_low]
        supported = tuple(e for e in ALLOWED_EFFORTS if e in vmap)
        chosen = _pick_supported_effort(desired or "High", supported)
        if chosen and chosen in vmap:
            return vmap[chosen], chosen
    if base_low in bare_by_base:
        return bare_by_base[base_low], ""

    # 3. Fallback static catalog rules when report hasn't been fetched yet
    if base_low in MODEL_EFFORT_SUPPORT:
        supported = MODEL_EFFORT_SUPPORT[base_low]
        if not supported:
            return base_name, ""
        chosen = _pick_supported_effort(desired or "High", supported)
        return (f"{base_name} ({chosen})", chosen) if chosen else (base_name, "")

    if desired:
        return f"{base_name} ({desired})", desired
    return base_name, ""


def extract_verification_url(text: str) -> str:
    """Extract a Google account verification URL if present in CLI output."""
    match = _VERIFY_URL_RE.search(text or "")
    return match.group(0) if match else ""


# ---------------------------------------------------------------------------
# Core Data Models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QuotaSlot:
    """Normalized quota slot for UI progress bars and reset labels."""

    available: bool = False
    disabled: bool = False
    percent: int = 0
    text: str = "N/A"
    reset: str = ""
    reset_short: str = ""
    remaining_exact: float | None = None
    used_percent: float | None = None

    @classmethod
    def from_raw(cls, slot: dict[str, Any] | None) -> QuotaSlot:
        """Build a QuotaSlot from raw report dictionary data."""
        if not isinstance(slot, dict):
            return cls()
        raw_pct = str(slot.get("pct") or "").strip()
        reset = str(slot.get("reset") or "").strip()
        reset_short = _format_reset_short(reset)
        if raw_pct.lower() == "disabled" or slot.get("disabled") is True:
            return cls(
                available=False,
                disabled=True,
                percent=0,
                text="disabled",
                reset=reset,
                reset_short=reset_short,
            )

        exact: float | None = None
        raw_exact = slot.get("remaining_exact")
        if raw_exact is None and isinstance(slot.get("remaining_fraction"), (int, float)):
            raw_exact = float(slot["remaining_fraction"]) * 100.0
        if isinstance(raw_exact, (int, float)) and not isinstance(raw_exact, bool):
            exact = round(max(0.0, min(100.0, float(raw_exact))), 1)

        match = _PCT_DIGITS_RE.search(raw_pct)
        if exact is not None:
            pct_int = max(0, min(100, int(round(exact))))
            used_pct = round(max(0.0, min(100.0, 100.0 - exact)), 1)
            return cls(
                available=True,
                disabled=False,
                percent=pct_int,
                text=f"{pct_int}%",
                reset=reset,
                reset_short=reset_short,
                remaining_exact=exact,
                used_percent=used_pct,
            )

        if not match:
            return cls(
                available=False,
                disabled=False,
                percent=0,
                text=raw_pct or "?",
                reset=reset,
                reset_short=reset_short,
            )
        pct_int = max(0, min(100, int(match.group(1))))
        return cls(
            available=True,
            disabled=False,
            percent=pct_int,
            text=f"{pct_int}%",
            reset=reset,
            reset_short=reset_short,
            remaining_exact=float(pct_int),
            used_percent=float(100 - pct_int),
        )


def _format_reset_short(reset: str) -> str:
    if not reset:
        return ""
    if "T" in reset and len(reset) >= 16:
        date_part, time_part = reset.split("T", 1)
        mmdd = date_part[5:10] if len(date_part) >= 10 else date_part
        hhmm = time_part[:5]
        suffix = "Z" if reset.endswith("Z") else ""
        return f"{mmdd} {hhmm}{suffix}"
    return reset


@dataclass
class ChromeProfile:
    """Discovered local Google Chrome profile from `Local State`."""

    profile_dir: str
    display_name: str
    email: str = ""
    gaia_name: str = ""
    ai_subscription_tier: str = ""
    chrome_config_dir: str = ""
    linked_role: str = ""
    state: str = "unlinked_chrome"

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_dir": self.profile_dir,
            "display_name": self.display_name,
            "email": self.email,
            "gaia_name": self.gaia_name,
            "ai_subscription_tier": self.ai_subscription_tier,
            "chrome_config_dir": self.chrome_config_dir,
            "linked_role": self.linked_role,
            "state": self.state,
        }


@dataclass
class ModelOption:
    """A model option paired with whether it is available or locked for an account."""

    name: str
    available: bool = True
    locked: bool = False
    reason: str = ""
    efforts: tuple[str, ...] = ALLOWED_EFFORTS

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "locked": self.locked,
            "reason": self.reason,
            "efforts": list(self.efforts),
        }


@dataclass
class AccountRecord:
    """Unified normalized record for an Antigravity profile / squad role."""

    role: str
    squad: str = ""
    profile_dir: str = ""
    email: str = ""
    status: str = "not checked"
    state: str = "not_checked"
    tier: str = "Not Checked"
    tier_reason: str = ""
    model_families: list[str] = field(default_factory=list)
    model_count: int = 0
    models: list[dict[str, str]] = field(default_factory=list)
    gemini_weekly: QuotaSlot = field(default_factory=QuotaSlot)
    gemini_5h: QuotaSlot = field(default_factory=QuotaSlot)
    claude_weekly: QuotaSlot = field(default_factory=QuotaSlot)
    claude_5h: QuotaSlot = field(default_factory=QuotaSlot)
    has_5h_limit: bool = False
    has_claude_section: bool = False
    shared_email_with: str | None = None
    models_error: str = ""
    usage_error: str = ""
    error: str = ""
    verification_url: str = ""
    chrome_profile_dir: str = ""
    checked_at: int = 0
    placeholder: bool = False
    ok: bool = True

    def __post_init__(self) -> None:
        if not self.squad:
            self.squad = get_squad_for_role(self.role)

    def available_base_models(self) -> list[str]:
        """Return deduplicated base model names unlocked on this account."""
        seen: set[str] = set()
        out: list[str] = []
        for item in self.models:
            label = item.get("label") or item.get("id") or "" if isinstance(item, dict) else str(item)
            base = strip_effort_suffix(label)
            if base and base not in seen:
                seen.add(base)
                out.append(base)
        return out

    def model_options(self, current_model: str = "") -> list[ModelOption]:
        """Build ModelOption list marking Available vs Locked (Requires Pro/Ultra)."""
        available_names = set(self.available_base_models())
        tier_low = (self.tier or "").lower()
        is_paid = ("paid" in tier_low) or ("pro" in tier_low) or ("ultra" in tier_low)
        has_report_models = bool(available_names)

        ordered_names: list[str] = []
        seen: set[str] = set()
        for name in CANONICAL_MODELS:
            if name not in seen:
                seen.add(name)
                ordered_names.append(name)
        for name in sorted(available_names):
            if name not in seen:
                seen.add(name)
                ordered_names.append(name)
        if current_model and current_model.strip() and current_model.strip() not in seen:
            ordered_names.append(current_model.strip())

        options: list[ModelOption] = []
        for name in ordered_names:
            if has_report_models:
                unlocked = name in available_names
                reason = "" if unlocked else "Locked (Requires Pro/Ultra)"
            else:
                if is_paid or name in FREE_TIER_BASE_MODELS or name not in PAID_ONLY_BASE_MODELS:
                    unlocked = True
                    reason = ""
                else:
                    unlocked = False
                    reason = "Locked (Requires Pro/Ultra)"
            options.append(
                ModelOption(
                    name=name,
                    available=unlocked,
                    locked=not unlocked,
                    reason=reason,
                )
            )
        return options

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary compatible with legacy views and JSON serialization."""
        def _slot_dict(slot: QuotaSlot) -> dict[str, Any] | None:
            if not (slot.available or slot.disabled):
                return None
            out: dict[str, Any] = {
                "pct": slot.text,
                "reset": slot.reset,
            }
            if slot.available:
                out["percent"] = slot.percent
                if slot.remaining_exact is not None:
                    out["remaining_exact"] = slot.remaining_exact
                if slot.used_percent is not None:
                    out["used_pct"] = slot.used_percent
            else:
                out["disabled"] = True
            return out

        return {
            "ok": self.ok,
            "role": self.role,
            "squad": self.squad,
            "profile_dir": self.profile_dir,
            "email": self.email,
            "status": self.status,
            "state": self.state,
            "tier": self.tier,
            "tier_reason": redact_secrets(self.tier_reason),
            "model_families": list(self.model_families),
            "model_count": self.model_count,
            "models": list(self.models),
            "usage": {
                "gemini_weekly": _slot_dict(self.gemini_weekly),
                "gemini_5h": _slot_dict(self.gemini_5h),
                "claude_weekly": _slot_dict(self.claude_weekly),
                "claude_5h": _slot_dict(self.claude_5h),
                "has_5h_limit": self.has_5h_limit,
                "has_claude_section": self.has_claude_section,
            },
            "shared_email_with": self.shared_email_with,
            "models_error": redact_secrets(self.models_error),
            "usage_error": redact_secrets(self.usage_error),
            "error": redact_secrets(self.error),
            "verification_url": self.verification_url,
            "chrome_profile_dir": self.chrome_profile_dir,
            "checked_at": self.checked_at,
            "placeholder": self.placeholder,
        }


@dataclass
class ModelAssignment:
    """Per-role model + thinking/reasoning effort setting persisted in models.conf."""

    role: str
    model: str
    effort: str = "High"

    @property
    def raw(self) -> str:
        return f"{self.model}|{self.effort}" if self.effort else self.model

    def cli_model_arg(self) -> str:
        """Build the display string passed to `agy --model` (e.g. 'Gemini Helium (High)')."""
        if self.effort and "(" not in self.model:
            return f"{self.model} ({self.effort})"
        return self.model

    def cli_effort_arg(self) -> str:
        """Build lowercase value for `agy --effort`."""
        return (self.effort or "high").strip().lower()


@dataclass
class ChatMessage:
    """Structured message stored on the SQLite WAL event bus."""

    id: int = 0
    ts: str = ""
    epoch: float = 0.0
    sender: str = "admin"
    recipient: str = "all"
    channel: str = "all"
    msg_type: str = "chat"
    content: str = ""
    parent_id: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    source: str = "bus"  # "bus" | "legacy_log" | "ai_commander"
    role_color: str = ""
    squad_label: str = ""
    is_outgoing: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ts": self.ts,
            "epoch": self.epoch,
            "sender": self.sender,
            "recipient": self.recipient,
            "channel": self.channel,
            "msg_type": self.msg_type,
            "content": self.content,
            "parent_id": self.parent_id,
            "metadata": dict(self.metadata),
            "source": self.source,
            "role_color": self.role_color,
            "squad_label": self.squad_label,
            "is_outgoing": self.is_outgoing,
        }


@dataclass
class WorkerStatus:
    """Non-destructive snapshot of the active worker lock and metadata."""

    busy: bool = False
    role: str = ""
    model: str = ""
    working_dir: str = ""
    started_at: str = ""
    started_epoch: float = 0.0
    pid: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


def default_chrome_config_dir() -> Path:
    """Return the default Google Chrome user data directory on Linux, Windows, or macOS."""
    if sys.platform.startswith("win"):
        local_app = (os.environ.get("LOCALAPPDATA") or "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / "Google" / "Chrome" / "User Data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    raw = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return candidate / "google-chrome"
    return Path.home() / ".config" / "google-chrome"


def _default_temp_dir() -> Path:
    return Path(tempfile.gettempdir())


@dataclass
class AppSettings:
    """Portable XDG-stored user configuration (zero hardcoded user paths)."""

    profiles_dir: Path = field(default_factory=lambda: Path.home() / ".agy-profiles")
    agy_bin: str = ""
    chrome_config_dir: Path = field(default_factory=default_chrome_config_dir)
    chrome_bin: str = ""
    group_bin: str = ""
    config_dir: Path = field(default_factory=lambda: Path.home() / ".config" / "tonytak-control-center")
    data_dir: Path = field(default_factory=lambda: Path.home() / ".local" / "share" / "tonytak-control-center")
    theme: str = "dark"
    poll_interval_ms: int = 2500
    default_chat_sender: str = "admin"
    default_ai_model: str = "Gemini Hydrogen"
    default_ai_effort: str = "High"
    worker_lock_path: Path = field(default_factory=lambda: _default_temp_dir() / "agy_team_worker.lock")
    worker_meta_path: Path = field(default_factory=lambda: _default_temp_dir() / "agy_team_worker.meta")
    models_lock_path: Path = field(default_factory=lambda: _default_temp_dir() / "agy_models_conf.lock")
    group_lock_path: Path = field(default_factory=lambda: _default_temp_dir() / "agy_group_chat.lock")
    role_chrome_map: dict[str, str] = field(default_factory=dict)

    @property
    def accounts_report_path(self) -> Path:
        return self.profiles_dir / "accounts_report.json"

    @property
    def models_conf_path(self) -> Path:
        return self.profiles_dir / "models.conf"

    @property
    def group_chat_log_path(self) -> Path:
        return self.profiles_dir / "group_chat.log"

    @property
    def check_accounts_script_path(self) -> Path:
        return self.profiles_dir / "check-accounts.py"

    @property
    def chat_db_path(self) -> Path:
        return self.data_dir / "team_bus.db"

    @property
    def settings_file_path(self) -> Path:
        return self.config_dir / "settings.json"
