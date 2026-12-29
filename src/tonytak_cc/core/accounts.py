"""Account discovery, safe email extraction, state classification, KPIs, and runner."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tonytak_cc.core.config import detect_agy_bin
from tonytak_cc.core.interfaces import (
    PRIMARY_ROLES,
    AccountRecord,
    ChromeProfile,
    QuotaSlot,
    extract_verification_url,
    get_squad_for_role,
    redact_secrets,
)

_ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_WORKER_DIR_RE = re.compile(r"^worker_(\d+)$")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_MODEL_LINE_RE = re.compile(r"^([a-z0-9][a-z0-9._-]+)(?:\t+|\s{2,})(.+?)\s*$")
_PCT_RE = re.compile(r"(\d+%)")
_RESET_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?Z?)")

_BAD_EMAIL_SUFFIXES = (
    ".js",
    ".py",
    ".json",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".md",
    ".sh",
    ".css",
    ".html",
    ".wasm",
    ".map",
)
_IGNORED_PROFILE_DIRS = frozenset(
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

_FAMILY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Gemini Neon", ("neon",)),
    ("Gemini Carbon", ("carbon",)),
    ("Gemini Helium", ("helium",)),
    ("Gemini Hydrogen", ("hydrogen",)),
    ("Orchestrator", ("orchestrator",)),
    ("Claude", ("claude", "sonnet", "opus", "haiku")),
    ("GPT", ("gpt", "openai", "o1-", "o3-")),
)
_PREMIUM_FAMILIES = ("Gemini Neon", "Gemini Carbon", "Orchestrator", "Claude", "GPT")

_VERIFY_KEYWORDS = (
    "account verification",
    "verify your account",
    "eligibility check",
    "not eligible",
    "v3/signin/continue",
)
_SIGNIN_KEYWORDS = (
    "please sign in",
    "unauthenticated",
    "not signed in",
    "authentication timed out",
    "login required",
)
_TOKEN_CANDIDATES = (
    Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token-unified",
    Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token",
)
_EMAIL_CANDIDATES = (
    *_TOKEN_CANDIDATES,
    Path(".config") / "Antigravity" / "app_storage.json",
)


def is_valid_email(value: str) -> bool:
    """Validate that a candidate string is an email address and never a token."""
    clean = (value or "").strip()
    if not clean or len(clean) > 254 or "@" not in clean:
        return False
    low = clean.lower()
    if low.startswith(("ya29.", "1//", "eyj", "sk-")):
        return False
    if low.endswith(_BAD_EMAIL_SUFFIXES):
        return False
    local, domain = low.split("@", 1)
    if not local or not domain or "." not in domain or " " in low or "\n" in low:
        return False
    return bool(_EMAIL_RE.fullmatch(clean))


def _extract_emails_from_text(raw: str) -> list[str]:
    emails: list[str] = []
    seen: set[str] = set()

    def add(addr: str) -> None:
        low = addr.strip().lower()
        if low and low not in seen and is_valid_email(low):
            seen.add(low)
            emails.append(low)

    data: Any = None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = None

    if isinstance(data, dict):
        if isinstance(data.get("email"), str):
            add(data["email"])
        id_tok = data.get("id_token") or data.get("idToken")
        if isinstance(id_tok, str) and id_tok.count(".") == 2:
            b64 = id_tok.split(".")[1]
            b64 += "=" * (-len(b64) % 4)
            try:
                claims = json.loads(base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore"))
                if isinstance(claims, dict) and isinstance(claims.get("email"), str):
                    add(claims["email"])
            except (ValueError, TypeError):
                pass

    if not emails:
        for match in _EMAIL_RE.findall(raw):
            add(match)

    return emails


def extract_profile_email(profile_dir: Path) -> str:
    """Safely extract only the signed-in email address from a profile directory.

    Never returns OAuth access tokens, refresh tokens, or raw JWT strings.
    """
    base = Path(profile_dir)
    if not base.is_dir():
        return ""
    for rel_path in _EMAIL_CANDIDATES:
        fp = base / rel_path
        if not fp.is_file():
            continue
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found = _extract_emails_from_text(raw)
        if found:
            return found[0]
    return ""


def _has_token_file(profile_dir: Path) -> bool:
    for rel_path in _TOKEN_CANDIDATES:
        if (profile_dir / rel_path).is_file():
            return True
    return False


def classify_account_state(raw: dict[str, Any], profile_dir: Path | None = None) -> str:
    """Classify an account payload into one of `ACCOUNT_STATE_LABELS` keys."""
    if not isinstance(raw, dict):
        return "not_checked"

    status = str(raw.get("status") or "").strip().lower()
    explicit_state = str(raw.get("state") or "").strip().lower()
    haystack = " ".join(
        str(raw.get(k) or "")
        for k in ("status", "tier", "tier_reason", "models_error", "usage_error", "error", "verification_url")
    ).lower()

    if raw.get("verification_url") or any(kw in haystack for kw in _VERIFY_KEYWORDS):
        return "needs_verification"
    if status == "blocked" or explicit_state == "needs_verification":
        return "needs_verification"
    if status == "unlinked_chrome" or explicit_state == "unlinked_chrome":
        return "unlinked_chrome"
    if (
        status == "unauthenticated"
        or explicit_state == "not_signed_in"
        or any(kw in haystack for kw in _SIGNIN_KEYWORDS)
    ):
        return "not_signed_in"

    usage_raw = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    has_live_data = bool(raw.get("models")) or bool(usage_raw.get("gemini_weekly"))

    if status == "error" or raw.get("ok") is False or bool(raw.get("error")):
        return "error"

    if profile_dir is not None and not has_live_data and status != "active":
        pdir = Path(profile_dir)
        if pdir.is_dir() and not _has_token_file(pdir):
            return "not_signed_in"

    if raw.get("placeholder") and status in ("", "not checked", "not_checked"):
        return "not_checked"
    if status == "active" or (raw.get("ok") and has_live_data):
        return "active"
    if status in ("", "not checked", "not_checked"):
        return "not_checked"
    return "error"


def strip_ansi_and_spinner(raw: str) -> list[str]:
    """Strip ANSI escape codes and ignore spinner lines."""
    cleaned = _ANSI_RE.sub("", raw or "")
    lines: list[str] = []
    for part in re.split(r"[\r\n]+", cleaned):
        text = part.strip()
        if not text:
            continue
        if "Fetching available models..." in text or "Fetching usage..." in text:
            continue
        lines.append(text)
    return lines


def _detect_auth_or_eligibility_error(lines: list[str]) -> str:
    joined = "\n".join(lines).lower()
    if any(kw in joined for kw in _VERIFY_KEYWORDS):
        for line in lines:
            low = line.lower()
            if "eligib" in low or "verify" in low or "v3/signin/continue" in low:
                return redact_secrets(line)
        return "Eligibility check failed: account verification required."
    if any(kw in joined for kw in _SIGNIN_KEYWORDS):
        for line in lines:
            low = line.lower()
            if "sign in" in low or "authentication" in low or "unauthenticated" in low:
                return redact_secrets(line)
        return "Not signed in or authentication timed out."
    return ""


def _classify_model_families(models: list[dict[str, str]]) -> list[str]:
    found: list[str] = []
    for fam_name, keywords in _FAMILY_RULES:
        for item in models:
            haystack = f"{item['id']} {item['label']}".lower()
            if any(kw in haystack for kw in keywords):
                found.append(fam_name)
                break
    return found


def parse_models_output(raw: str, *, timed_out: bool = False) -> dict[str, Any]:
    """Parse raw output from `agy --no-server models` into structured entries."""
    lines = strip_ansi_and_spinner(raw)
    verify_url = extract_verification_url("\n".join(lines))
    auth_err = _detect_auth_or_eligibility_error(lines)
    models: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    error = auth_err

    for line in lines:
        if "timed out waiting for available models" in line.lower() and not error:
            error = redact_secrets(line)
            timed_out = True
            continue
        match = _MODEL_LINE_RE.match(line)
        if not match:
            continue
        model_id = match.group(1).strip()
        label = match.group(2).strip()
        if model_id.lower() in ("error", "usage", "warning"):
            continue
        if model_id not in seen_ids:
            seen_ids.add(model_id)
            models.append({"id": model_id, "label": label})

    if not error and timed_out and not models:
        error = "Error: timed out waiting for available models"
    elif not error and not models:
        err_lines = [ln for ln in lines if ln.lower().startswith("error:")]
        if err_lines:
            error = redact_secrets(err_lines[0])

    return {
        "ok": bool(models) and not auth_err,
        "models": models,
        "families": _classify_model_families(models),
        "error": redact_secrets(error),
        "verification_url": verify_url,
        "timed_out": timed_out,
    }


def _slot_from_json_bucket(bucket: dict[str, Any]) -> dict[str, Any]:
    """Convert one `agy usage --json` bucket dict into a normalized quota slot dict."""
    reset = str(bucket.get("reset_time") or bucket.get("reset") or "").strip()
    if bucket.get("disabled") is True:
        return {"pct": "disabled", "reset": reset, "disabled": True}
    frac = bucket.get("remaining_fraction")
    if isinstance(frac, (int, float)) and not isinstance(frac, bool):
        exact = round(max(0.0, min(100.0, float(frac) * 100.0)), 1)
        pct_int = max(0, min(100, int(round(exact))))
        return {
            "pct": f"{pct_int}%",
            "percent": pct_int,
            "remaining_exact": exact,
            "used_pct": round(max(0.0, min(100.0, 100.0 - exact)), 1),
            "reset": reset,
        }
    return {"pct": "", "reset": reset}


def _try_parse_usage_json(raw: str) -> dict[str, Any] | None:
    """Parse structured `agy --no-server usage --json` output when present."""
    text = (raw or "").strip()
    if not text:
        return None
    # Locate the first JSON object line or full payload
    parsed: Any = None
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            parsed = None
    if parsed is None:
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    cand = json.loads(s)
                except (ValueError, TypeError):
                    continue
                if isinstance(cand, dict) and ("command" in cand or "groups" in cand or "status" in cand):
                    parsed = cand
                    break
    if not isinstance(parsed, dict):
        return None

    cmd = parsed.get("command") if isinstance(parsed.get("command"), dict) else {}
    data = cmd.get("data") if isinstance(cmd.get("data"), dict) else parsed
    groups = data.get("groups")
    if not isinstance(groups, list) or not groups:
        # Handle error JSON returned by `agy usage --json`
        err_val = parsed.get("error")
        if err_val or str(parsed.get("status") or "").upper() == "ERROR":
            err_str = redact_secrets(str(err_val or parsed.get("response") or "Error fetching usage"))
            verify_url = extract_verification_url(err_str)
            return {
                "ok": False,
                "gemini_weekly": None,
                "gemini_5h": None,
                "claude_weekly": None,
                "claude_5h": None,
                "has_5h_limit": False,
                "has_claude_section": False,
                "error": err_str,
                "verification_url": verify_url,
                "timed_out": False,
                "raw_lines": [],
            }
        return None

    gemini_weekly: dict[str, Any] | None = None
    gemini_5h: dict[str, Any] | None = None
    claude_weekly: dict[str, Any] | None = None
    claude_5h: dict[str, Any] | None = None
    has_5h_limit = False
    has_claude_section = False
    quota_lines: list[str] = []

    for grp in groups:
        if not isinstance(grp, dict):
            continue
        gname = str(grp.get("name") or "")
        glow = gname.lower()
        buckets = grp.get("buckets")
        if not isinstance(buckets, list):
            continue
        for b in buckets:
            if not isinstance(b, dict):
                continue
            bid = str(b.get("id") or "").lower()
            bwin = str(b.get("window") or "").lower()
            bname = str(b.get("name") or "")
            slot = _slot_from_json_bucket(b)
            is_5h = bwin == "5h" or "five hour" in bname.lower() or bid.endswith("-5h")
            is_weekly = bwin == "weekly" or "weekly" in bname.lower() or bid.endswith("-weekly")

            if "gemini" in glow or bid.startswith("gemini"):
                quota_lines.append(f"{gname}\t{bname}\t{slot.get('pct', '')}\t{slot.get('reset', '')}")
                if is_5h:
                    has_5h_limit = True
                    gemini_5h = slot
                elif is_weekly:
                    gemini_weekly = slot
            elif "claude" in glow or "gpt" in glow or bid.startswith("3p"):
                has_claude_section = True
                quota_lines.append(f"{gname}\t{bname}\t{slot.get('pct', '')}\t{slot.get('reset', '')}")
                if is_5h:
                    claude_5h = slot
                elif is_weekly:
                    claude_weekly = slot

    return {
        "ok": bool(quota_lines),
        "gemini_weekly": gemini_weekly,
        "gemini_5h": gemini_5h,
        "claude_weekly": claude_weekly,
        "claude_5h": claude_5h,
        "has_5h_limit": has_5h_limit,
        "has_claude_section": has_claude_section,
        "error": "",
        "verification_url": "",
        "timed_out": False,
        "raw_lines": quota_lines,
    }


def parse_usage_output(raw: str, *, timed_out: bool = False) -> dict[str, Any]:
    """Parse raw output from `agy --no-server usage` (JSON or text) into structured quota slots."""
    json_parsed = _try_parse_usage_json(raw)
    if json_parsed is not None:
        if timed_out and not json_parsed["ok"] and not json_parsed["error"]:
            json_parsed["error"] = "Error: timed out waiting for usage summary"
            json_parsed["timed_out"] = True
        return json_parsed

    lines = strip_ansi_and_spinner(raw)
    verify_url = extract_verification_url("\n".join(lines))
    auth_err = _detect_auth_or_eligibility_error(lines)
    gemini_weekly: dict[str, Any] | None = None
    gemini_5h: dict[str, Any] | None = None
    claude_weekly: dict[str, Any] | None = None
    claude_5h: dict[str, Any] | None = None
    has_5h_limit = False
    has_claude_section = False
    quota_lines: list[str] = []

    for line in lines:
        m_pct = _PCT_RE.search(line)
        m_rst = _RESET_RE.search(line)
        pct = m_pct.group(1) if m_pct else ("disabled" if "disabled" in line.lower() else "")
        rst = m_rst.group(1) if m_rst else ""

        slot: dict[str, Any] = {"pct": pct, "reset": rst}
        if m_pct:
            val = max(0, min(100, int(m_pct.group(1).rstrip("%"))))
            slot["percent"] = val
            slot["remaining_exact"] = float(val)
            slot["used_pct"] = float(100 - val)
        elif pct == "disabled":
            slot["disabled"] = True

        if "Gemini Models" in line:
            quota_lines.append(line)
            if "Five Hour" in line:
                has_5h_limit = True
                gemini_5h = slot
            elif "Weekly" in line:
                gemini_weekly = slot
        elif "Claude and GPT" in line:
            quota_lines.append(line)
            has_claude_section = True
            if "Five Hour" in line:
                claude_5h = slot
            elif "Weekly" in line:
                claude_weekly = slot

    error = auth_err
    if not error and timed_out and not quota_lines:
        error = "Error: timed out waiting for usage summary"
    elif not error and not quota_lines:
        err_lines = [ln for ln in lines if ln.lower().startswith("error:")]
        if err_lines:
            error = redact_secrets(err_lines[0])

    return {
        "ok": bool(quota_lines) and not auth_err,
        "gemini_weekly": gemini_weekly,
        "gemini_5h": gemini_5h,
        "claude_weekly": claude_weekly,
        "claude_5h": claude_5h,
        "has_5h_limit": has_5h_limit,
        "has_claude_section": has_claude_section,
        "error": redact_secrets(error),
        "verification_url": verify_url,
        "timed_out": timed_out,
        "raw_lines": quota_lines,
    }


def classify_account_tier(models_res: dict[str, Any], usage_res: dict[str, Any]) -> dict[str, str]:
    """Classify subscription tier from parsed models and usage results."""
    combined_err = f"{models_res.get('error', '')} {usage_res.get('error', '')}".lower()
    if any(kw in combined_err for kw in _VERIFY_KEYWORDS):
        return {
            "status": "blocked",
            "tier": "Not Eligible (Verify Account)",
            "reason": redact_secrets(
                str(models_res.get("error") or usage_res.get("error") or "Account requires verification.")
            ),
        }
    if any(kw in combined_err for kw in _SIGNIN_KEYWORDS):
        return {
            "status": "unauthenticated",
            "tier": "Not Signed In",
            "reason": redact_secrets(
                str(models_res.get("error") or usage_res.get("error") or "Account needs agy login.")
            ),
        }

    families: list[str] = list(models_res.get("families") or [])
    premium_found = [fam for fam in families if fam in _PREMIUM_FAMILIES]
    has_paid_usage = bool(usage_res.get("has_5h_limit") or usage_res.get("has_claude_section"))

    if premium_found or has_paid_usage:
        signals: list[str] = []
        if premium_found:
            signals.append(f"models: {', '.join(premium_found)}")
        if usage_res.get("has_5h_limit"):
            signals.append("5-hour Gemini quota")
        if usage_res.get("has_claude_section"):
            signals.append("Claude/GPT quota section")
        return {
            "status": "active",
            "tier": "Paid: Pro / Ultra",
            "reason": f"Detected {', '.join(signals)}.",
        }

    if models_res.get("models") or usage_res.get("gemini_weekly"):
        return {
            "status": "active",
            "tier": "Free / Google AI Plus",
            "reason": "Only Helium/Hydrogen models and/or weekly Gemini quota detected.",
        }

    return {
        "status": "error",
        "tier": "Unknown (Check Timed Out)",
        "reason": redact_secrets(
            str(models_res.get("error") or usage_res.get("error") or "No model or usage data returned.")
        ),
    }


def _make_placeholder_record(role: str, profile_dir: Path | None = None) -> AccountRecord:
    pdir_str = str(profile_dir) if profile_dir is not None else ""
    email = extract_profile_email(profile_dir) if profile_dir is not None else ""
    raw_meta: dict[str, Any] = {
        "role": role,
        "status": "not checked",
        "placeholder": True,
    }
    state = classify_account_state(raw_meta, profile_dir=profile_dir)
    return AccountRecord(
        role=role,
        squad=get_squad_for_role(role),
        profile_dir=pdir_str,
        email=email,
        status="not checked",
        state=state,
        tier="Not Checked",
        tier_reason="Profile not yet scanned.",
        placeholder=True,
        ok=True,
    )


def _normalize_to_record(
    raw: dict[str, Any],
    *,
    profile_dir_hint: Path | None = None,
    chrome_by_role: dict[str, str] | None = None,
    chrome_by_email: dict[str, str] | None = None,
) -> AccountRecord:
    role = str(raw.get("role") or "").strip()
    usage_raw = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    models_raw = raw.get("models") if isinstance(raw.get("models"), list) else []
    families_raw = raw.get("model_families") if isinstance(raw.get("model_families"), list) else []

    raw_pdir = str(raw.get("profile_dir") or "").strip()
    pdir_path = Path(raw_pdir) if raw_pdir else profile_dir_hint
    pdir_str = str(pdir_path) if pdir_path is not None else ""

    email = str(raw.get("email") or "").strip().lower()
    if not is_valid_email(email):
        email = extract_profile_email(pdir_path) if pdir_path is not None and pdir_path.is_dir() else ""

    models_error = redact_secrets(str(raw.get("models_error") or ""))
    usage_error = redact_secrets(str(raw.get("usage_error") or ""))
    error_text = redact_secrets(str(raw.get("error") or ""))
    tier_reason = redact_secrets(str(raw.get("tier_reason") or error_text or ""))

    verify_url = str(raw.get("verification_url") or "").strip()
    if not verify_url:
        verify_url = extract_verification_url(
            " ".join(
                str(raw.get(k) or "")
                for k in ("tier_reason", "models_error", "usage_error", "error")
            )
        )

    status = str(raw.get("status") or "").strip()
    if not status:
        status = "active" if raw.get("ok") else "error"

    state = classify_account_state(
        {
            **raw,
            "status": status,
            "tier_reason": tier_reason,
            "models_error": models_error,
            "usage_error": usage_error,
            "error": error_text,
            "verification_url": verify_url,
        },
        profile_dir=pdir_path if pdir_path is not None and pdir_path.is_dir() else None,
    )

    chrome_dir = str(raw.get("chrome_profile_dir") or "").strip()
    if not chrome_dir and chrome_by_role and role in chrome_by_role:
        chrome_dir = chrome_by_role[role]
    if not chrome_dir and chrome_by_email and email and email in chrome_by_email:
        chrome_dir = chrome_by_email[email]

    return AccountRecord(
        role=role,
        squad=get_squad_for_role(role),
        profile_dir=pdir_str,
        email=email,
        status=status,
        state=state,
        tier=str(raw.get("tier") or "Unknown"),
        tier_reason=tier_reason,
        model_families=[str(fam) for fam in families_raw],
        model_count=int(raw.get("model_count") or len(models_raw)),
        models=models_raw,
        gemini_weekly=QuotaSlot.from_raw(usage_raw.get("gemini_weekly")),
        gemini_5h=QuotaSlot.from_raw(usage_raw.get("gemini_5h")),
        claude_weekly=QuotaSlot.from_raw(usage_raw.get("claude_weekly")),
        claude_5h=QuotaSlot.from_raw(usage_raw.get("claude_5h")),
        has_5h_limit=bool(usage_raw.get("has_5h_limit", False)),
        has_claude_section=bool(usage_raw.get("has_claude_section", False)),
        shared_email_with=raw.get("shared_email_with"),
        models_error=models_error,
        usage_error=usage_error,
        error=error_text,
        verification_url=verify_url,
        chrome_profile_dir=chrome_dir,
        checked_at=int(raw.get("checked_at") or 0),
        placeholder=bool(raw.get("placeholder", False)),
        ok=bool(raw.get("ok", True)),
    )


def _discover_profile_dirs(profiles_dir: Path | None) -> dict[str, Path]:
    found: dict[str, Path] = {}
    if profiles_dir is None or not Path(profiles_dir).is_dir():
        return found
    base = Path(profiles_dir)
    try:
        entries = list(base.iterdir())
    except OSError:
        return found

    workers: list[tuple[int, str, Path]] = []
    others: list[tuple[str, Path]] = []
    for entry in entries:
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in _IGNORED_PROFILE_DIRS:
            continue
        match = _WORKER_DIR_RE.match(entry.name)
        if match:
            workers.append((int(match.group(1)), entry.name, entry))
        else:
            others.append((entry.name, entry))

    others.sort(key=lambda item: item[0])
    workers.sort(key=lambda item: item[0])
    for name, path in others:
        found[name] = path
    for _, name, path in workers:
        found[name] = path
    return found


def compute_kpis(records: list[AccountRecord]) -> dict[str, Any]:
    """Compute summary KPI metrics across a list of AccountRecord objects."""
    total = len(records)
    active = 0
    needs_verification = 0
    not_signed_in = 0
    unlinked_chrome = 0
    paid = 0
    free = 0
    weekly_values: list[int] = []

    for rec in records:
        if rec.state == "active":
            active += 1
            tier_low = (rec.tier or "").lower()
            if ("paid" in tier_low) or ("pro" in tier_low) or ("ultra" in tier_low):
                paid += 1
            else:
                free += 1
        elif rec.state == "needs_verification":
            needs_verification += 1
        elif rec.state == "not_signed_in":
            not_signed_in += 1
        elif rec.state == "unlinked_chrome":
            unlinked_chrome += 1

        if rec.gemini_weekly.available:
            weekly_values.append(rec.gemini_weekly.percent)

    avg_weekly = round(sum(weekly_values) / len(weekly_values), 1) if weekly_values else 0.0
    return {
        "total": total,
        "active": active,
        "needs_verification": needs_verification,
        "not_signed_in": not_signed_in,
        "unlinked_chrome": unlinked_chrome,
        "paid": paid,
        "free": free,
        "avg_weekly_quota": avg_weekly,
    }


def _build_records(
    raw_by_role: dict[str, dict[str, Any]],
    discovered_dirs: dict[str, Path],
    chrome_profiles: list[ChromeProfile] | None = None,
) -> tuple[list[AccountRecord], list[ChromeProfile]]:
    chrome_by_role: dict[str, str] = {}
    chrome_by_email: dict[str, str] = {}
    unlinked: list[ChromeProfile] = []
    for cp in chrome_profiles or []:
        if cp.linked_role:
            chrome_by_role.setdefault(cp.linked_role, cp.profile_dir)
        if cp.email:
            chrome_by_email.setdefault(cp.email.lower(), cp.profile_dir)
        if not cp.linked_role or cp.state == "unlinked_chrome":
            unlinked.append(cp)

    ordered: list[AccountRecord] = []
    seen: set[str] = set()

    def build_role(role: str) -> AccountRecord:
        hint = discovered_dirs.get(role)
        if role in raw_by_role:
            return _normalize_to_record(
                raw_by_role[role],
                profile_dir_hint=hint,
                chrome_by_role=chrome_by_role,
                chrome_by_email=chrome_by_email,
            )
        rec = _make_placeholder_record(role, profile_dir=hint)
        if role in chrome_by_role:
            rec.chrome_profile_dir = chrome_by_role[role]
        elif rec.email and rec.email.lower() in chrome_by_email:
            rec.chrome_profile_dir = chrome_by_email[rec.email.lower()]
        return rec

    for role in PRIMARY_ROLES:
        seen.add(role)
        ordered.append(build_role(role))

    for role in raw_by_role:
        if role not in seen:
            seen.add(role)
            ordered.append(build_role(role))

    for role in discovered_dirs:
        if role not in seen:
            seen.add(role)
            ordered.append(build_role(role))

    return ordered, unlinked


def load_accounts_report(
    report_path: Path,
    profiles_dir: Path | None = None,
    chrome_profiles: list[ChromeProfile] | None = None,
) -> dict[str, Any]:
    """Load, normalize, redact, and enrich an accounts report across roles."""
    path = Path(report_path)
    raw_by_role: dict[str, dict[str, Any]] = {}
    error = ""
    updated_at = 0
    updated_at_iso = ""
    total_profiles = 0
    unique_emails = 0
    payload: Any = None

    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            error = redact_secrets(f"Failed to read report {path}: {exc}")
    else:
        error = f"Report file not found: {path}"

    if isinstance(payload, dict):
        updated_at = int(payload.get("updated_at") or 0)
        updated_at_iso = str(payload.get("updated_at_iso") or "")
        total_profiles = int(payload.get("total_profiles") or 0)
        unique_emails = int(payload.get("unique_emails") or 0)
        for item in payload.get("accounts") or []:
            if isinstance(item, dict) and item.get("role"):
                raw_by_role[str(item["role"]).strip()] = item

    discovered_dirs = _discover_profile_dirs(profiles_dir)
    records, unlinked_chrome = _build_records(raw_by_role, discovered_dirs, chrome_profiles=chrome_profiles)
    accounts = [rec.to_dict() for rec in records]

    if not total_profiles and (raw_by_role or discovered_dirs):
        total_profiles = len(set(raw_by_role) | set(discovered_dirs))
    if not unique_emails:
        unique_emails = len({rec.email for rec in records if rec.email})

    kpis = compute_kpis(records)
    if unlinked_chrome:
        kpis["unlinked_chrome"] = max(kpis["unlinked_chrome"], len(unlinked_chrome))

    return {
        "ok": not bool(error),
        "error": error,
        "updated_at": updated_at,
        "updated_at_iso": updated_at_iso or "Not scanned",
        "total_profiles": total_profiles,
        "unique_emails": unique_emails,
        "accounts": accounts,
        "records": records,
        "by_role": {acc["role"]: acc for acc in accounts},
        "kpis": kpis,
        "unlinked_chrome": unlinked_chrome,
    }


def merge_single_account(report: dict[str, Any], account_data: dict[str, Any]) -> dict[str, Any]:
    """Merge a single-role account payload into an existing loaded report."""
    role = str(account_data.get("role") or "").strip()
    if not role:
        return report

    raw_by_role: dict[str, dict[str, Any]] = {}
    for acc in report.get("accounts") or []:
        if isinstance(acc, dict) and not acc.get("placeholder") and acc.get("role"):
            raw_by_role[str(acc["role"]).strip()] = acc

    raw_by_role[role] = dict(account_data)
    unlinked_chrome = list(report.get("unlinked_chrome") or [])
    records, _ = _build_records(raw_by_role, {}, chrome_profiles=unlinked_chrome)
    accounts = [rec.to_dict() for rec in records]

    kpis = compute_kpis(records)
    if unlinked_chrome:
        kpis["unlinked_chrome"] = max(kpis["unlinked_chrome"], len(unlinked_chrome))

    return {
        "ok": True,
        "error": "",
        "updated_at": int(time.time()),
        "updated_at_iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_profiles": len(raw_by_role),
        "unique_emails": len({rec.email for rec in records if rec.email}),
        "accounts": accounts,
        "records": records,
        "by_role": {acc["role"]: acc for acc in accounts},
        "kpis": kpis,
        "unlinked_chrome": unlinked_chrome,
    }


def _terminate_process_group(proc: subprocess.Popen[str]) -> None:
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass


def _run_subprocess(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: float = 75.0,
    cancel_event: threading.Event | None = None,
) -> tuple[str, str, int | None, bool, bool]:
    """Run a command list without shell=True and terminate its process group on cancel/timeout."""
    try:
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        return "", redact_secrets(f"Failed to launch {cmd[0]}: {exc}"), None, False, False

    done_event = threading.Event()
    cancelled = False
    timed_out = False

    def _watchdog() -> None:
        nonlocal cancelled
        while not done_event.is_set():
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                _terminate_process_group(proc)
                return
            done_event.wait(0.1)

    watcher = threading.Thread(target=_watchdog, daemon=True) if cancel_event is not None else None
    if watcher is not None:
        watcher.start()

    try:
        stdout, stderr = proc.communicate(timeout=max(0.1, timeout))
        rc: int | None = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        _terminate_process_group(proc)
        try:
            stdout, stderr = proc.communicate(timeout=3)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            stdout, stderr = "", ""
        rc = proc.returncode
    finally:
        done_event.set()
        if watcher is not None:
            watcher.join(timeout=1.0)

    if cancel_event is not None and cancel_event.is_set():
        cancelled = True
    return stdout or "", stderr or "", rc, cancelled, timed_out


def _build_profile_env(profile_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    if profile_dir.resolve() != Path.home().resolve():
        env["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
        env["GNOME_KEYRING_CONTROL"] = ""
        env["HOME"] = str(profile_dir)
        env["XDG_CONFIG_HOME"] = str(profile_dir / ".config")
    else:
        env["HOME"] = str(Path.home())
    return env


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _redact_account_payload(account: dict[str, Any]) -> dict[str, Any]:
    out = dict(account)
    for key in ("tier_reason", "models_error", "usage_error", "error"):
        if key in out and out[key]:
            out[key] = redact_secrets(str(out[key]))
    return out


def _resolve_standalone_roles(clean_role: str, profiles_dir: Path) -> list[tuple[str, Path]]:
    home = Path.home()
    default_profiles = home / ".agy-profiles"
    include_host = profiles_dir.resolve() == default_profiles.resolve()

    if clean_role:
        if clean_role in ("host", "altoy"):
            if (profiles_dir / clean_role).is_dir():
                return [(clean_role, profiles_dir / clean_role)]
            if include_host and home.is_dir():
                return [("altoy", home)]
            return []
        if not _ROLE_NAME_RE.fullmatch(clean_role):
            return []
        candidate = profiles_dir / clean_role
        if not candidate.is_dir():
            return []
        if not candidate.resolve().is_relative_to(profiles_dir.resolve()):
            return []
        return [(clean_role, candidate)]

    roles: list[tuple[str, Path]] = []
    if include_host and home.is_dir():
        roles.append(("altoy", home))

    discovered = _discover_profile_dirs(profiles_dir)
    seen = {name for name, _ in roles}
    for name in PRIMARY_ROLES:
        if name in discovered and name not in seen:
            seen.add(name)
            roles.append((name, discovered[name]))
    for name, path in discovered.items():
        if name not in seen:
            seen.add(name)
            roles.append((name, path))
    return roles


def _build_fast_usage_home(profile_dir: Path) -> tuple[Path, dict[str, str]]:
    """Create a temporary MCP-free HOME for fast `agy --no-server usage/models` checks.

    Symlinks ONLY OAuth token files and unified session marker from `profile_dir`
    so `agy` never stalls booting 10+ heavy stdio MCP servers during quota inspection.
    """
    tmp_home = Path(tempfile.mkdtemp(prefix="tcc_usage_home_"))
    try:
        os.chmod(tmp_home, 0o700)
    except OSError:
        pass
    cli_dir = tmp_home / ".gemini" / "antigravity-cli"
    ag_dir = tmp_home / ".gemini" / "antigravity"
    cfg_dir = tmp_home / ".config"
    for d in (cli_dir, ag_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)

    src_cli = profile_dir / ".gemini" / "antigravity-cli"
    for name in ("antigravity-oauth-token", "antigravity-oauth-token-unified"):
        src = src_cli / name
        if src.exists():
            try:
                os.symlink(src, cli_dir / name)
            except OSError:
                pass

    src_unified = profile_dir / ".gemini" / "antigravity-unified-session"
    if src_unified.exists():
        try:
            os.symlink(src_unified, tmp_home / ".gemini" / "antigravity-unified-session")
        except OSError:
            pass

    for mcp_path in (ag_dir / "mcp_config.json", cli_dir / "mcp_config.json"):
        try:
            mcp_path.write_text('{"mcpServers":{}}\n', encoding="utf-8")
        except OSError:
            pass

    env = os.environ.copy()
    env["HOME"] = str(tmp_home)
    env["XDG_CONFIG_HOME"] = str(cfg_dir)
    env["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
    env["GNOME_KEYRING_CONTROL"] = ""
    return tmp_home, env


def _load_existing_accounts_map(report_path: Path | None) -> dict[str, dict[str, Any]]:
    if report_path is None or not Path(report_path).is_file():
        return {}
    try:
        raw = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for item in raw.get("accounts") or []:
        if isinstance(item, dict) and item.get("role"):
            out[str(item["role"]).strip()] = item
    return out


def _persist_single_account_report(report_path: Path, account: dict[str, Any]) -> None:
    """Atomically merge one refreshed account into `accounts_report.json`."""
    role = str(account.get("role") or "").strip()
    if not role:
        return
    existing = _load_existing_accounts_map(report_path)
    existing[role] = dict(account)
    ordered_roles: list[str] = []
    for r in PRIMARY_ROLES:
        if r in existing:
            ordered_roles.append(r)
    for r in existing:
        if r not in ordered_roles:
            ordered_roles.append(r)
    accounts_list = [existing[r] for r in ordered_roles]
    payload: dict[str, Any] = {
        "ok": True,
        "updated_at": int(time.time()),
        "updated_at_iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_profiles": len(accounts_list),
        "unique_emails": len({str(a.get("email") or "").lower() for a in accounts_list if a.get("email")}),
        "accounts": accounts_list,
    }
    _atomic_write_json(report_path, payload)


def _inspect_profile_with_agy(
    role: str,
    profile_dir: Path,
    agy_path: str,
    deadline: float,
    cancel_event: threading.Event | None,
    *,
    use_fast_home: bool = True,
    include_models: bool | str = True,
    cached_account: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool, bool]:
    email = extract_profile_email(profile_dir)
    tmp_home: Path | None = None
    if use_fast_home and _has_token_file(profile_dir):
        tmp_home, env = _build_fast_usage_home(profile_dir)
    else:
        env = _build_profile_env(profile_dir)

    try:
        remaining = max(0.1, deadline - time.monotonic())
        u_out, u_err, _u_rc, u_cancel, u_timeout = _run_subprocess(
            [agy_path, "--no-server", "usage", "--json"],
            env=env,
            timeout=min(55.0, remaining),
            cancel_event=cancel_event,
        )
        if u_cancel:
            return {}, True, False
        usage_res = parse_usage_output(f"{u_out}\n{u_err}", timed_out=u_timeout)

        # Fallback to plain text `agy --no-server usage` if CLI/mock ignores `--json`
        if (
            not usage_res["ok"]
            and not usage_res.get("error")
            and not u_timeout
            and (deadline - time.monotonic()) > 0.2
        ):
            u_out2, u_err2, _u_rc2, u_cancel2, u_timeout2 = _run_subprocess(
                [agy_path, "--no-server", "usage"],
                env=env,
                timeout=min(55.0, max(0.1, deadline - time.monotonic())),
                cancel_event=cancel_event,
            )
            if u_cancel2:
                return {}, True, False
            usage_res = parse_usage_output(f"{u_out2}\n{u_err2}", timed_out=u_timeout2)

        usage_err_low = str(usage_res.get("error") or "").lower()
        skip_models = any(kw in usage_err_low for kw in (*_VERIFY_KEYWORDS, *_SIGNIN_KEYWORDS))

        cached_models = (
            list(cached_account.get("models") or [])
            if isinstance(cached_account, dict) and cached_account.get("models")
            else []
        )
        cached_families = (
            list(cached_account.get("model_families") or [])
            if isinstance(cached_account, dict) and cached_account.get("model_families")
            else _classify_model_families(cached_models)
        )

        need_models_call = (
            not skip_models
            and (
                include_models is True
                or (include_models == "auto" and not cached_models)
            )
        )

        if skip_models:
            models_res: dict[str, Any] = {
                "ok": False,
                "models": [],
                "families": [],
                "error": usage_res.get("error", ""),
                "verification_url": usage_res.get("verification_url", ""),
                "timed_out": False,
            }
        elif not need_models_call:
            models_res = {
                "ok": bool(cached_models),
                "models": cached_models,
                "families": cached_families,
                "error": "",
                "verification_url": "",
                "timed_out": False,
            }
        else:
            remaining = deadline - time.monotonic()
            if remaining <= 0.05:
                models_res = {
                    "ok": False,
                    "models": cached_models,
                    "families": cached_families,
                    "error": "Error: timed out waiting for available models",
                    "verification_url": "",
                    "timed_out": True,
                }
            else:
                m_out, m_err, _m_rc, m_cancel, m_timeout = _run_subprocess(
                    [agy_path, "--no-server", "models"],
                    env=env,
                    timeout=min(55.0, remaining),
                    cancel_event=cancel_event,
                )
                if m_cancel:
                    return {}, True, False
                models_res = parse_models_output(f"{m_out}\n{m_err}", timed_out=m_timeout)
                if not models_res["ok"] and cached_models and usage_res["ok"]:
                    models_res["models"] = cached_models
                    models_res["families"] = cached_families
                    models_res["ok"] = True

        tier_info = classify_account_tier(models_res, usage_res)
        verify_url = str(models_res.get("verification_url") or usage_res.get("verification_url") or "")
        raw_account: dict[str, Any] = {
            "ok": tier_info["status"] != "error",
            "role": role,
            "profile_dir": str(profile_dir),
            "email": email,
            "status": tier_info["status"],
            "tier": tier_info["tier"],
            "tier_reason": redact_secrets(tier_info["reason"]),
            "model_families": models_res.get("families", []),
            "model_count": len(models_res.get("models", [])),
            "models": models_res.get("models", []),
            "usage": {
                "gemini_weekly": usage_res.get("gemini_weekly"),
                "gemini_5h": usage_res.get("gemini_5h"),
                "claude_weekly": usage_res.get("claude_weekly"),
                "claude_5h": usage_res.get("claude_5h"),
                "has_5h_limit": bool(usage_res.get("has_5h_limit", False)),
                "has_claude_section": bool(usage_res.get("has_claude_section", False)),
            },
            "models_error": redact_secrets(str(models_res.get("error") or "")),
            "usage_error": redact_secrets(str(usage_res.get("error") or "")),
            "verification_url": verify_url,
            "shared_email_with": None,
            "checked_at": int(time.time()),
        }
        raw_account["state"] = classify_account_state(raw_account, profile_dir=profile_dir)
        timed_out_any = bool(usage_res.get("timed_out") and (models_res.get("timed_out") or not need_models_call))
        return raw_account, False, timed_out_any
    finally:
        if tmp_home is not None:
            shutil.rmtree(tmp_home, ignore_errors=True)


def _run_via_script(
    script_path: Path,
    clean_role: str,
    report_path: Path | None,
    timeout: int,
    cancel_event: threading.Event | None,
) -> dict[str, Any]:
    cmd = [sys.executable, str(script_path)]
    if clean_role:
        cmd.extend(["--role", clean_role, "--json"])

    stdout, stderr, rc, cancelled, timed_out = _run_subprocess(
        cmd,
        timeout=float(timeout),
        cancel_event=cancel_event,
    )
    if cancelled:
        return {"ok": False, "cancelled": True, "timed_out": False, "error": "Refresh cancelled by user."}
    if timed_out:
        return {
            "ok": False,
            "cancelled": False,
            "timed_out": True,
            "error": f"check-accounts timed out after {timeout}s.",
        }

    raw_out = stdout.strip()
    if rc != 0:
        if clean_role and raw_out.startswith("{"):
            try:
                err_payload = json.loads(raw_out)
                if isinstance(err_payload, dict):
                    redacted_acc = _redact_account_payload(err_payload)
                    err_msg = redact_secrets(
                        str(redacted_acc.get("error") or redacted_acc.get("tier_reason") or "").strip()
                    )
                    if err_msg:
                        return {
                            "ok": False,
                            "cancelled": False,
                            "timed_out": False,
                            "error": err_msg,
                            "returncode": rc,
                            "account": redacted_acc if redacted_acc.get("status") else None,
                        }
            except json.JSONDecodeError:
                pass
        err_text = redact_secrets((stderr or stdout or "").strip() or f"Exited with code {rc}")
        return {"ok": False, "cancelled": False, "timed_out": False, "error": err_text, "returncode": rc}

    if clean_role:
        try:
            parsed = json.loads(raw_out)
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": False,
                "error": redact_secrets(f"Invalid JSON from check-accounts for {clean_role}: {exc}"),
            }
        if isinstance(parsed, dict):
            redacted = _redact_account_payload(parsed)
            redacted.setdefault("ok", True)
            redacted["state"] = classify_account_state(redacted)
            return {"ok": bool(redacted.get("ok", True)), "mode": "single", "account": redacted}
        return {"ok": False, "cancelled": False, "timed_out": False, "error": "Unexpected non-object JSON payload."}

    if raw_out.startswith("{"):
        try:
            parsed_full = json.loads(raw_out)
            if isinstance(parsed_full, dict) and isinstance(parsed_full.get("accounts"), list):
                parsed_full["accounts"] = [
                    _redact_account_payload(item) if isinstance(item, dict) else item
                    for item in parsed_full["accounts"]
                ]
                return {"ok": True, "mode": "full", "report": parsed_full}
        except json.JSONDecodeError:
            pass

    if report_path is not None:
        loaded = load_accounts_report(report_path)
        return {"ok": loaded["ok"], "mode": "full", "report": loaded, "error": loaded.get("error", "")}
    return {"ok": True, "mode": "full", "report": {"ok": True, "accounts": []}}


def run_check_accounts(
    role: str | None = None,
    script_path: Path | None = None,
    report_path: Path | None = None,
    agy_bin: str = "",
    profiles_dir: Path | None = None,
    timeout: int = 420,
    cancel_event: threading.Event | None = None,
    *,
    prefer_standalone_fast: bool = False,
    include_models: bool | str = True,
    on_progress: Callable[[int, int, str, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run account inspection via fast MCP-free `agy --no-server usage --json` or script."""
    clean_role = (role or "").strip()
    resolved_agy = detect_agy_bin(agy_bin)
    if (
        not prefer_standalone_fast
        and script_path is not None
        and Path(script_path).is_file()
    ):
        return _run_via_script(Path(script_path), clean_role, report_path, timeout, cancel_event)

    if not resolved_agy:
        if script_path is not None and Path(script_path).is_file():
            return _run_via_script(Path(script_path), clean_role, report_path, timeout, cancel_event)
        return {
            "ok": False,
            "cancelled": False,
            "timed_out": False,
            "error": "Neither check-accounts.py nor an executable `agy` binary was found.",
        }

    base_profiles = Path(profiles_dir).expanduser() if profiles_dir is not None else Path.home() / ".agy-profiles"
    targets = _resolve_standalone_roles(clean_role, base_profiles)
    if not targets:
        return {
            "ok": False,
            "cancelled": False,
            "timed_out": False,
            "error": f"No matching profile directory found for role '{clean_role}'."
            if clean_role
            else f"No profile directories found under {base_profiles}.",
        }

    cached_by_role = _load_existing_accounts_map(report_path)
    deadline = time.monotonic() + max(1, timeout)
    if clean_role:
        role_name, pdir = targets[0]
        acc, cancelled, timed_out = _inspect_profile_with_agy(
            role_name,
            pdir,
            resolved_agy,
            deadline,
            cancel_event,
            use_fast_home=True,
            include_models=include_models,
            cached_account=cached_by_role.get(role_name),
        )
        if cancelled:
            return {"ok": False, "cancelled": True, "timed_out": False, "error": "Refresh cancelled by user."}
        if timed_out:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": True,
                "error": f"Account check for {role_name} timed out after {timeout}s.",
                "account": acc,
            }
        if report_path is not None:
            try:
                _persist_single_account_report(Path(report_path), acc)
            except OSError:
                pass
        if on_progress is not None:
            try:
                on_progress(1, 1, role_name, acc)
            except Exception:
                pass
        return {"ok": bool(acc.get("ok", True)), "mode": "single", "account": acc}

    results: list[dict[str, Any]] = []
    total_targets = len(targets)
    for idx, (role_name, pdir) in enumerate(targets, start=1):
        if cancel_event is not None and cancel_event.is_set():
            return {"ok": False, "cancelled": True, "timed_out": False, "error": "Refresh cancelled by user."}
        if time.monotonic() >= deadline:
            return {
                "ok": False,
                "cancelled": False,
                "timed_out": True,
                "error": f"Account scan timed out after {timeout}s.",
            }
        acc, cancelled, _timed_out = _inspect_profile_with_agy(
            role_name,
            pdir,
            resolved_agy,
            deadline,
            cancel_event,
            use_fast_home=True,
            include_models=include_models,
            cached_account=cached_by_role.get(role_name),
        )
        if cancelled:
            return {"ok": False, "cancelled": True, "timed_out": False, "error": "Refresh cancelled by user."}
        results.append(acc)
        if report_path is not None:
            try:
                _persist_single_account_report(Path(report_path), acc)
            except OSError:
                pass
        if on_progress is not None:
            try:
                on_progress(idx, total_targets, role_name, acc)
            except Exception:
                pass

    report_payload: dict[str, Any] = {
        "ok": True,
        "updated_at": int(time.time()),
        "updated_at_iso": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_profiles": len(results),
        "unique_emails": len({item["email"] for item in results if item.get("email")}),
        "accounts": results,
    }
    if report_path is not None:
        _atomic_write_json(Path(report_path), report_payload)

    return {"ok": True, "mode": "full", "report": report_payload}
