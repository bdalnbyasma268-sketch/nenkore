"""Google Chrome profile discovery, safe URL launching, and role directory linking."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from tonytak_cc.core.accounts import extract_profile_email, is_valid_email
from tonytak_cc.core.config import detect_chrome_bin
from tonytak_cc.core.interfaces import PRIMARY_ROLES, ChromeProfile, redact_secrets

_ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_PROFILE_NUM_RE = re.compile(r"^Profile\s+(\d+)$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_RESERVED_ROLE_NAMES = frozenset({"archive", "__pycache__"})
_ALLOWED_SCHEMES = frozenset({"http", "https"})
_SAFE_SHARED_REL_PATHS = (
    Path(".local") / "bin" / "group",
    Path(".config") / "fontconfig",
    Path(".config") / "mimeapps.list",
)


def _default_chrome_config_dir() -> Path:
    raw = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return candidate / "google-chrome"
    return Path.home() / ".config" / "google-chrome"


def _profile_sort_key(profile_dir: str) -> tuple[int, int, str]:
    if profile_dir == "Default":
        return (0, 0, profile_dir)
    match = _PROFILE_NUM_RE.match(profile_dir)
    if match:
        return (1, int(match.group(1)), profile_dir)
    return (2, 0, profile_dir.lower())


def _is_valid_profile_dir_name(name: str) -> bool:
    clean = (name or "").strip()
    if not clean or clean in (".", ".."):
        return False
    if "/" in clean or "\\" in clean or ".." in clean or _CTRL_CHARS_RE.search(clean):
        return False
    return True


def _validate_http_url(url: str) -> tuple[bool, str]:
    clean = (url or "").strip()
    if not clean or _CTRL_CHARS_RE.search(clean):
        return False, "URL is empty or contains control characters."
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return False, f"Rejected URL scheme {parsed.scheme!r}; only http and https are allowed."
    if not parsed.netloc:
        return False, "URL must include a valid host."
    return True, clean


def _index_role_emails(profiles_dir: Path | None) -> dict[str, str]:
    if profiles_dir is None or not Path(profiles_dir).is_dir():
        return {}
    base = Path(profiles_dir)
    try:
        entries = [
            entry
            for entry in base.iterdir()
            if entry.is_dir() and not entry.name.startswith(".") and entry.name not in _RESERVED_ROLE_NAMES
        ]
    except OSError:
        return {}

    priority = {role: idx for idx, role in enumerate(PRIMARY_ROLES)}
    entries.sort(key=lambda item: (priority.get(item.name, len(priority)), item.name.lower()))

    email_to_role: dict[str, str] = {}
    for entry in entries:
        email = extract_profile_email(entry)
        if email and email not in email_to_role:
            email_to_role[email] = entry.name
    return email_to_role


def discover_chrome_profiles(
    chrome_config_dir: Path | None = None,
    profiles_dir: Path | None = None,
    role_chrome_map: dict[str, str] | None = None,
) -> list[ChromeProfile]:
    """Read Chrome `Local State` metadata safely and match against role profiles."""
    cfg_dir = Path(chrome_config_dir).expanduser() if chrome_config_dir is not None else _default_chrome_config_dir()
    local_state = cfg_dir / "Local State"
    if not local_state.is_file():
        return []

    try:
        payload = json.loads(local_state.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return []

    if not isinstance(payload, dict):
        return []
    profile_section = payload.get("profile")
    if not isinstance(profile_section, dict):
        return []
    info_cache = profile_section.get("info_cache")
    if not isinstance(info_cache, dict):
        return []

    explicit_map: dict[str, str] = {}
    for role_name, prof_dir in (role_chrome_map or {}).items():
        r_clean = str(role_name or "").strip()
        p_clean = str(prof_dir or "").strip()
        if r_clean and p_clean and p_clean not in explicit_map:
            explicit_map[p_clean] = r_clean

    email_to_role = _index_role_emails(profiles_dir)

    profiles: list[ChromeProfile] = []
    for raw_dir, info in info_cache.items():
        dir_name = str(raw_dir or "").strip()
        if not _is_valid_profile_dir_name(dir_name) or not isinstance(info, dict):
            continue

        raw_email = str(info.get("user_name") or "").strip().lower()
        email = raw_email if is_valid_email(raw_email) else ""
        display_name = str(info.get("name") or info.get("gaia_given_name") or dir_name).strip()
        gaia_name = str(info.get("gaia_name") or "").strip()
        raw_tier = info.get("ai_subscription_tier")
        tier = redact_secrets(str(raw_tier).strip()) if isinstance(raw_tier, (str, int, float)) else ""

        linked_role = explicit_map.get(dir_name, "")
        if not linked_role and email:
            linked_role = email_to_role.get(email, "")
        state = "active" if linked_role else "unlinked_chrome"

        profiles.append(
            ChromeProfile(
                profile_dir=dir_name,
                display_name=display_name,
                email=email,
                gaia_name=gaia_name,
                ai_subscription_tier=tier,
                chrome_config_dir=str(cfg_dir),
                linked_role=linked_role,
                state=state,
            )
        )

    profiles.sort(key=lambda item: _profile_sort_key(item.profile_dir))
    return profiles


def open_url_in_chrome(
    url: str,
    profile_dir: str = "Default",
    chrome_bin: str = "",
    chrome_config_dir: Path | None = None,
) -> dict[str, Any]:
    """Open an http/https URL inside a specific Chrome profile without shell=True."""
    ok_url, url_or_err = _validate_http_url(url)
    if not ok_url:
        return {"ok": False, "error": url_or_err}

    clean_profile = (profile_dir or "Default").strip()
    if not _is_valid_profile_dir_name(clean_profile):
        return {"ok": False, "error": f"Invalid Chrome profile directory: {profile_dir!r}"}

    resolved_chrome = detect_chrome_bin(chrome_bin)
    if not resolved_chrome:
        return {"ok": False, "error": "Google Chrome or Chromium executable not found."}

    cmd = [resolved_chrome]
    if chrome_config_dir is not None:
        cfg_resolved = Path(chrome_config_dir).expanduser().resolve()
        if cfg_resolved != _default_chrome_config_dir().resolve():
            cmd.append(f"--user-data-dir={cfg_resolved}")
    cmd.append(f"--profile-directory={clean_profile}")
    cmd.append(url_or_err)

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to launch Chrome: {exc}")}

    return {
        "ok": True,
        "pid": proc.pid,
        "chrome_bin": resolved_chrome,
        "profile_dir": clean_profile,
        "url": url_or_err,
    }


def _render_xdg_open_script(config: dict[str, Any]) -> str:
    config_json = json.dumps(config)
    return (
        f"#!{sys.executable}\n"
        "import json\n"
        "import os\n"
        "import subprocess\n"
        "import sys\n"
        "from urllib.parse import urlparse\n"
        "\n"
        f"CFG = json.loads({config_json!r})\n"
        "\n"
        "def main() -> int:\n"
        "    if len(sys.argv) < 2:\n"
        "        return 1\n"
        "    url = sys.argv[1].strip()\n"
        "    parsed = urlparse(url)\n"
        "    if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:\n"
        "        return 1\n"
        "    chrome = CFG['chrome_bin']\n"
        "    if not chrome:\n"
        "        return 127\n"
        "    cmd = [chrome]\n"
        "    if CFG.get('custom_user_data_dir'):\n"
        "        cmd.append('--user-data-dir=' + CFG['custom_user_data_dir'])\n"
        "    cmd.append('--profile-directory=' + CFG['profile_dir'])\n"
        "    cmd.append(url)\n"
        "    env = os.environ.copy()\n"
        "    env.pop('DBUS_SESSION_BUS_ADDRESS', None)\n"
        "    env.pop('GNOME_KEYRING_CONTROL', None)\n"
        "    env['HOME'] = CFG['host_home']\n"
        "    env['XDG_CONFIG_HOME'] = CFG['host_xdg_config']\n"
        "    subprocess.Popen(\n"
        "        cmd,\n"
        "        env=env,\n"
        "        stdin=subprocess.DEVNULL,\n"
        "        stdout=subprocess.DEVNULL,\n"
        "        stderr=subprocess.DEVNULL,\n"
        "        start_new_session=True,\n"
        "    )\n"
        "    return 0\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(main())\n"
    )


def build_chrome_xdg_wrapper(
    target_profile_dir: str,
    chrome_bin: str = "",
    chrome_config_dir: Path | None = None,
    wrapper_dir: Path | None = None,
) -> Path:
    """Create a temporary executable `xdg-open` wrapper targeting one Chrome profile."""
    clean_profile = (target_profile_dir or "Default").strip()
    if not _is_valid_profile_dir_name(clean_profile):
        raise ValueError(f"Invalid Chrome profile directory: {target_profile_dir!r}")

    resolved_chrome = detect_chrome_bin(chrome_bin)
    custom_dir = ""
    if chrome_config_dir is not None:
        cfg_resolved = Path(chrome_config_dir).expanduser().resolve()
        if cfg_resolved != _default_chrome_config_dir().resolve():
            custom_dir = str(cfg_resolved)

    target_dir = Path(wrapper_dir) if wrapper_dir is not None else Path(tempfile.mkdtemp(prefix="tonytak_chrome_xdg_"))
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target_dir, 0o700)
    except OSError:
        pass

    host_home = str(Path.home())
    host_xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip() or str(Path.home() / ".config")
    config = {
        "chrome_bin": resolved_chrome,
        "profile_dir": clean_profile,
        "custom_user_data_dir": custom_dir,
        "host_home": host_home,
        "host_xdg_config": host_xdg,
    }
    wrapper_file = target_dir / "xdg-open"
    wrapper_file.write_text(_render_xdg_open_script(config), encoding="utf-8")
    os.chmod(wrapper_file, 0o755)
    return target_dir


@contextmanager
def chrome_wrapper_env(
    target_profile_dir: str,
    chrome_bin: str = "",
    chrome_config_dir: Path | None = None,
    base_env: dict[str, str] | None = None,
) -> Iterator[dict[str, str]]:
    """Context manager yielding an env dict with a temporary Chrome-bound `xdg-open`."""
    wrapper_dir = build_chrome_xdg_wrapper(
        target_profile_dir=target_profile_dir,
        chrome_bin=chrome_bin,
        chrome_config_dir=chrome_config_dir,
    )
    try:
        env = dict(base_env) if base_env is not None else os.environ.copy()
        existing_path = env.get("PATH", "")
        env["PATH"] = f"{wrapper_dir}:{existing_path}" if existing_path else str(wrapper_dir)
        env["BROWSER"] = str(wrapper_dir / "xdg-open")
        yield env
    finally:
        shutil.rmtree(wrapper_dir, ignore_errors=True)


def _validate_role_name(role: str) -> str:
    clean = (role or "").strip()
    if not clean or clean in _RESERVED_ROLE_NAMES or not _ROLE_NAME_RE.fullmatch(clean):
        raise ValueError(f"Invalid role name: {role!r}")
    return clean


def link_role_profile(
    role: str,
    profiles_dir: Path,
    host_home: Path | None = None,
) -> Path:
    """Create an isolated role directory with safe read-only symlinks if absent."""
    clean_role = _validate_role_name(role)
    base = Path(profiles_dir).expanduser()
    base.mkdir(parents=True, exist_ok=True)
    base_resolved = base.resolve()

    role_dir = base / clean_role
    if not role_dir.resolve().is_relative_to(base_resolved) or role_dir.resolve() == base_resolved:
        raise ValueError(f"Refusing to create role directory outside {base_resolved}.")

    role_dir.mkdir(parents=True, exist_ok=True)
    (role_dir / ".config").mkdir(parents=True, exist_ok=True)
    (role_dir / ".local" / "bin").mkdir(parents=True, exist_ok=True)

    shared_root = Path(host_home).expanduser() if host_home is not None else Path.home()
    if shared_root.is_dir() and shared_root.resolve() != role_dir.resolve():
        for rel_path in _SAFE_SHARED_REL_PATHS:
            src = shared_root / rel_path
            dst = role_dir / rel_path
            if src.exists() and not dst.exists() and not dst.is_symlink():
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(src, dst)

    return role_dir


def unlink_role_profile(
    role: str,
    profiles_dir: Path,
    delete_files: bool = False,
) -> dict[str, Any]:
    """Safely archive or delete a role directory strictly inside `profiles_dir`."""
    try:
        clean_role = _validate_role_name(role)
    except ValueError as exc:
        return {"ok": False, "role": role, "error": str(exc)}

    base = Path(profiles_dir).expanduser()
    if not base.exists():
        return {"ok": False, "role": clean_role, "error": f"Profiles directory not found: {base}"}

    base_resolved = base.resolve()
    home_resolved = Path.home().resolve()
    target = base / clean_role
    if not target.exists() and not target.is_symlink():
        return {"ok": False, "role": clean_role, "error": f"Role profile not found: {clean_role}"}

    target_resolved = target.resolve()
    if target_resolved == base_resolved or not target_resolved.is_relative_to(base_resolved):
        return {"ok": False, "role": clean_role, "error": "Refusing to unlink path outside profiles_dir."}
    if target_resolved == home_resolved or home_resolved.is_relative_to(target_resolved):
        return {"ok": False, "role": clean_role, "error": "Refusing to touch host home directory."}

    if delete_files:
        if target.is_symlink():
            target.unlink()
        else:
            shutil.rmtree(target)
        return {"ok": True, "role": clean_role, "action": "deleted", "path": str(target)}

    archive_root = base / "archive"
    archive_root.mkdir(parents=True, exist_ok=True)
    archive_resolved = archive_root.resolve()
    if not archive_resolved.is_relative_to(base_resolved):
        return {"ok": False, "role": clean_role, "error": "Refusing to archive outside profiles_dir."}

    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = archive_root / f"{clean_role}_{stamp}"
    counter = 1
    while dest.exists() or dest.is_symlink():
        dest = archive_root / f"{clean_role}_{stamp}_{counter}"
        counter += 1

    shutil.move(str(target), str(dest))
    return {
        "ok": True,
        "role": clean_role,
        "action": "archived",
        "path": str(target),
        "archive_path": str(dest),
    }
