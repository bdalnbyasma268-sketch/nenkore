"""Cross-platform OS compatibility helpers (Linux · Windows · macOS).

Provides unified file locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows)
and process-tree termination (`os.killpg` on POSIX, `proc.terminate/kill` on Windows)
so every NenKore core module runs natively on Linux, Windows, and macOS.
"""

from __future__ import annotations

import os
import signal
import subprocess
from typing import Any

try:
    import fcntl as _fcntl
except ImportError:  # Windows
    _fcntl = None

try:
    import msvcrt as _msvcrt
except ImportError:  # POSIX
    _msvcrt = None


def flock_acquire(fh: Any, *, exclusive: bool = True, nonblocking: bool = False) -> None:
    """Acquire an advisory file lock cross-platform.

    Raises `BlockingIOError` when `nonblocking=True` and the lock is already held.
    """
    fd = fh.fileno() if hasattr(fh, "fileno") else int(fh)
    if _fcntl is not None:
        flags = _fcntl.LOCK_EX if exclusive else _fcntl.LOCK_SH
        if nonblocking:
            flags |= _fcntl.LOCK_NB
        _fcntl.flock(fd, flags)
        return

    if _msvcrt is not None:
        if hasattr(fh, "seek"):
            try:
                fh.seek(0)
            except OSError:
                pass
        mode = _msvcrt.LK_NBLCK if nonblocking else _msvcrt.LK_LOCK
        try:
            _msvcrt.locking(fd, mode, 1)
        except OSError as exc:
            if nonblocking:
                raise BlockingIOError(str(exc)) from exc
            raise


def flock_release(fh: Any) -> None:
    """Release a previously acquired advisory file lock."""
    fd = fh.fileno() if hasattr(fh, "fileno") else int(fh)
    if _fcntl is not None:
        try:
            _fcntl.flock(fd, _fcntl.LOCK_UN)
        except OSError:
            pass
        return

    if _msvcrt is not None:
        if hasattr(fh, "seek"):
            try:
                fh.seek(0)
            except OSError:
                pass
        try:
            _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


def terminate_process_tree(proc: subprocess.Popen[Any] | None, grace_seconds: float = 3.0) -> None:
    """Gracefully terminate a subprocess and its process group across POSIX & Windows."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return

    has_pg = hasattr(os, "getpgid") and hasattr(os, "killpg")
    if has_pg:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except (ProcessLookupError, OSError):
            try:
                proc.terminate()
            except OSError:
                return
    else:
        try:
            proc.terminate()
        except OSError:
            return

    try:
        proc.wait(timeout=grace_seconds)
        return
    except subprocess.TimeoutExpired:
        pass
    except OSError:
        return

    sigkill = getattr(signal, "SIGKILL", None)
    if has_pg and sigkill is not None:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, sigkill)
        except (ProcessLookupError, OSError):
            try:
                proc.kill()
            except OSError:
                return
    else:
        try:
            proc.kill()
        except OSError:
            return

    try:
        proc.wait(timeout=2.0)
    except (subprocess.TimeoutExpired, OSError):
        pass
