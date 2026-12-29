"""Portable zero-dependency stdio MCP server (`team-orchestrator`) for tonytak Control Center.

Implements the MCP JSON-RPC 2.0 stdio protocol (2024-11-05) using Python stdlib only
(~40ms cold boot) and exposes full team inspection, sequential CPU-safe worker queue,
auto-retry, persistent per-role session memory, model configuration, and shared ChatBus tools.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from tonytak_cc import __version__
from tonytak_cc.core.accounts import load_accounts_report, run_check_accounts
from tonytak_cc.core.automations import AutomationStore
from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.config import load_settings
from tonytak_cc.core.interfaces import ALLOWED_EFFORTS, AppSettings, redact_secrets
from tonytak_cc.core.models_store import load_models_dict, save_models_conf
from tonytak_cc.core.orchestrator import read_worker_status
from tonytak_cc.core.smart_router import pick_best_account, sample_host_resources
from tonytak_cc.core.token_tracker import TokenTracker
from tonytak_cc.core.worker_queue import SequentialWorkerQueue, WorkerQueueStore, clamp_worker_concurrency

_PROTOCOL_VERSION = "2024-11-05"
_SERVER_NAME = "team-orchestrator"


def _tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "name": "list_team_roles",
            "description": (
                "List all signed-in/discovered team account roles, their Gmail addresses, tiers, "
                "configured models & thinking levels, persistent memory run counts, and active worker queue status."
            ),
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "get_team_status",
            "description": (
                "Get full team account statuses, official remaining/used quotas, and real multi-account "
                "token consumption across all connected accounts. Pass refresh=True with an optional role "
                "to run a live MCP-free quota sync."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "refresh": {"type": "boolean", "default": False},
                    "role": {"type": "string", "description": "Optional single role to inspect live."},
                },
            },
        },
        {
            "name": "inspect_account",
            "description": "Live-inspect a single account role ('altoy', 'architect', 'frontend', 'worker_*', etc.).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "include_models": {"type": "boolean", "default": False},
                },
                "required": ["role"],
            },
        },
        {
            "name": "get_models_config",
            "description": "Read per-account model and thinking level assignments from models.conf.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "set_role_model",
            "description": "Atomically update a role's model and thinking/reasoning level in models.conf.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "model": {"type": "string"},
                    "effort": {"type": "string", "enum": ["", "Low", "Medium", "High", "XHigh"], "default": "High"},
                },
                "required": ["role", "model"],
            },
        },
        {
            "name": "set_worker_concurrency",
            "description": (
                "Set how many distinct worker accounts may run simultaneously (1..12). "
                "Default is 1 (sequential CPU-safe). Raise to 2..12 whenever the user has a strong PC "
                "or asks to run multiple workers in parallel. Two jobs for the same role always serialize "
                "automatically to protect persistent per-role memory."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "max_concurrent": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 12,
                        "description": "1 = sequential default; 2..12 = parallel distinct workers.",
                    }
                },
                "required": ["max_concurrent"],
            },
        },
        {
            "name": "queue_worker",
            "description": (
                "Enqueue a team worker account into the managed worker queue. Runs sequentially (1x) "
                "by default for CPU safety, or in parallel with other distinct roles when concurrency > 1 "
                "(or when parallel=True / max_concurrent is passed). Auto-retries on errors and resumes "
                "the role's persistent conversation memory by default."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {
                        "type": "string",
                        "description": "Worker role (architect, frontend, media_qa, docs, worker_1..10).",
                    },
                    "task": {"type": "string", "description": "Clear task prompt for the worker."},
                    "working_dir": {"type": "string", "description": "Absolute workspace directory path."},
                    "model": {
                        "type": "string",
                        "default": "auto",
                        "description": "Model name or 'auto' for models.conf.",
                    },
                    "effort": {
                        "type": "string",
                        "default": "",
                        "description": "Thinking level (Low/Medium/High/XHigh).",
                    },
                    "max_retries": {"type": "integer", "default": 2, "minimum": 0, "maximum": 5},
                    "resume_memory": {
                        "type": "boolean",
                        "default": True,
                        "description": "Resume this worker's prior conversation and memory.",
                    },
                    "timeout_seconds": {"type": "integer", "default": 900, "minimum": 30, "maximum": 3600},
                    "parallel": {
                        "type": "boolean",
                        "default": False,
                        "description": "Set true to run workers in parallel (raises slots if currently 1).",
                    },
                    "max_concurrent": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 12,
                        "description": "Optional explicit parallel slot limit (1..12) to apply right away.",
                    },
                    "depends_on": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of job IDs that must finish before this job starts.",
                    },
                    "use_worktree": {
                        "type": "boolean",
                        "default": False,
                        "description": "Isolate this worker in its own Git worktree branch.",
                    },
                    "auto_failover": {
                        "type": "boolean",
                        "default": True,
                        "description": "Automatically switch to another account if this account hits quota/rate limit.",
                    },
                },
                "required": ["role", "task"],
            },
        },
        {
            "name": "queue_pipeline",
            "description": (
                "Queue multiple worker jobs. Runs 1-by-1 sequentially by default (CPU-safe), OR pass "
                "parallel=True / max_concurrent=N when the user asks to run multiple workers simultaneously "
                "on a capable PC. Each worker resumes its persistent memory and auto-retries on error."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "working_dir": {
                        "type": "string",
                        "description": "Default absolute workspace directory for all jobs.",
                    },
                    "parallel": {
                        "type": "boolean",
                        "default": False,
                        "description": "Run distinct roles concurrently in parallel instead of strictly 1-by-1.",
                    },
                    "max_concurrent": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 12,
                        "description": "Optional explicit parallel concurrency limit (1..12).",
                    },
                    "jobs": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "role": {"type": "string"},
                                "task": {"type": "string"},
                                "working_dir": {"type": "string"},
                                "model": {"type": "string", "default": "auto"},
                                "effort": {"type": "string", "default": ""},
                                "max_retries": {"type": "integer", "default": 2},
                                "resume_memory": {"type": "boolean", "default": True},
                            },
                            "required": ["role", "task"],
                        },
                    },
                },
                "required": ["jobs"],
            },
        },
        {
            "name": "run_worker",
            "description": (
                "Enqueue a worker into the sequential CPU-safe queue and wait for it to finish. "
                "Automatically waits its turn if another worker is running, auto-retries on errors, "
                "and preserves persistent per-role memory across stops/restarts."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "task": {"type": "string"},
                    "working_dir": {"type": "string"},
                    "model": {"type": "string", "default": "auto"},
                    "effort": {"type": "string", "default": ""},
                    "max_retries": {"type": "integer", "default": 2},
                    "resume_memory": {"type": "boolean", "default": True},
                    "timeout_seconds": {"type": "integer", "default": 900},
                },
                "required": ["role", "task"],
            },
        },
        {
            "name": "get_worker_queue",
            "description": (
                "Inspect the active running worker, queued upcoming jobs, "
                "recent finished/failed jobs, and worker memories."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 30}},
            },
        },
        {
            "name": "get_worker_memory",
            "description": (
                "Inspect persistent memory (saved conversation ID, run count, "
                "past tasks & summaries) for one or all worker roles."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {"type": "string", "default": ""},
                    "working_dir": {"type": "string", "default": ""},
                },
            },
        },
        {
            "name": "stop_worker",
            "description": (
                "Stop a running or queued worker job cleanly while preserving "
                "its persistent memory for future resume."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"job_id": {"type": "string"}},
                "required": ["job_id"],
            },
        },
        {
            "name": "retry_worker",
            "description": "Restart a stopped or failed worker job seamlessly using its saved persistent memory.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"},
                    "resume_memory": {"type": "boolean", "default": True},
                },
                "required": ["job_id"],
            },
        },
        {
            "name": "pick_best_account",
            "description": "Pick the highest-quota active account supporting an optional target model.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "model": {"type": "string", "default": ""},
                    "prefer_role": {"type": "string", "default": ""},
                },
            },
        },
        {
            "name": "get_host_resources",
            "description": "Sample live host CPU%, RAM%, load average, and thermal/load pressure.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "run_playbook",
            "description": (
                "Launch a built-in multi-agent DAG playbook (`full_feature_dag`, `security_audit`, "
                "`bug_fix_verify`, `docs_and_readme`) with automatic step dependencies and optional Git worktrees."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "playbook_id": {"type": "string"},
                    "topic": {"type": "string"},
                    "working_dir": {"type": "string", "default": ""},
                    "use_worktree": {"type": "boolean", "default": False},
                    "parallel": {"type": "boolean", "default": True},
                },
                "required": ["playbook_id", "topic"],
            },
        },
        {
            "name": "get_worktree_diff",
            "description": "Inspect the Git diff and changed files produced by a worktree-isolated worker job.",
            "inputSchema": {
                "type": "object",
                "properties": {"job_id": {"type": "string"}},
                "required": ["job_id"],
            },
        },
        {
            "name": "merge_worktree",
            "description": "Merge a worker's Git worktree branch cleanly into the repo's current branch.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"},
                    "cleanup": {"type": "boolean", "default": True},
                },
                "required": ["job_id"],
            },
        },
        {
            "name": "group_read",
            "description": "Read recent messages from the shared team bus / group chat.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "lines": {"type": "integer", "default": 20, "minimum": 1, "maximum": 200},
                    "channel": {"type": "string", "default": "all"},
                },
            },
        },
        {
            "name": "group_inbox",
            "description": "Read recent team messages addressed to a specific role.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "lines": {"type": "integer", "default": 15, "minimum": 1, "maximum": 200},
                },
                "required": ["role"],
            },
        },
        {
            "name": "group_post",
            "description": "Post a message to the shared team bus (and legacy group_chat.log).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "sender": {"type": "string", "default": "admin"},
                    "recipient": {"type": "string", "default": "all"},
                    "message": {"type": "string"},
                    "msg_type": {"type": "string", "default": "chat"},
                },
                "required": ["message"],
            },
        },
    ]


class TeamMcpServer:
    """In-process & stdio JSON-RPC handler for tonytak Control Center team orchestration."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        web_base_url: str = "",
        session_token: str = "",
    ) -> None:
        settings_env = os.environ.get("TONYTAK_SETTINGS_PATH", "").strip()
        if settings is not None:
            self.settings = settings
        elif settings_env:
            self.settings = load_settings(Path(settings_env).expanduser())
        else:
            self.settings = load_settings()

        self.web_base_url = (web_base_url or os.environ.get("TONYTAK_WEB_URL", "")).strip().rstrip("/")
        self.session_token = (session_token or os.environ.get("TONYTAK_SESSION_TOKEN", "")).strip()

        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.queue_db_path = self.settings.data_dir / "worker_orchestrator.db"
        self.queue_store = WorkerQueueStore(self.queue_db_path)
        self._local_queue: SequentialWorkerQueue | None = None

        group_path = Path(self.settings.group_bin) if self.settings.group_bin else None
        self.chat_bus = ChatBus(
            db_path=self.settings.chat_db_path,
            legacy_log_path=self.settings.group_chat_log_path,
            legacy_lock_path=self.settings.group_lock_path,
            group_bin=group_path,
        )

    def close(self) -> None:
        if self._local_queue is not None:
            self._local_queue.shutdown()
            self._local_queue = None
        self.chat_bus.close()

    def _read_configured_concurrency(self) -> int:
        if self._local_queue is not None:
            return self._local_queue.get_max_concurrent()
        sf = self.settings.settings_file_path
        if sf.is_file():
            try:
                raw = json.loads(sf.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "max_concurrent_workers" in raw:
                    return clamp_worker_concurrency(raw["max_concurrent_workers"])
            except (OSError, ValueError, TypeError):
                pass
        return 1

    def _set_concurrency(self, value: int) -> dict[str, Any]:
        clamped = clamp_worker_concurrency(value)
        via_web = self._call_web_api("POST", "/api/workers/concurrency", {"max_concurrent": clamped})
        if via_web is not None and via_web.get("ok"):
            return via_web
        if self._local_queue is not None:
            self._local_queue.set_max_concurrent(clamped)
        sf = self.settings.settings_file_path
        try:
            raw: dict[str, Any] = {}
            if sf.is_file():
                loaded = json.loads(sf.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            raw["max_concurrent_workers"] = clamped
            sf.parent.mkdir(parents=True, exist_ok=True)
            sf.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except (OSError, ValueError, TypeError):
            pass
        return {
            "ok": True,
            "max_concurrent": clamped,
            "queue": self.queue_store.snapshot(limit=25, max_concurrent=clamped),
        }

    def _queue_snapshot(self, limit: int = 30) -> dict[str, Any]:
        via_web = self._call_web_api("GET", f"/api/workers/queue?limit={limit}")
        if via_web is not None and via_web.get("ok"):
            out = dict(via_web)
            out.pop("ok", None)
            return out
        return self.queue_store.snapshot(limit=limit, max_concurrent=self._read_configured_concurrency())

    def _ensure_local_queue(self) -> SequentialWorkerQueue:
        if self._local_queue is None:
            self._local_queue = SequentialWorkerQueue(
                db_path=self.queue_db_path,
                profiles_dir=self.settings.profiles_dir,
                data_dir=self.settings.data_dir,
                agy_bin=self.settings.agy_bin,
                models_conf_path=self.settings.models_conf_path,
                accounts_report_path=self.settings.accounts_report_path,
                lock_path=self.settings.worker_lock_path,
                meta_path=self.settings.worker_meta_path,
                chat_bus=self.chat_bus,
                max_concurrent=self._read_configured_concurrency(),
            )
            self._local_queue.start()
        return self._local_queue

    def _call_web_api(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if not self.web_base_url or not self.session_token:
            return None
        url = f"{self.web_base_url}{path}"
        data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "X-TCC-Token": self.session_token,
            "Accept": "application/json",
        }
        if data_bytes is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else None
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError):
            return None

    def _is_worker_caller(self) -> bool:
        return os.environ.get("AGY_WORKER_ACTIVE") == "1"

    def _enqueue_one(self, args: dict[str, Any]) -> dict[str, Any]:
        if self._is_worker_caller():
            return {
                "ok": False,
                "error": "Nested worker dispatch is blocked (AGY_WORKER_ACTIVE=1). Report back via group_post instead.",
            }
        payload: dict[str, Any] = {
            "role": str(args.get("role") or "").strip(),
            "task": str(args.get("task") or "").strip(),
            "working_dir": str(args.get("working_dir") or "").strip(),
            "model": str(args.get("model") or "auto").strip() or "auto",
            "effort": str(args.get("effort") or "").strip(),
            "max_retries": int(args.get("max_retries", 2)),
            "resume_memory": bool(args.get("resume_memory", True)),
            "timeout_seconds": int(args.get("timeout_seconds", 900)),
            "depends_on": list(args.get("depends_on") or []) if isinstance(args.get("depends_on"), list) else [],
            "use_worktree": bool(args.get("use_worktree", False)),
            "auto_failover": bool(args.get("auto_failover", True)),
        }
        if args.get("max_concurrent") is not None:
            payload["max_concurrent"] = clamp_worker_concurrency(args.get("max_concurrent"))
        elif args.get("parallel"):
            payload["parallel"] = True

        via_web = self._call_web_api("POST", "/api/workers/enqueue", payload)
        if via_web is not None and via_web.get("ok"):
            return via_web

        if "max_concurrent" in payload:
            self._set_concurrency(int(payload["max_concurrent"]))
        elif payload.get("parallel"):
            cur = self._read_configured_concurrency()
            if cur < 2:
                self._set_concurrency(2)

        q = self._ensure_local_queue()
        enqueue_kwargs = {
            k: payload[k]
            for k in (
                "role",
                "task",
                "working_dir",
                "model",
                "effort",
                "max_retries",
                "resume_memory",
                "timeout_seconds",
                "depends_on",
                "use_worktree",
                "auto_failover",
            )
        }
        try:
            job = q.enqueue(**enqueue_kwargs)
            return {"ok": True, "job": job, "queue": q.snapshot(limit=25)}
        except ValueError as exc:
            return {"ok": False, "error": redact_secrets(str(exc))}

    # ------------------------------------------------------------------
    # Tool Dispatcher
    # ------------------------------------------------------------------

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}

        if name == "list_team_roles":
            report = load_accounts_report(
                self.settings.accounts_report_path,
                profiles_dir=self.settings.profiles_dir,
            )
            models = load_models_dict(self.settings.models_conf_path)
            memories = self.queue_store.list_memories()
            mem_by_role: dict[str, dict[str, Any]] = {}
            for m in memories:
                mem_by_role.setdefault(m["role"], m)
            lock_status = read_worker_status(self.settings.worker_lock_path, self.settings.worker_meta_path)
            qsnap = self._queue_snapshot(limit=20)
            roles = []
            for rec in report.get("records") or []:
                cfg = models.get(rec.role, {})
                rmem = mem_by_role.get(rec.role)
                roles.append(
                    {
                        "role": rec.role,
                        "squad": rec.squad,
                        "is_worker": rec.role not in ("altoy", "admin"),
                        "email": rec.email,
                        "state": rec.state,
                        "tier": rec.tier,
                        "model": cfg.get("model", ""),
                        "effort": cfg.get("effort", ""),
                        "unlocked_families": list(rec.model_families),
                        "gemini_weekly_pct": rec.gemini_weekly.percent if rec.gemini_weekly.available else None,
                        "gemini_5h_pct": rec.gemini_5h.percent if rec.gemini_5h.available else None,
                        "memory_runs": int(rmem["run_count"]) if rmem else 0,
                        "has_saved_session": bool(rmem and rmem.get("agy_conversation_id")),
                    }
                )
            return {
                "ok": True,
                "profiles_dir": str(self.settings.profiles_dir),
                "total_roles": len(roles),
                "can_dispatch_workers": not self._is_worker_caller(),
                "worker_busy": lock_status.busy or bool(qsnap.get("active")),
                "max_concurrent_workers": int(qsnap.get("max_concurrent") or 1),
                "active_job": qsnap.get("active"),
                "active_jobs": qsnap.get("active_jobs") or [],
                "queued_count": qsnap.get("queued_count", 0),
                "roles": roles,
            }

        if name == "get_team_status":
            refresh = bool(args.get("refresh", False))
            role = str(args.get("role") or "").strip() or None
            if refresh:
                res = run_check_accounts(
                    role=role,
                    report_path=self.settings.accounts_report_path,
                    agy_bin=self.settings.agy_bin,
                    profiles_dir=self.settings.profiles_dir,
                    prefer_standalone_fast=True,
                    include_models="auto",
                )
                if not res.get("ok"):
                    return {"ok": False, "error": redact_secrets(str(res.get("error") or "Refresh failed."))}
            report = load_accounts_report(
                self.settings.accounts_report_path,
                profiles_dir=self.settings.profiles_dir,
            )
            default_profiles = (Path.home() / ".agy-profiles").resolve()
            is_real = self.settings.profiles_dir.expanduser().resolve() == default_profiles
            with TokenTracker(self.settings.data_dir / "studio_history.db") as tracker:
                summary = tracker.compute_token_summary(
                    report.get("records") or [],
                    profiles_dir=self.settings.profiles_dir,
                    host_home=Path.home() if is_real else None,
                    fast_home_base=self.settings.data_dir / "fast-homes",
                    report_updated_at=int(report.get("updated_at") or 0) or None,
                    report_updated_at_iso=str(report.get("updated_at_iso") or ""),
                )
            return {
                "ok": True,
                "kpis": report["kpis"],
                "updated_at_iso": report["updated_at_iso"],
                "quota_summary": summary["quota_summary"],
                "grand_total_tokens": summary["grand_total"],
                "tokens_by_account": summary["by_account"],
                "worker_queue": self._queue_snapshot(limit=15),
            }

        if name == "inspect_account":
            role = str(args.get("role") or "").strip()
            if not role:
                return {"ok": False, "error": "role is required."}
            include_models: bool | str = True if bool(args.get("include_models", False)) else "auto"
            return run_check_accounts(
                role=role,
                report_path=self.settings.accounts_report_path,
                agy_bin=self.settings.agy_bin,
                profiles_dir=self.settings.profiles_dir,
                prefer_standalone_fast=True,
                include_models=include_models,
            )

        if name == "get_models_config":
            return {
                "ok": True,
                "models_conf": str(self.settings.models_conf_path),
                "models": load_models_dict(self.settings.models_conf_path),
            }

        if name == "set_role_model":
            if self._is_worker_caller():
                return {"ok": False, "error": "Only Commander (altoy/admin) may modify models.conf."}
            role = str(args.get("role") or "").strip()
            model = str(args.get("model") or "").strip()
            effort = str(args.get("effort") or "High").strip()
            if effort and effort not in ALLOWED_EFFORTS:
                return {"ok": False, "error": f"Invalid effort '{effort}'. Allowed: {list(ALLOWED_EFFORTS)}"}
            try:
                return save_models_conf(
                    {role: {"model": model, "effort": effort}},
                    self.settings.models_conf_path,
                    self.settings.models_lock_path,
                )
            except (ValueError, OSError) as exc:
                return {"ok": False, "error": redact_secrets(str(exc))}

        if name == "set_worker_concurrency":
            if self._is_worker_caller():
                return {"ok": False, "error": "Only Commander (altoy/admin) may change worker concurrency."}
            return self._set_concurrency(int(args.get("max_concurrent", 1)))

        if name == "queue_worker":
            return self._enqueue_one(args)

        if name == "queue_pipeline":
            if self._is_worker_caller():
                return {"ok": False, "error": "Nested worker dispatch is blocked (AGY_WORKER_ACTIVE=1)."}
            jobs_in = args.get("jobs")
            if not isinstance(jobs_in, list) or not jobs_in:
                return {"ok": False, "error": "Parameter 'jobs' must be a non-empty array."}

            requested_conc = args.get("max_concurrent")
            want_parallel = bool(args.get("parallel", False))
            if requested_conc is not None:
                self._set_concurrency(clamp_worker_concurrency(requested_conc))
            elif want_parallel:
                distinct_roles = {
                    str(item.get("role") or "").strip()
                    for item in jobs_in
                    if isinstance(item, dict) and str(item.get("role") or "").strip()
                }
                cur = int(self._queue_snapshot(limit=5).get("max_concurrent") or 1)
                desired = max(cur, min(max(2, len(distinct_roles)), 6))
                self._set_concurrency(desired)

            default_wd = str(args.get("working_dir") or "").strip()
            created = []
            for item in jobs_in:
                if not isinstance(item, dict):
                    continue
                merged = dict(item)
                if not merged.get("working_dir") and default_wd:
                    merged["working_dir"] = default_wd
                res = self._enqueue_one(merged)
                if not res.get("ok"):
                    return {"ok": False, "error": res.get("error", "Enqueue failed"), "queued_so_far": created}
                created.append(res.get("job"))
            qsnap = self._queue_snapshot(limit=25)
            conc = int(qsnap.get("max_concurrent") or 1)
            mode_note = (
                f"Parallel mode active ({conc}x concurrent distinct roles) with auto-retry and persistent memory."
                if conc > 1
                else "Sequential mode active (1 worker at a time, CPU-safe) with auto-retry and persistent memory."
            )
            return {
                "ok": True,
                "queued_count": len(created),
                "max_concurrent": conc,
                "jobs": created,
                "queue": qsnap,
                "note": mode_note,
            }

        if name == "run_worker":
            enq = self._enqueue_one(args)
            if not enq.get("ok"):
                return enq
            job = enq.get("job") or {}
            job_id = str(job.get("id") or "")
            if not job_id:
                return enq
            timeout_s = max(30, min(int(args.get("timeout_seconds", 900)), 3600))
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                cur = self.queue_store.get_job(job_id)
                if cur is None or cur["status"] not in ("queued", "running", "retrying"):
                    return {
                        "ok": bool(cur and cur["status"] == "done"),
                        "job": cur,
                        "memory": self.queue_store.get_memory(cur["role"], cur["working_dir"]) if cur else None,
                    }
                time.sleep(0.5)
            return {
                "ok": False,
                "timed_out": True,
                "job": self.queue_store.get_job(job_id),
                "note": "Job is still running in the sequential queue; use get_worker_queue to monitor it.",
            }

        if name == "get_worker_queue":
            limit = max(1, min(int(args.get("limit", 30)), 100))
            return {"ok": True, **self._queue_snapshot(limit=limit)}

        if name == "get_worker_memory":
            role = str(args.get("role") or "").strip()
            wd = str(args.get("working_dir") or "").strip()
            if role and wd:
                mem = self.queue_store.get_memory(role, wd)
                return {"ok": True, "memory": mem}
            return {"ok": True, "memories": self.queue_store.list_memories(role=role)}

        if name == "stop_worker":
            job_id = str(args.get("job_id") or "").strip()
            if not job_id:
                return {"ok": False, "error": "job_id is required."}
            via_web = self._call_web_api("POST", f"/api/workers/{job_id}/stop", {})
            if via_web is not None:
                return via_web
            if self._local_queue is not None:
                stopped = self._local_queue.stop_job(job_id)
            else:
                stopped = self.queue_store.update_job(
                    job_id, status="stopped", error="Stopped by Commander.", finished_at=time.time()
                )
            return {"ok": stopped is not None, "job": stopped}

        if name == "retry_worker":
            job_id = str(args.get("job_id") or "").strip()
            if not job_id:
                return {"ok": False, "error": "job_id is required."}
            resume_memory = bool(args.get("resume_memory", True))
            via_web = self._call_web_api("POST", f"/api/workers/{job_id}/retry", {"resume_memory": resume_memory})
            if via_web is not None:
                return via_web
            q = self._ensure_local_queue()
            retried = q.retry_job(job_id, resume_memory=resume_memory)
            return {"ok": retried is not None, "job": retried}

        if name == "pick_best_account":
            report = load_accounts_report(
                self.settings.accounts_report_path,
                profiles_dir=self.settings.profiles_dir,
            )
            return pick_best_account(
                list(report.get("records") or []),
                requested_model=str(args.get("model") or ""),
                prefer_role=str(args.get("prefer_role") or ""),
            )

        if name == "get_host_resources":
            return {"ok": True, "resources": sample_host_resources()}

        if name == "run_playbook":
            if self._is_worker_caller():
                return {"ok": False, "error": "Nested worker dispatch is blocked (AGY_WORKER_ACTIVE=1)."}
            pb_id = str(args.get("playbook_id") or "").strip()
            topic = str(args.get("topic") or "").strip()
            wd = str(args.get("working_dir") or "").strip()
            use_wt = bool(args.get("use_worktree", False))
            want_par = bool(args.get("parallel", True))
            via_web = self._call_web_api(
                "POST",
                f"/api/playbooks/{pb_id}/run",
                {"topic": topic, "working_dir": wd, "use_worktree": use_wt, "parallel": want_par},
            )
            if via_web is not None:
                return via_web
            try:
                expanded = AutomationStore.expand_playbook(
                    pb_id, topic=topic, working_dir=wd, use_worktree=use_wt
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            if want_par and expanded.get("parallel"):
                self._set_concurrency(max(2, self._read_configured_concurrency()))
            q = self._ensure_local_queue()
            jobs = q.enqueue_dag(expanded["steps"], working_dir=wd, use_worktree=use_wt)
            return {"ok": True, "playbook_id": pb_id, "jobs": jobs, "queue": q.snapshot(limit=25)}

        if name == "get_worktree_diff":
            job_id = str(args.get("job_id") or "").strip()
            via_web = self._call_web_api("GET", f"/api/workers/{job_id}/diff")
            if via_web is not None:
                return via_web
            return self._ensure_local_queue().get_job_diff(job_id)

        if name == "merge_worktree":
            job_id = str(args.get("job_id") or "").strip()
            cleanup = bool(args.get("cleanup", True))
            via_web = self._call_web_api("POST", f"/api/workers/{job_id}/merge", {"cleanup": cleanup})
            if via_web is not None:
                return via_web
            return self._ensure_local_queue().merge_job_worktree(job_id, cleanup=cleanup)

        if name == "group_read":
            self.chat_bus.sync_legacy_log()
            lines = max(1, min(int(args.get("lines", 20)), 200))
            channel = str(args.get("channel") or "all").strip() or "all"
            msgs = self.chat_bus.query(channel=channel, limit=lines)
            return {"ok": True, "messages": [m.to_dict() for m in msgs]}

        if name == "group_inbox":
            self.chat_bus.sync_legacy_log()
            role = str(args.get("role") or "all").strip() or "all"
            lines = max(1, min(int(args.get("lines", 15)), 200))
            msgs = self.chat_bus.query(channel=role, limit=lines)
            return {"ok": True, "role": role, "messages": [m.to_dict() for m in msgs]}

        if name == "group_post":
            sender = str(args.get("sender") or "admin").strip() or "admin"
            recipient = str(args.get("recipient") or "all").strip() or "all"
            content = str(args.get("message") or "").strip()
            msg_type = str(args.get("msg_type") or "chat").strip() or "chat"
            try:
                msg = self.chat_bus.post(
                    sender=sender,
                    recipient=recipient,
                    content=content,
                    msg_type=msg_type,
                    mirror_to_legacy=True,
                )
                return {"ok": True, "message": msg.to_dict()}
            except (ValueError, OSError) as exc:
                return {"ok": False, "error": redact_secrets(str(exc))}

        return {"ok": False, "error": f"Unknown tool: {name}"}

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 Message Handler
    # ------------------------------------------------------------------

    def handle_request(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = str(msg.get("method") or "")
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # Notifications (no id) require no response
        if req_id is None and method.startswith("notifications/"):
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": _PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": _SERVER_NAME, "version": __version__},
                    "instructions": (
                        "tonytak Control Center portable team orchestrator: inspect all signed-in accounts, "
                        "run workers sequentially by default (1 at a time) or in parallel (2..12 distinct roles) "
                        "whenever the user requests parallel execution or has a capable PC, with automatic retries "
                        "and persistent per-role memory across stops and restarts."
                    ),
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": _tool_definitions()}}

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            try:
                result = self.call_tool(tool_name, tool_args)
            except Exception as exc:
                result = {"ok": False, "error": redact_secrets(f"Tool execution error: {exc}")}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": not bool(result.get("ok", True)),
                },
            }

        if req_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve_stdio(self) -> int:
        """Serve MCP JSON-RPC 2.0 line-delimited messages over stdin/stdout."""
        try:
            for raw in sys.stdin:
                line = raw.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                reply = self.handle_request(msg)
                if reply is not None:
                    sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                    sys.stdout.flush()
        finally:
            self.close()
        return 0


def main() -> int:
    srv = TeamMcpServer()
    return srv.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
