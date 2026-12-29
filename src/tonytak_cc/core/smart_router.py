"""Smart multi-account quota routing, auto-failover classification, and live host CPU/RAM guard."""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import AccountRecord

_QUOTA_ERROR_RE = re.compile(
    r"(quota|rate[\s_-]?limit|resource[\s_-]?exhausted|too\s+many\s+requests|"
    r"\b429\b|limit\s+reached|usage\s+limit|out\s+of\s+credits|capacity\s+exhausted|"
    r"weekly\s+limit|5h\s+limit|over\s+quota)",
    re.IGNORECASE,
)

_HOST_ROLES = frozenset({"altoy", "host", "admin"})
_CPU_LOCK = threading.Lock()
_PREV_CPU_SAMPLE: tuple[int, int] | None = None


def is_quota_or_rate_limit_error(error_text: str) -> bool:
    """Return True when an error string indicates quota exhaustion or rate limiting."""
    clean = str(error_text or "").strip()
    if not clean:
        return False
    return bool(_QUOTA_ERROR_RE.search(clean))


def _record_supports_model(rec: AccountRecord, requested_model: str) -> bool:
    req = (requested_model or "").strip().lower()
    if not req or req == "auto":
        return True
    if rec.models:
        for entry in rec.models:
            if not isinstance(entry, dict):
                continue
            label = str(entry.get("label") or entry.get("name") or "").strip().lower()
            if req in label or label in req:
                return True
    if "claude" in req:
        if any("claude" in f.lower() for f in rec.model_families):
            return True
        if rec.claude_weekly.available and rec.claude_weekly.percent > 0:
            return True
        return rec.tier.lower() in ("pro", "ultra")
    if "orchestrator" in req:
        return rec.tier.lower() in ("pro", "ultra") or any("orchestrator" in f.lower() for f in rec.model_families)
    return True


def _effective_quota_for_model(rec: AccountRecord, requested_model: str) -> float:
    req = (requested_model or "").strip().lower()
    if "claude" in req:
        if rec.claude_weekly.available:
            return float(rec.claude_weekly.remaining_exact or rec.claude_weekly.percent)
        return 0.0
    if rec.gemini_weekly.available and rec.gemini_5h.available:
        w = float(rec.gemini_weekly.remaining_exact or rec.gemini_weekly.percent)
        h5 = float(rec.gemini_5h.remaining_exact or rec.gemini_5h.percent)
        return round(min(w, h5 * 0.4 + w * 0.6), 1)
    if rec.gemini_weekly.available:
        return float(rec.gemini_weekly.remaining_exact or rec.gemini_weekly.percent)
    if rec.gemini_5h.available:
        return float(rec.gemini_5h.remaining_exact or rec.gemini_5h.percent)
    return 50.0 if rec.state == "active" else 0.0


def pick_best_account(
    records: list[AccountRecord],
    *,
    requested_model: str = "",
    exclude_roles: Iterable[str] = (),
    min_quota_pct: float = 5.0,
    prefer_role: str = "",
    allow_host: bool = True,
) -> dict[str, Any]:
    """Select the best signed-in account by model support, remaining quota %, and tier."""
    excluded = {str(r or "").strip().lower() for r in exclude_roles if str(r or "").strip()}
    pref = (prefer_role or "").strip().lower()
    tier_bonus = {"ultra": 8.0, "pro": 5.0, "plus": 2.0, "free": 0.0}

    candidates: list[dict[str, Any]] = []
    for rec in records:
        role_low = rec.role.strip().lower()
        if role_low in excluded:
            continue
        if not allow_host and role_low in _HOST_ROLES:
            continue
        if rec.state != "active":
            continue

        supports = _record_supports_model(rec, requested_model)
        quota_pct = _effective_quota_for_model(rec, requested_model)
        score = quota_pct + tier_bonus.get(rec.tier.lower(), 0.0)
        if supports:
            score += 40.0
        if pref and role_low == pref and quota_pct >= min_quota_pct:
            score += 6.0
        if quota_pct < min_quota_pct:
            score -= 50.0

        candidates.append(
            {
                "role": rec.role,
                "email": rec.email,
                "tier": rec.tier,
                "quota_pct": round(quota_pct, 1),
                "supports_model": supports,
                "score": round(score, 2),
                "gemini_weekly_pct": rec.gemini_weekly.percent if rec.gemini_weekly.available else None,
                "gemini_5h_pct": rec.gemini_5h.percent if rec.gemini_5h.available else None,
                "claude_weekly_pct": rec.claude_weekly.percent if rec.claude_weekly.available else None,
            }
        )

    candidates.sort(key=lambda c: (c["score"], c["quota_pct"]), reverse=True)
    if not candidates:
        return {
            "ok": False,
            "role": "",
            "email": "",
            "tier": "",
            "quota_pct": 0.0,
            "reason": "No eligible active accounts available.",
            "fallback_used": bool(excluded),
            "candidates": [],
        }

    best = candidates[0]
    model_note = f" supporting {requested_model}" if requested_model and requested_model.lower() != "auto" else ""
    fallback_note = f" (auto-failover avoiding {', '.join(sorted(excluded))})" if excluded else ""
    reason = f"Best available quota ({best['quota_pct']}% · {best['tier']}){model_note}{fallback_note}"
    return {
        "ok": True,
        "role": best["role"],
        "email": best["email"],
        "tier": best["tier"],
        "quota_pct": best["quota_pct"],
        "supports_model": best["supports_model"],
        "reason": reason,
        "fallback_used": bool(excluded),
        "candidates": candidates[:8],
    }


def _read_proc_cpu_totals() -> tuple[int, int] | None:
    stat_path = Path("/proc/stat")
    if not stat_path.is_file():
        return None
    try:
        first = stat_path.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError):
        return None
    parts = first.split()
    if len(parts) < 5 or parts[0] != "cpu":
        return None
    try:
        vals = [int(x) for x in parts[1:]]
    except ValueError:
        return None
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    return idle, total


def _read_proc_mem() -> tuple[float, float, float]:
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return 0.0, 0.0, 0.0
    data: dict[str, int] = {}
    try:
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ":" not in line:
                continue
            k, rest = line.split(":", 1)
            toks = rest.strip().split()
            if toks and toks[0].isdigit():
                data[k.strip()] = int(toks[0])
    except OSError:
        return 0.0, 0.0, 0.0
    total_kb = data.get("MemTotal", 0)
    avail_kb = data.get("MemAvailable", data.get("MemFree", 0))
    if total_kb <= 0:
        return 0.0, 0.0, 0.0
    used_kb = max(0, total_kb - avail_kb)
    pct = round((used_kb / total_kb) * 100.0, 1)
    used_gb = round(used_kb / (1024 * 1024), 2)
    total_gb = round(total_kb / (1024 * 1024), 2)
    return pct, used_gb, total_gb


def sample_host_resources() -> dict[str, Any]:
    """Sample live host CPU%, RAM%, and load average using Linux /proc (zero external deps)."""
    global _PREV_CPU_SAMPLE
    cpu_count = max(1, int(os.cpu_count() or 1))
    try:
        load_1m = round(float(os.getloadavg()[0]), 2)
    except (OSError, AttributeError):
        load_1m = 0.0

    cpu_pct: float | None = None
    cur = _read_proc_cpu_totals()
    if cur is not None:
        with _CPU_LOCK:
            prev = _PREV_CPU_SAMPLE
            _PREV_CPU_SAMPLE = cur
        if prev is not None:
            d_idle = cur[0] - prev[0]
            d_total = cur[1] - prev[1]
            if d_total > 0:
                cpu_pct = round(max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0)), 1)
    if cpu_pct is None:
        cpu_pct = round(max(0.0, min(100.0, (load_1m / cpu_count) * 100.0)), 1)

    mem_pct, mem_used_gb, mem_total_gb = _read_proc_mem()

    if cpu_pct >= 85.0 or mem_pct >= 85.0:
        pressure = "high"
    elif cpu_pct >= 70.0 or mem_pct >= 70.0:
        pressure = "warn"
    else:
        pressure = "ok"

    return {
        "cpu_percent": cpu_pct,
        "mem_percent": mem_pct,
        "mem_used_gb": mem_used_gb,
        "mem_total_gb": mem_total_gb,
        "load_1m": load_1m,
        "cpu_count": cpu_count,
        "pressure": pressure,
        "sampled_at": time.time(),
    }


def compute_adaptive_concurrency(
    configured_max: int,
    resources: dict[str, Any] | None = None,
    *,
    adaptive_enabled: bool = False,
) -> dict[str, Any]:
    """Compute effective worker concurrency slots based on live CPU/RAM pressure."""
    cfg = max(1, min(int(configured_max or 1), 12))
    res = resources if isinstance(resources, dict) else sample_host_resources()
    pressure = str(res.get("pressure") or "ok")
    cpu = float(res.get("cpu_percent") or 0.0)
    mem = float(res.get("mem_percent") or 0.0)

    if not adaptive_enabled or cfg <= 1:
        return {
            "configured": cfg,
            "effective": cfg,
            "throttled": False,
            "pressure": pressure,
            "reason": "Adaptive guard disabled." if not adaptive_enabled else "Sequential 1x mode.",
        }

    if pressure == "high":
        return {
            "configured": cfg,
            "effective": 1,
            "throttled": True,
            "pressure": pressure,
            "reason": f"Throttled to 1x due to high host load (CPU {cpu:.0f}%, RAM {mem:.0f}%).",
        }
    if pressure == "warn":
        eff = max(1, cfg // 2)
        return {
            "configured": cfg,
            "effective": eff,
            "throttled": eff < cfg,
            "pressure": pressure,
            "reason": f"Scaled to {eff}x under moderate load (CPU {cpu:.0f}%, RAM {mem:.0f}%).",
        }
    return {
        "configured": cfg,
        "effective": cfg,
        "throttled": False,
        "pressure": pressure,
        "reason": f"Full {cfg}x capacity available (CPU {cpu:.0f}%, RAM {mem:.0f}%).",
    }
