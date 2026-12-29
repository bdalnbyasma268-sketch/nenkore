"""Portable MCP configuration inspection and facade over ChatBus, models_store, and worker status."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.interfaces import redact_secrets
from tonytak_cc.core.models_store import load_models_dict, save_models_conf
from tonytak_cc.core.orchestrator import read_worker_status

_DEFAULT_WORKER_LOCK = Path("/tmp/agy_team_worker.lock")
_DEFAULT_WORKER_META = Path("/tmp/agy_team_worker.meta")
_SENSITIVE_KEY_RE = re.compile(r"(?i)(token|secret|key|password|auth|credential|cookie|bearer)")
_SAFE_MCP_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ALLOWED_RULE_FILENAMES = frozenset({"COMPANY_RULES.md", "AGENTS.md", "GEMINI.md"})


def resolve_mcp_config_path(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return Path(config_path).expanduser()
    candidates = (
        Path.home() / ".gemini" / "config" / "mcp_config.json",
        Path.home() / ".gemini" / "antigravity" / "mcp_config.json",
        Path.home() / ".gemini" / "antigravity-cli" / "mcp_config.json",
    )
    return next((p for p in candidates if p.is_file()), candidates[0])


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _load_raw_mcp_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"mcpServers": {}, "disabledMcpServers": {}}
    raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(raw, dict):
        return {"mcpServers": {}, "disabledMcpServers": {}}
    if not isinstance(raw.get("mcpServers"), dict):
        raw["mcpServers"] = {}
    if not isinstance(raw.get("disabledMcpServers"), dict):
        raw["disabledMcpServers"] = {}
    return raw


def _sanitize_server_map(raw_map: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw_map, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name, cfg in raw_map.items():
        if not isinstance(cfg, dict):
            continue
        env_raw = cfg.get("env")
        out[str(name)] = {
            "command": redact_secrets(str(cfg.get("command", ""))),
            "args": _sanitize_args(cfg.get("args")),
            "env_keys": sorted(str(k) for k in env_raw) if isinstance(env_raw, dict) else [],
            "env": _redact_env_map(env_raw),
        }
    return out


def _redact_env_map(env_raw: Any) -> dict[str, str]:
    """Redact all environment values so MCP secrets are never exposed."""
    if not isinstance(env_raw, dict):
        return {}
    return {str(k): "[REDACTED]" for k in env_raw}


def _sanitize_args(args_raw: Any) -> list[str]:
    if not isinstance(args_raw, list):
        return []
    out: list[str] = []
    redact_next = False
    for item in args_raw:
        text = str(item)
        if redact_next:
            out.append("[REDACTED]")
            redact_next = False
            continue
        if _SENSITIVE_KEY_RE.search(text) and "=" in text:
            key = text.split("=", 1)[0]
            out.append(f"{key}=[REDACTED]")
            continue
        if text.startswith("-") and _SENSITIVE_KEY_RE.search(text):
            out.append(text)
            redact_next = True
            continue
        out.append(redact_secrets(text))
    return out


def inspect_mcp_config(config_path: Path | None = None) -> dict[str, Any]:
    """Read an MCP config JSON file without exposing secrets or env tokens."""
    path = resolve_mcp_config_path(config_path)
    if not path.is_file():
        return {
            "ok": False,
            "path": str(path),
            "config_path": str(path),
            "exists": False,
            "servers": {},
            "disabled_servers": {},
            "has_team_orchestrator": False,
            "error": f"MCP config not found: {path}",
        }

    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "path": str(path),
            "config_path": str(path),
            "exists": True,
            "servers": {},
            "disabled_servers": {},
            "has_team_orchestrator": False,
            "error": redact_secrets(f"Failed to parse MCP config: {exc}"),
        }

    servers = _sanitize_server_map(raw.get("mcpServers") if isinstance(raw, dict) else {})
    disabled_servers = _sanitize_server_map(raw.get("disabledMcpServers") if isinstance(raw, dict) else {})

    return {
        "ok": True,
        "path": str(path),
        "config_path": str(path),
        "exists": True,
        "servers": servers,
        "disabled_servers": disabled_servers,
        "has_team_orchestrator": "team-orchestrator" in servers,
        "error": "",
    }


def toggle_mcp_server(name: str, enabled: bool, config_path: Path | None = None) -> dict[str, Any]:
    """Move an MCP server entry cleanly between `mcpServers` and `disabledMcpServers`."""
    clean = str(name or "").strip()
    if not _SAFE_MCP_NAME_RE.fullmatch(clean):
        return {"ok": False, "error": f"Invalid MCP server name: {name!r}"}
    path = resolve_mcp_config_path(config_path)
    try:
        raw = _load_raw_mcp_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to read MCP config: {exc}")}

    active = raw["mcpServers"]
    disabled = raw["disabledMcpServers"]
    if enabled:
        if clean in disabled:
            active[clean] = disabled.pop(clean)
        elif clean not in active:
            return {"ok": False, "error": f"MCP server '{clean}' not found."}
    else:
        if clean in active:
            disabled[clean] = active.pop(clean)
        elif clean not in disabled:
            return {"ok": False, "error": f"MCP server '{clean}' not found."}

    try:
        _write_json_atomic(path, raw)
    except OSError as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to write MCP config: {exc}")}
    return {"ok": True, "name": clean, "enabled": bool(enabled), "mcp_config": inspect_mcp_config(path)}


def upsert_mcp_server(
    name: str,
    command: str,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """Create or update an enabled MCP server entry atomically."""
    clean = str(name or "").strip()
    if not _SAFE_MCP_NAME_RE.fullmatch(clean):
        return {"ok": False, "error": f"Invalid MCP server name: {name!r}"}
    cmd = str(command or "").strip()
    if not cmd or any(ch in cmd for ch in ("\x00", "\r", "\n")):
        return {"ok": False, "error": "MCP command must be non-empty."}
    clean_args = [str(a) for a in (args or []) if str(a).strip()]
    clean_env = {str(k).strip(): str(v) for k, v in (env or {}).items() if str(k).strip()}

    path = resolve_mcp_config_path(config_path)
    try:
        raw = _load_raw_mcp_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to read MCP config: {exc}")}

    entry: dict[str, Any] = {"command": cmd, "args": clean_args}
    if clean_env:
        entry["env"] = clean_env
    raw["mcpServers"][clean] = entry
    raw["disabledMcpServers"].pop(clean, None)

    try:
        _write_json_atomic(path, raw)
    except OSError as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to write MCP config: {exc}")}
    return {"ok": True, "name": clean, "mcp_config": inspect_mcp_config(path)}


def delete_mcp_server(name: str, config_path: Path | None = None) -> dict[str, Any]:
    """Remove an MCP server from both active and disabled maps atomically."""
    clean = str(name or "").strip()
    if not _SAFE_MCP_NAME_RE.fullmatch(clean):
        return {"ok": False, "error": f"Invalid MCP server name: {name!r}"}
    path = resolve_mcp_config_path(config_path)
    try:
        raw = _load_raw_mcp_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to read MCP config: {exc}")}

    removed = (raw["mcpServers"].pop(clean, None) is not None) or (
        raw["disabledMcpServers"].pop(clean, None) is not None
    )
    if not removed:
        return {"ok": False, "error": f"MCP server '{clean}' not found."}

    try:
        _write_json_atomic(path, raw)
    except OSError as exc:
        return {"ok": False, "error": redact_secrets(f"Failed to write MCP config: {exc}")}
    return {"ok": True, "name": clean, "deleted": True, "mcp_config": inspect_mcp_config(path)}


def save_rule_file(
    target_path: Path | str,
    content: str,
    *,
    allowed_roots: list[Path],
) -> dict[str, Any]:
    """Atomically write an allowed agent/company rule Markdown file with strict path containment."""
    raw_target = Path(target_path).expanduser()
    if raw_target.name not in _ALLOWED_RULE_FILENAMES:
        return {
            "ok": False,
            "error": f"Only {sorted(_ALLOWED_RULE_FILENAMES)} may be edited here.",
        }
    try:
        resolved = raw_target.resolve()
    except OSError as exc:
        return {"ok": False, "error": f"Invalid path: {exc}"}

    allowed = False
    for root in allowed_roots:
        try:
            resolved_root = Path(root).expanduser().resolve()
        except OSError:
            continue
        if resolved.is_relative_to(resolved_root):
            allowed = True
            break
    if not allowed:
        return {"ok": False, "error": "Target rule file is outside allowed configuration roots."}

    clean_text = redact_secrets(str(content or ""))
    if len(clean_text.encode("utf-8")) > 128_000:
        return {"ok": False, "error": "Rule file content exceeds 128 KB limit."}

    resolved.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{resolved.name}.", dir=str(resolved.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(clean_text)
        os.replace(tmp_name, resolved)
    except OSError as exc:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        return {"ok": False, "error": redact_secrets(f"Failed to save rule file: {exc}")}
    return {"ok": True, "path": str(resolved), "name": resolved.name, "bytes": len(clean_text.encode("utf-8"))}


def build_team_mcp_entry(server_script: Path, python_bin: str = "") -> dict[str, Any]:
    """Return a portable MCP JSON server configuration entry for team-orchestrator."""
    resolved_python = (python_bin or "").strip() or shutil.which("python3") or sys.executable
    return {
        "command": resolved_python,
        "args": [str(Path(server_script).expanduser())],
        "env": {
            "PYTHONUNBUFFERED": "1",
        },
    }


def get_bridge_status(
    profiles_dir: Path,
    data_dir: Path,
    lock_path: Path | None = None,
    meta_path: Path | None = None,
) -> dict[str, Any]:
    """Report presence of team bus/config files and the current worker lock status."""
    prof = Path(profiles_dir)
    data = Path(data_dir)
    lk = Path(lock_path) if lock_path is not None else _DEFAULT_WORKER_LOCK
    mt = Path(meta_path) if meta_path is not None else _DEFAULT_WORKER_META

    team_bus_db = data / "team_bus.db"
    group_chat_log = prof / "group_chat.log"
    models_conf = prof / "models.conf"
    server_script = prof / "team-mcp" / "server.py"
    status = read_worker_status(lk, mt)

    return {
        "ok": True,
        "profiles_dir": str(prof),
        "data_dir": str(data),
        "files": {
            "team_bus_db": {"path": str(team_bus_db), "exists": team_bus_db.is_file()},
            "group_chat_log": {"path": str(group_chat_log), "exists": group_chat_log.is_file()},
            "models_conf": {"path": str(models_conf), "exists": models_conf.is_file()},
            "team_mcp_server": {"path": str(server_script), "exists": server_script.is_file()},
        },
        "worker_status": {
            "busy": status.busy,
            "role": redact_secrets(status.role),
            "model": redact_secrets(status.model),
            "working_dir": redact_secrets(status.working_dir),
            "started_at": status.started_at,
            "started_epoch": status.started_epoch,
            "pid": status.pid,
        },
    }


class McpBridge:
    """Thin facade over ChatBus, models_store, and worker status with secret redaction."""

    def __init__(
        self,
        chat_bus: ChatBus,
        models_conf_path: Path,
        models_lock_path: Path,
        worker_lock_path: Path | None = None,
        worker_meta_path: Path | None = None,
    ) -> None:
        self.chat_bus = chat_bus
        self.models_conf_path = Path(models_conf_path)
        self.models_lock_path = Path(models_lock_path)
        self.worker_lock_path = (
            Path(worker_lock_path) if worker_lock_path is not None else _DEFAULT_WORKER_LOCK
        )
        self.worker_meta_path = (
            Path(worker_meta_path) if worker_meta_path is not None else _DEFAULT_WORKER_META
        )

    def post_message(
        self,
        sender: str,
        recipient: str,
        content: str,
        channel: str = "",
        msg_type: str = "chat",
        parent_id: int | None = None,
        metadata: dict[str, Any] | None = None,
        source: str = "bus",
        mirror_to_legacy: bool = True,
    ) -> dict[str, Any]:
        """Post a message via ChatBus and return its redacted dict representation."""
        try:
            msg = self.chat_bus.post(
                sender=sender,
                recipient=recipient,
                content=content,
                channel=channel,
                msg_type=msg_type,
                parent_id=parent_id,
                metadata=metadata,
                source=source,
                mirror_to_legacy=mirror_to_legacy,
            )
        except (ValueError, OSError) as exc:
            return {"ok": False, "error": redact_secrets(str(exc))}
        data = msg.to_dict()
        data["content"] = redact_secrets(data["content"])
        return {"ok": True, "message": data}

    def read_messages(
        self,
        channel: str = "all",
        limit: int = 150,
        msg_type: str | None = None,
        search: str = "",
        parent_id: int | None = None,
        after_id: int = 0,
    ) -> list[dict[str, Any]]:
        """Query ChatBus messages and return redacted dict records."""
        messages = self.chat_bus.query(
            channel=channel,
            limit=limit,
            msg_type=msg_type,
            search=search,
            parent_id=parent_id,
            after_id=after_id,
        )
        out: list[dict[str, Any]] = []
        for msg in messages:
            item = msg.to_dict()
            item["content"] = redact_secrets(item["content"])
            out.append(item)
        return out

    def list_models(self) -> dict[str, dict[str, str]]:
        """Return parsed models.conf mapping with secret redaction."""
        raw = load_models_dict(self.models_conf_path)
        return {
            role: {
                "model": redact_secrets(cfg["model"]),
                "effort": cfg["effort"],
                "raw": redact_secrets(cfg["raw"]),
            }
            for role, cfg in raw.items()
        }

    def update_model(self, role: str, model: str, effort: str = "High") -> dict[str, Any]:
        """Atomically update a single role model entry in models.conf."""
        try:
            return save_models_conf(
                {role: {"model": model, "effort": effort}},
                self.models_conf_path,
                self.models_lock_path,
            )
        except (ValueError, OSError) as exc:
            return {"ok": False, "error": redact_secrets(str(exc))}

    def worker_status(self) -> dict[str, Any]:
        """Return non-destructive worker lock and metadata snapshot."""
        status = read_worker_status(self.worker_lock_path, self.worker_meta_path)
        return {
            "busy": status.busy,
            "role": redact_secrets(status.role),
            "model": redact_secrets(status.model),
            "working_dir": redact_secrets(status.working_dir),
            "started_at": status.started_at,
            "started_epoch": status.started_epoch,
            "pid": status.pid,
            "meta": status.meta,
        }
