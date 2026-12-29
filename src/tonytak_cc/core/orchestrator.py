"""Non-blocking subprocess orchestrator for agy chat, login, and worker dispatch."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import (
    WorkerStatus,
    extract_verification_url,
    redact_secrets,
    resolve_agy_model_arg,
)

_SAFE_ROLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SAFE_PROFILE_DIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,127}$")
_HOST_ROLES: frozenset[str] = frozenset({"", "altoy", "host"})

_XDG_WRAPPER_SCRIPT = '''#!/usr/bin/env python3
"""Temporary xdg-open wrapper that opens http/https URLs in a target Chrome profile."""
import os
import subprocess
import sys
from urllib.parse import urlparse

def main() -> int:
    if len(sys.argv) < 2:
        return 1
    url = sys.argv[1].strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return 2
    chrome_bin = os.environ.get("AGY_WRAP_CHROME_BIN", "").strip()
    profile_dir = os.environ.get("AGY_WRAP_CHROME_PROFILE", "Default").strip() or "Default"
    config_dir = os.environ.get("AGY_WRAP_CHROME_CONFIG", "").strip()
    host_home = os.environ.get("AGY_WRAP_HOST_HOME", "").strip()
    if not chrome_bin:
        return 127
    cmd = [chrome_bin, f"--profile-directory={profile_dir}"]
    if config_dir:
        cmd.append(f"--user-data-dir={config_dir}")
    cmd.append(url)
    env = os.environ.copy()
    if host_home:
        env["HOME"] = host_home
        env["XDG_CONFIG_HOME"] = os.path.join(host_home, ".config")
    for key in (
        "DBUS_SESSION_BUS_ADDRESS",
        "GNOME_KEYRING_CONTROL",
        "AGY_WRAP_CHROME_BIN",
        "AGY_WRAP_CHROME_PROFILE",
        "AGY_WRAP_CHROME_CONFIG",
        "AGY_WRAP_HOST_HOME",
    ):
        env.pop(key, None)
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''


def _terminate_process_group(proc: subprocess.Popen[str], grace_seconds: float = 3.0) -> None:
    """Terminate a subprocess and its entire process group (SIGTERM -> wait -> SIGKILL)."""
    try:
        pgid = os.getpgid(proc.pid)
    except (ProcessLookupError, OSError):
        return

    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, OSError):
        return

    try:
        proc.wait(timeout=grace_seconds)
        return
    except subprocess.TimeoutExpired:
        pass

    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        return

    try:
        proc.wait(timeout=2.0)
    except (subprocess.TimeoutExpired, OSError):
        pass


def _resolve_bin(preferred: str, fallback_name: str) -> str:
    candidate = (preferred or "").strip()
    if candidate:
        return candidate
    return shutil.which(fallback_name) or ""


def _resolve_chrome_bin(preferred: str = "") -> str:
    candidate = (preferred or "").strip()
    if candidate:
        return candidate
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def _redact_meta_dict(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            out[str(key)] = redact_secrets(value)
        elif isinstance(value, dict):
            out[str(key)] = _redact_meta_dict(value)
        else:
            out[str(key)] = value
    return out


def _write_meta_atomic(meta_path: Path, meta: dict[str, Any]) -> None:
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{meta_path.name}.",
        dir=str(meta_path.parent),
        text=True,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
            json.dump(meta, tmp_fh, ensure_ascii=False, indent=2)
            tmp_fh.flush()
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, meta_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_worker_status(lock_path: Path, meta_path: Path) -> WorkerStatus:
    """Non-destructively inspect whether a worker holds lock_path and parse meta_path JSON."""
    lk_path = Path(lock_path)
    mt_path = Path(meta_path)
    busy = False

    if lk_path.exists():
        try:
            with open(lk_path, "a+", encoding="utf-8") as fh:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    busy = True
                else:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            busy = False

    meta: dict[str, Any] = {}
    if busy and mt_path.is_file():
        try:
            loaded = json.loads(mt_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                meta = _redact_meta_dict(loaded)
        except (OSError, json.JSONDecodeError):
            meta = {}

    if not busy:
        return WorkerStatus(busy=False)

    raw_epoch = meta.get("started_epoch", 0.0)
    raw_pid = meta.get("pid", 0)
    try:
        started_epoch = float(raw_epoch)
    except (TypeError, ValueError):
        started_epoch = 0.0
    try:
        pid = int(raw_pid)
    except (TypeError, ValueError):
        pid = 0

    return WorkerStatus(
        busy=True,
        role=str(meta.get("role", "")),
        model=str(meta.get("model", "")),
        working_dir=str(meta.get("working_dir", "")),
        started_at=str(meta.get("started_at", "")),
        started_epoch=started_epoch,
        pid=pid,
        meta=meta,
    )


class ProcessRunner:
    """Non-blocking subprocess runner with line streaming, redaction, timeout, and cancellation."""

    def __init__(self) -> None:
        self._proc_lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    def terminate(self) -> None:
        """Request termination of the currently running subprocess group, if any."""
        with self._proc_lock:
            proc = self._proc
        if proc is not None:
            _terminate_process_group(proc)

    def run(
        self,
        cmd: list[str],
        *,
        cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
        on_line: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        """Run cmd without a shell, streaming redacted output lines until exit/cancel/timeout."""
        if not cmd or not isinstance(cmd, (list, tuple)) or not all(isinstance(c, str) for c in cmd):
            raise ValueError("cmd must be a non-empty list of strings.")

        started = time.monotonic()
        if cancel_event is not None and cancel_event.is_set():
            return {
                "ok": False,
                "stdout": "",
                "stderr": "Cancelled before start.",
                "returncode": None,
                "cancelled": True,
                "timed_out": False,
                "duration_seconds": 0.0,
            }

        try:
            proc = subprocess.Popen(
                list(cmd),
                cwd=str(cwd) if cwd is not None else None,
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
                "stdout": "",
                "stderr": redact_secrets(f"Failed to start command {cmd[0]}: {exc}"),
                "returncode": None,
                "cancelled": False,
                "timed_out": False,
                "duration_seconds": round(time.monotonic() - started, 3),
            }

        with self._proc_lock:
            self._proc = proc

        stdout_lines: list[str] = []
        stderr_lines: list[str] = []
        cb_lock = threading.Lock()

        def _pump(stream: Any, target: list[str]) -> None:
            if stream is None:
                return
            try:
                for raw_line in iter(stream.readline, ""):
                    clean = redact_secrets(raw_line.rstrip("\r\n"))
                    with cb_lock:
                        target.append(clean)
                        if on_line is not None:
                            try:
                                on_line(clean)
                            except Exception:
                                pass
            except (OSError, ValueError):
                pass
            finally:
                try:
                    stream.close()
                except OSError:
                    pass

        t_out = threading.Thread(target=_pump, args=(proc.stdout, stdout_lines), daemon=True)
        t_err = threading.Thread(target=_pump, args=(proc.stderr, stderr_lines), daemon=True)
        t_out.start()
        t_err.start()

        cancelled = False
        timed_out = False
        deadline = started + max(0.05, float(timeout))

        try:
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    _terminate_process_group(proc, grace_seconds=3.0)
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    _terminate_process_group(proc, grace_seconds=3.0)
                    break
                time.sleep(0.05)
        finally:
            t_out.join(timeout=2.0)
            t_err.join(timeout=2.0)
            with self._proc_lock:
                self._proc = None

        returncode = proc.returncode
        duration = round(time.monotonic() - started, 3)
        stdout_text = "\n".join(stdout_lines)
        stderr_text = "\n".join(stderr_lines)
        return {
            "ok": (not cancelled) and (not timed_out) and returncode == 0,
            "stdout": redact_secrets(stdout_text),
            "stderr": redact_secrets(stderr_text),
            "returncode": returncode,
            "cancelled": cancelled,
            "timed_out": timed_out,
            "duration_seconds": duration,
        }


def build_agy_chat_command(
    agy_bin: str,
    prompt: str,
    model: str = "",
    effort: str = "",
    continue_session: bool = False,
    conversation_id: str = "",
) -> list[str]:
    """Build argument list for invoking agy chat without a shell."""
    cmd = [agy_bin]
    cli_model, _ = resolve_agy_model_arg(model, effort)
    if cli_model:
        cmd.extend(["--model", cli_model])
    clean_conv = (conversation_id or "").strip()
    if clean_conv:
        cmd.extend(["--conversation", clean_conv])
    elif continue_session:
        cmd.append("--continue")
    cmd.extend(["-p", prompt])
    return cmd


def build_agy_login_command(agy_bin: str) -> list[str]:
    """Build argument list for invoking agy login."""
    return [agy_bin, "login"]


def build_role_env(
    role: str,
    profiles_dir: Path,
    host_home: Path | None = None,
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build an isolated environment dict for a team role or preserve host env for altoy/host."""
    env = os.environ.copy()
    clean_role = (role or "altoy").strip()
    resolved_host = Path(host_home) if host_home is not None else Path.home()

    if clean_role in _HOST_ROLES:
        env["HOME"] = str(resolved_host)
        env.setdefault("XDG_CONFIG_HOME", str(resolved_host / ".config"))
    else:
        if not _SAFE_ROLE_RE.match(clean_role):
            raise ValueError(f"Invalid role name '{role}'.")
        profile_home = Path(profiles_dir) / clean_role
        env["HOME"] = str(profile_home)
        env["XDG_CONFIG_HOME"] = str(profile_home / ".config")
        env["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
        env["GNOME_KEYRING_CONTROL"] = ""

    if extra_env:
        for key, value in extra_env.items():
            env[str(key)] = str(value)
    return env


def run_ai_prompt(
    agy_bin: str,
    prompt: str,
    model: str = "",
    effort: str = "",
    continue_session: bool = False,
    role: str = "altoy",
    profiles_dir: Path | None = None,
    on_line: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: int = 300,
    conversation_id: str = "",
) -> dict[str, Any]:
    """Run an AI prompt through agy CLI and return redacted structured output."""
    resolved_agy = _resolve_bin(agy_bin, "agy")
    if not resolved_agy:
        return {
            "ok": False,
            "output": "",
            "error": "agy binary not found.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "duration_seconds": 0.0,
        }
    if not (prompt or "").strip():
        return {
            "ok": False,
            "output": "",
            "error": "Prompt must be non-empty.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "duration_seconds": 0.0,
        }

    resolved_profiles = Path(profiles_dir) if profiles_dir is not None else Path.home() / ".agy-profiles"
    cmd = build_agy_chat_command(
        resolved_agy,
        prompt,
        model=model,
        effort=effort,
        continue_session=continue_session,
        conversation_id=conversation_id,
    )
    env = build_role_env(role, resolved_profiles)
    runner = ProcessRunner()
    res = runner.run(
        cmd,
        env=env,
        on_line=on_line,
        cancel_event=cancel_event,
        timeout=timeout,
    )

    error = res["stderr"].strip()
    if not res["ok"] and not error:
        if res["cancelled"]:
            error = "Prompt execution was cancelled."
        elif res["timed_out"]:
            error = f"Prompt execution timed out after {timeout}s."
        elif res["returncode"] is not None:
            error = f"agy exited with code {res['returncode']}."

    return {
        "ok": res["ok"],
        "output": res["stdout"].strip(),
        "error": redact_secrets(error),
        "returncode": res["returncode"],
        "cancelled": res["cancelled"],
        "timed_out": res["timed_out"],
        "duration_seconds": res["duration_seconds"],
    }


def run_agy_login(
    agy_bin: str,
    role: str,
    profiles_dir: Path,
    chrome_profile_dir: str = "Default",
    chrome_bin: str = "",
    chrome_config_dir: Path | None = None,
    on_line: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    """Run agy login with a temporary xdg-open wrapper bound to a Chrome profile directory."""
    resolved_agy = _resolve_bin(agy_bin, "agy")
    if not resolved_agy:
        return {
            "ok": False,
            "output": "",
            "error": "agy binary not found.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "needs_verification": False,
            "verification_url": "",
            "role": role,
            "chrome_profile_dir": chrome_profile_dir,
        }

    safe_profile_dir = (chrome_profile_dir or "Default").strip() or "Default"
    if not _SAFE_PROFILE_DIR_RE.match(safe_profile_dir) or ".." in safe_profile_dir:
        return {
            "ok": False,
            "output": "",
            "error": f"Invalid Chrome profile directory name: '{chrome_profile_dir}'.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "needs_verification": False,
            "verification_url": "",
            "role": role,
            "chrome_profile_dir": safe_profile_dir,
        }

    resolved_chrome = _resolve_chrome_bin(chrome_bin)
    wrapper_dir = Path(tempfile.mkdtemp(prefix="agy_xdg_wrap_"))
    verify_holder: dict[str, str] = {"url": ""}

    def _on_line_scan(line: str) -> None:
        if not verify_holder["url"]:
            found = extract_verification_url(line)
            if found:
                verify_holder["url"] = found
        if on_line is not None:
            on_line(line)

    try:
        wrapper_path = wrapper_dir / "xdg-open"
        wrapper_path.write_text(_XDG_WRAPPER_SCRIPT, encoding="utf-8")
        os.chmod(wrapper_path, stat.S_IRWXU)

        existing_path = os.environ.get("PATH", "")
        extra_env: dict[str, str] = {
            "PATH": f"{wrapper_dir}:{existing_path}" if existing_path else str(wrapper_dir),
            "BROWSER": str(wrapper_path),
            "AGY_WRAP_CHROME_BIN": resolved_chrome,
            "AGY_WRAP_CHROME_PROFILE": safe_profile_dir,
            "AGY_WRAP_HOST_HOME": str(Path.home()),
        }
        if chrome_config_dir is not None:
            extra_env["AGY_WRAP_CHROME_CONFIG"] = str(Path(chrome_config_dir))

        env = build_role_env(role, Path(profiles_dir), extra_env=extra_env)
        runner = ProcessRunner()
        res = runner.run(
            build_agy_login_command(resolved_agy),
            env=env,
            on_line=_on_line_scan,
            cancel_event=cancel_event,
            timeout=timeout,
        )
    finally:
        shutil.rmtree(wrapper_dir, ignore_errors=True)

    verify_url = verify_holder["url"]
    if not verify_url:
        verify_url = extract_verification_url(res["stdout"] + "\n" + res["stderr"])

    needs_verification = bool(verify_url)
    error = res["stderr"].strip()
    if not res["ok"] and not error:
        if res["cancelled"]:
            error = "Login cancelled."
        elif res["timed_out"]:
            error = f"Login timed out after {timeout}s."
        elif needs_verification:
            error = "Account verification required."
        elif res["returncode"] is not None:
            error = f"agy login exited with code {res['returncode']}."

    return {
        "ok": res["ok"] and not needs_verification,
        "output": res["stdout"].strip(),
        "error": redact_secrets(error),
        "returncode": res["returncode"],
        "cancelled": res["cancelled"],
        "timed_out": res["timed_out"],
        "needs_verification": needs_verification,
        "verification_url": verify_url,
        "role": role,
        "chrome_profile_dir": safe_profile_dir,
        "duration_seconds": res["duration_seconds"],
    }


def run_worker_task(
    role: str,
    task: str,
    profiles_dir: Path,
    agy_bin: str = "",
    model: str = "",
    effort: str = "",
    working_dir: Path | str | None = None,
    on_line: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: int = 600,
    lock_path: Path | None = None,
    meta_path: Path | None = None,
) -> dict[str, Any]:
    """Execute a worker task under an optional exclusive flock with atomic .meta lifecycle."""
    clean_role = (role or "").strip()
    if not clean_role or not _SAFE_ROLE_RE.match(clean_role):
        return {
            "ok": False,
            "role": clean_role,
            "busy": False,
            "output": "",
            "error": f"Invalid worker role '{role}'.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "duration_seconds": 0.0,
        }
    if not (task or "").strip():
        return {
            "ok": False,
            "role": clean_role,
            "busy": False,
            "output": "",
            "error": "Task must be non-empty.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "duration_seconds": 0.0,
        }

    resolved_agy = _resolve_bin(agy_bin, "agy")
    if not resolved_agy:
        return {
            "ok": False,
            "role": clean_role,
            "busy": False,
            "output": "",
            "error": "agy binary not found.",
            "returncode": None,
            "cancelled": False,
            "timed_out": False,
            "duration_seconds": 0.0,
        }

    cmd = [resolved_agy, "--dangerously-skip-permissions"]
    clean_model, clean_effort = resolve_agy_model_arg(model, effort)
    if clean_model:
        cmd.extend(["--model", clean_model])
    cmd.extend(["-p", task])

    cwd_path = Path(working_dir) if working_dir is not None else None
    env = build_role_env(clean_role, Path(profiles_dir), extra_env={"AGY_WORKER_ACTIVE": "1"})

    lock_fh = None
    lk_path = Path(lock_path) if lock_path is not None else None
    mt_path = Path(meta_path) if meta_path is not None else None
    wrote_meta = False

    try:
        if lk_path is not None:
            lk_path.parent.mkdir(parents=True, exist_ok=True)
            lock_fh = open(lk_path, "a+", encoding="utf-8")
            try:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                active = (
                    read_worker_status(lk_path, mt_path)
                    if mt_path is not None
                    else WorkerStatus(busy=True)
                )
                return {
                    "ok": False,
                    "role": clean_role,
                    "busy": True,
                    "output": "",
                    "error": "Another worker is currently running.",
                    "active_worker": {
                        "role": active.role,
                        "model": active.model,
                        "working_dir": active.working_dir,
                        "started_at": active.started_at,
                        "pid": active.pid,
                    },
                    "returncode": None,
                    "cancelled": False,
                    "timed_out": False,
                    "duration_seconds": 0.0,
                }

        if mt_path is not None:
            meta = {
                "role": clean_role,
                "model": redact_secrets(clean_model),
                "effort": clean_effort,
                "working_dir": str(cwd_path) if cwd_path is not None else "",
                "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "started_epoch": time.time(),
                "pid": os.getpid(),
            }
            _write_meta_atomic(mt_path, meta)
            wrote_meta = True

        runner = ProcessRunner()
        res = runner.run(
            cmd,
            cwd=cwd_path,
            env=env,
            on_line=on_line,
            cancel_event=cancel_event,
            timeout=timeout,
        )
    finally:
        # Remove only .meta; never unlink the worker .lock file.
        if wrote_meta and mt_path is not None:
            try:
                if mt_path.exists():
                    mt_path.unlink()
            except OSError:
                pass
        if lock_fh is not None:
            try:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                lock_fh.close()
            except OSError:
                pass

    error = res["stderr"].strip()
    if not res["ok"] and not error:
        if res["cancelled"]:
            error = "Worker task cancelled."
        elif res["timed_out"]:
            error = f"Worker task timed out after {timeout}s."
        elif res["returncode"] is not None:
            error = f"Worker exited with code {res['returncode']}."

    return {
        "ok": res["ok"],
        "role": clean_role,
        "model": redact_secrets(clean_model),
        "effort": clean_effort,
        "working_dir": str(cwd_path) if cwd_path is not None else "",
        "busy": False,
        "output": res["stdout"].strip(),
        "error": redact_secrets(error),
        "returncode": res["returncode"],
        "cancelled": res["cancelled"],
        "timed_out": res["timed_out"],
        "duration_seconds": res["duration_seconds"],
    }
