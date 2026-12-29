"""Atomic, flock-guarded parser and writer for models.conf."""

from __future__ import annotations

import fcntl
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import VALID_CONF_EFFORTS, ModelAssignment

_ROLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def validate_model_entry(role: str, model: str, effort: str) -> tuple[str, str, str]:
    """Validate and normalize a (role, model, effort) entry for models.conf."""
    clean_role = (role or "").strip()
    if not clean_role or not _ROLE_RE.match(clean_role):
        raise ValueError(
            f"Invalid role '{role}'. Must match ^[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}$."
        )

    clean_model = (model or "").strip()
    if not clean_model or "|" in clean_model or _CTRL_CHARS_RE.search(clean_model):
        raise ValueError(
            "Model must be a non-empty single line without '|' or control characters."
        )

    clean_effort = (effort or "").strip()
    if clean_effort not in VALID_CONF_EFFORTS:
        raise ValueError(
            f"Invalid effort '{clean_effort}'. Allowed values: {list(VALID_CONF_EFFORTS)}"
        )

    return clean_role, clean_model, clean_effort


def load_models_conf(path: Path) -> dict[str, ModelAssignment]:
    """Parse models.conf into a mapping of role -> ModelAssignment."""
    conf_path = Path(path)
    result: dict[str, ModelAssignment] = {}
    if not conf_path.is_file():
        return result

    content = conf_path.read_text(encoding="utf-8", errors="replace")
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        role_part, val_part = stripped.split("=", 1)
        role = role_part.strip()
        raw = val_part.strip()
        if not role:
            continue
        if "|" in raw:
            model_part, effort_part = raw.split("|", 1)
            model = model_part.strip()
            effort = effort_part.strip()
        else:
            model = raw
            effort = ""
        result[role] = ModelAssignment(role=role, model=model, effort=effort)
    return result


def load_models_dict(path: Path) -> dict[str, dict[str, str]]:
    """Parse models.conf into plain dictionaries for JSON/UI consumption."""
    return {
        role: {
            "model": assignment.model,
            "effort": assignment.effort,
            "raw": assignment.raw,
        }
        for role, assignment in load_models_conf(path).items()
    }


def _normalize_updates(updates: Any) -> list[tuple[str, str, str]]:
    """Convert supported update shapes into validated (role, model, effort) tuples."""
    raw_items: list[tuple[str, str, str]] = []
    if isinstance(updates, dict):
        for role, value in updates.items():
            if isinstance(value, ModelAssignment):
                raw_items.append((str(role), value.model, value.effort))
            elif isinstance(value, dict):
                raw_items.append(
                    (
                        str(role),
                        str(value.get("model", "")),
                        str(value.get("effort", "")),
                    )
                )
            elif isinstance(value, (tuple, list)):
                if len(value) == 2:
                    raw_items.append((str(role), str(value[0]), str(value[1])))
                elif len(value) == 1:
                    raw_items.append((str(role), str(value[0]), ""))
                else:
                    raise ValueError(
                        f"Expected (model, effort) tuple for role '{role}', got {len(value)} items."
                    )
            else:
                raise ValueError(
                    f"Unsupported model update value for role '{role}': {type(value).__name__}"
                )
    elif isinstance(updates, (list, tuple)):
        for item in updates:
            if isinstance(item, ModelAssignment):
                raw_items.append((item.role, item.model, item.effort))
            elif isinstance(item, (tuple, list)) and len(item) == 3:
                raw_items.append((str(item[0]), str(item[1]), str(item[2])))
            else:
                raise ValueError(
                    "Each list update item must be a (role, model, effort) tuple or ModelAssignment."
                )
    else:
        raise ValueError(f"Unsupported updates type: {type(updates).__name__}")

    return [validate_model_entry(role, model, effort) for role, model, effort in raw_items]


def _atomic_write_lines(path: Path, lines: list[str]) -> None:
    """Atomically write lines to path with 0644 permissions using mkstemp + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        dir=str(path.parent),
        text=True,
    )
    try:
        payload = ("\n".join(lines) + "\n") if lines else ""
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
            tmp_fh.write(payload)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def save_models_conf(
    updates: Any,
    path: Path,
    lock_path: Path,
) -> dict[str, Any]:
    """Atomically update models.conf under LOCK_EX while preserving comments and unrelated lines."""
    validated = _normalize_updates(updates)
    conf_path = Path(path)
    lk_path = Path(lock_path)

    update_map: dict[str, tuple[str, str, str]] = {}
    for role, model, effort in validated:
        raw = f"{model}|{effort}" if effort else model
        update_map[role] = (model, effort, raw)

    conf_path.parent.mkdir(parents=True, exist_ok=True)
    lk_path.parent.mkdir(parents=True, exist_ok=True)

    with open(lk_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            existing_lines: list[str] = []
            if conf_path.is_file():
                existing_lines = conf_path.read_text(encoding="utf-8", errors="replace").splitlines()

            seen_updated: set[str] = set()
            out_lines: list[str] = []
            for line in existing_lines:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    key = stripped.split("=", 1)[0].strip()
                    if key in update_map:
                        if key not in seen_updated:
                            _, _, raw = update_map[key]
                            out_lines.append(f"{key}={raw}")
                            seen_updated.add(key)
                        continue
                out_lines.append(line)

            for role, (_, _, raw) in update_map.items():
                if role not in seen_updated:
                    out_lines.append(f"{role}={raw}")
                    seen_updated.add(role)

            _atomic_write_lines(conf_path, out_lines)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

    return {
        "ok": True,
        "path": str(conf_path),
        "updated_roles": list(update_map.keys()),
        "updated": {
            role: {"model": model, "effort": effort, "raw": raw}
            for role, (model, effort, raw) in update_map.items()
        },
        "count": len(update_map),
    }


def remove_role_from_models_conf(
    role: str,
    path: Path,
    lock_path: Path,
) -> bool:
    """Atomically remove a role entry from models.conf under LOCK_EX."""
    clean_role = (role or "").strip()
    if not clean_role or not _ROLE_RE.match(clean_role):
        raise ValueError(
            f"Invalid role '{role}'. Must match ^[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}$."
        )

    conf_path = Path(path)
    lk_path = Path(lock_path)
    lk_path.parent.mkdir(parents=True, exist_ok=True)

    removed = False
    with open(lk_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if not conf_path.is_file():
                return False
            existing_lines = conf_path.read_text(encoding="utf-8", errors="replace").splitlines()
            out_lines: list[str] = []
            for line in existing_lines:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    key = stripped.split("=", 1)[0].strip()
                    if key == clean_role:
                        removed = True
                        continue
                out_lines.append(line)
            if removed:
                _atomic_write_lines(conf_path, out_lines)
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    return removed
