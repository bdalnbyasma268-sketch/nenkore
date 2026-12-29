"""Portable XDG configuration, binary discovery, and atomic settings storage."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import ALLOWED_EFFORTS, AppSettings, default_chrome_config_dir

APP_SLUG = "tonytak-control-center"
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_VALID_THEMES = frozenset({"dark", "light"})
_MIN_POLL_MS = 500
_MAX_POLL_MS = 60_000


def _xdg_base(env_var: str, fallback_parts: tuple[str, ...]) -> Path:
    raw = (os.environ.get(env_var) or "").strip()
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return candidate
    return Path.home().joinpath(*fallback_parts)


def get_xdg_config_dir() -> Path:
    """Return the XDG config directory for tonytak Control Center."""
    return _xdg_base("XDG_CONFIG_HOME", (".config",)) / APP_SLUG


def get_xdg_data_dir() -> Path:
    """Return the XDG data directory for tonytak Control Center."""
    return _xdg_base("XDG_DATA_HOME", (".local", "share")) / APP_SLUG


def _is_executable(path: Path) -> bool:
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def _detect_binary(
    preferred: str,
    names: tuple[str, ...],
    extra_candidates: tuple[Path, ...],
) -> str:
    clean_pref = (preferred or "").strip()
    if clean_pref and not _CTRL_CHARS_RE.search(clean_pref):
        pref_path = Path(clean_pref).expanduser()
        if _is_executable(pref_path):
            return str(pref_path)
        found_pref = shutil.which(clean_pref)
        if found_pref:
            return found_pref

    for name in names:
        found = shutil.which(name)
        if found:
            return found

    for candidate in extra_candidates:
        if _is_executable(candidate):
            return str(candidate)

    return ""


def detect_agy_bin(preferred: str = "") -> str:
    """Locate an executable `agy` CLI binary across Linux, Windows, and macOS."""
    home = Path.home()
    extra: list[Path] = [
        home / ".local" / "bin" / "agy",
        Path("/opt/homebrew/bin/agy"),
        Path("/usr/local/bin/agy"),
        Path("/usr/bin/agy"),
    ]
    if sys.platform.startswith("win"):
        local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        extra = [
            local_app / "Programs" / "antigravity" / "agy.exe",
            appdata / "npm" / "agy.cmd",
            home / ".local" / "bin" / "agy.exe",
            *extra,
        ]
    return _detect_binary(
        preferred,
        names=("agy", "agy.exe", "agy.cmd") if sys.platform.startswith("win") else ("agy",),
        extra_candidates=tuple(extra),
    )


def detect_chrome_bin(preferred: str = "") -> str:
    """Locate an executable Google Chrome, Chromium, or Edge binary on Linux, Windows, or macOS."""
    home = Path.home()
    if sys.platform.startswith("win"):
        prog = Path(os.environ.get("PROGRAMFILES") or r"C:\Program Files")
        prog86 = Path(os.environ.get("PROGRAMFILES(X86)") or r"C:\Program Files (x86)")
        local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        return _detect_binary(
            preferred,
            names=("chrome.exe", "chrome", "msedge.exe"),
            extra_candidates=(
                prog / "Google" / "Chrome" / "Application" / "chrome.exe",
                prog86 / "Google" / "Chrome" / "Application" / "chrome.exe",
                local_app / "Google" / "Chrome" / "Application" / "chrome.exe",
                prog / "Chromium" / "Application" / "chrome.exe",
                prog86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                prog / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            ),
        )
    if sys.platform == "darwin":
        return _detect_binary(
            preferred,
            names=("google-chrome", "chromium"),
            extra_candidates=(
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                home / "Applications" / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome",
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ),
        )
    return _detect_binary(
        preferred,
        names=("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"),
        extra_candidates=(
            Path("/usr/bin/google-chrome"),
            Path("/usr/bin/google-chrome-stable"),
            Path("/usr/bin/chromium"),
            Path("/usr/bin/chromium-browser"),
            Path("/snap/bin/chromium"),
            Path("/usr/bin/microsoft-edge"),
        ),
    )


def detect_group_bin(preferred: str = "") -> str:
    """Locate an executable team `group` chat helper binary."""
    home = Path.home()
    return _detect_binary(
        preferred,
        names=("group",),
        extra_candidates=(
            home / ".local" / "bin" / "group",
            Path("/usr/local/bin/group"),
        ),
    )


def _expand_path(value: Any, default: Path) -> Path:
    if isinstance(value, Path):
        return value.expanduser()
    if isinstance(value, str) and value.strip() and not _CTRL_CHARS_RE.search(value):
        return Path(value.strip()).expanduser()
    return default


def _clean_role_chrome_map(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key, val in raw.items():
        if not isinstance(key, str) or not isinstance(val, str):
            continue
        role = key.strip()
        profile = val.strip()
        if not role or not profile:
            continue
        if _CTRL_CHARS_RE.search(role) or _CTRL_CHARS_RE.search(profile):
            continue
        cleaned[role] = profile
    return cleaned


def settings_to_dict(settings: AppSettings) -> dict[str, Any]:
    """Serialize AppSettings into a portable JSON-compatible dictionary."""
    return {
        "profiles_dir": str(settings.profiles_dir),
        "agy_bin": str(settings.agy_bin or ""),
        "chrome_config_dir": str(settings.chrome_config_dir),
        "chrome_bin": str(settings.chrome_bin or ""),
        "group_bin": str(settings.group_bin or ""),
        "config_dir": str(settings.config_dir),
        "data_dir": str(settings.data_dir),
        "theme": settings.theme if settings.theme in _VALID_THEMES else "dark",
        "poll_interval_ms": int(settings.poll_interval_ms),
        "default_chat_sender": str(settings.default_chat_sender or "admin"),
        "default_ai_model": str(settings.default_ai_model or "Gemini Hydrogen"),
        "default_ai_effort": settings.default_ai_effort if settings.default_ai_effort in ALLOWED_EFFORTS else "High",
        "worker_lock_path": str(settings.worker_lock_path),
        "worker_meta_path": str(settings.worker_meta_path),
        "models_lock_path": str(settings.models_lock_path),
        "group_lock_path": str(settings.group_lock_path),
        "role_chrome_map": dict(settings.role_chrome_map),
    }


def settings_from_dict(data: dict[str, Any]) -> AppSettings:
    """Construct validated AppSettings from a dictionary, filling XDG defaults."""
    if not isinstance(data, dict):
        data = {}

    default_cfg_dir = get_xdg_config_dir()
    default_data_dir = get_xdg_data_dir()
    default_chrome_cfg = default_chrome_config_dir()
    defaults = AppSettings(
        config_dir=default_cfg_dir,
        data_dir=default_data_dir,
        chrome_config_dir=default_chrome_cfg,
    )

    raw_theme = str(data.get("theme") or defaults.theme).strip().lower()
    theme = raw_theme if raw_theme in _VALID_THEMES else "dark"

    raw_poll = data.get("poll_interval_ms", defaults.poll_interval_ms)
    try:
        poll_interval_ms = int(raw_poll)
    except (TypeError, ValueError):
        poll_interval_ms = defaults.poll_interval_ms
    poll_interval_ms = max(_MIN_POLL_MS, min(_MAX_POLL_MS, poll_interval_ms))

    raw_effort = str(data.get("default_ai_effort") or defaults.default_ai_effort).strip()
    effort = raw_effort if raw_effort in ALLOWED_EFFORTS else defaults.default_ai_effort

    raw_sender = str(data.get("default_chat_sender") or defaults.default_chat_sender).strip()
    if not raw_sender or _CTRL_CHARS_RE.search(raw_sender):
        raw_sender = defaults.default_chat_sender

    raw_model = str(data.get("default_ai_model") or defaults.default_ai_model).strip()
    if not raw_model or _CTRL_CHARS_RE.search(raw_model):
        raw_model = defaults.default_ai_model

    return AppSettings(
        profiles_dir=_expand_path(data.get("profiles_dir"), defaults.profiles_dir),
        agy_bin=str(data.get("agy_bin") or "").strip(),
        chrome_config_dir=_expand_path(data.get("chrome_config_dir"), defaults.chrome_config_dir),
        chrome_bin=str(data.get("chrome_bin") or "").strip(),
        group_bin=str(data.get("group_bin") or "").strip(),
        config_dir=_expand_path(data.get("config_dir"), default_cfg_dir),
        data_dir=_expand_path(data.get("data_dir"), default_data_dir),
        theme=theme,
        poll_interval_ms=poll_interval_ms,
        default_chat_sender=raw_sender,
        default_ai_model=raw_model,
        default_ai_effort=effort,
        worker_lock_path=_expand_path(data.get("worker_lock_path"), defaults.worker_lock_path),
        worker_meta_path=_expand_path(data.get("worker_meta_path"), defaults.worker_meta_path),
        models_lock_path=_expand_path(data.get("models_lock_path"), defaults.models_lock_path),
        group_lock_path=_expand_path(data.get("group_lock_path"), defaults.group_lock_path),
        role_chrome_map=_clean_role_chrome_map(data.get("role_chrome_map")),
    )


def load_settings(settings_path: Path | None = None) -> AppSettings:
    """Load settings from JSON, falling back cleanly to XDG defaults on errors."""
    target = Path(settings_path).expanduser() if settings_path is not None else get_xdg_config_dir() / "settings.json"
    if not target.is_file():
        return settings_from_dict({})
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return settings_from_dict({})
    if not isinstance(payload, dict):
        return settings_from_dict({})
    return settings_from_dict(payload)


def save_settings(settings: AppSettings, settings_path: Path | None = None) -> Path:
    """Atomically write settings JSON with owner-only permissions (0o600)."""
    target = Path(settings_path).expanduser() if settings_path is not None else settings.settings_file_path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = settings_to_dict(settings)

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        dir=str(target.parent),
        text=True,
    )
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
