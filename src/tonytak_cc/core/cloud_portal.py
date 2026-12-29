"""Optional Cloud Portal & Local Open-Core Profile Manager for NenKore.

In the default Open-Core (MIT) distribution, no external cloud portal or Firebase project is
configured (`DEFAULT_PORTAL_URL = ""`), so NenKore runs 100% locally with zero login wall.
Self-hosted operators may optionally configure `TCC_PORTAL_URL`, `TCC_FIREBASE_PROJECT_ID`,
and `TCC_FIREBASE_API_KEY`. Local tokens (when configured) are stored strictly with `0o600`.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets

DEFAULT_PORTAL_URL = ""
DEFAULT_FIREBASE_PROJECT_ID = ""
DEFAULT_FIREBASE_API_KEY = ""

FREE_DEVICES = 1
PRO_DEVICES = 5

DEFAULT_PLANS: list[dict[str, Any]] = [
    {
        "id": "free",
        "name": "Free",
        "nameAr": "مجاني",
        "nameEn": "Free",
        "priceMonthly": 0,
        "priceYearly": 0,
        "currency": "USD",
        "trialDays": 0,
        "popular": False,
        "enabled": True,
        "open": True,
        "sort": 1,
        "limits": {
            "maxDevices": FREE_DEVICES,
            "fixedLink": False,
            "screenStream": False,
            "maxScreenWidth": 1280,
            "maxScreenQuality": 60,
            "minScreenInterval": 1000,
            "beta": False,
        },
        "featuresAr": ["جهاز واحد", "رابط سريع مؤقت", "تشفير كامل"],
        "featuresEn": ["1 device", "Quick temporary link", "End-to-end encrypted"],
    },
    {
        "id": "plus",
        "name": "Plus",
        "nameAr": "بلس (Plus)",
        "nameEn": "Plus",
        "priceMonthly": 2.5,
        "priceYearly": 24,
        "currency": "USD",
        "trialDays": 7,
        "popular": False,
        "enabled": True,
        "open": True,
        "sort": 2,
        "limits": {
            "maxDevices": 4,
            "fixedLink": True,
            "screenStream": True,
            "maxScreenWidth": 1920,
            "maxScreenQuality": 80,
            "minScreenInterval": 500,
            "beta": False,
        },
        "featuresAr": ["حتى 4 أجهزة", "رابط ثابت دائم", "بث الشاشة والتحكم الكامل", "تجربة مجانية 7 أيام"],
        "featuresEn": ["Up to 4 devices", "Permanent fixed link", "Live screen stream & control", "7-day free trial"],
    },
    {
        "id": "pro",
        "name": "Pro",
        "nameAr": "احترافي (Pro)",
        "nameEn": "Pro",
        "priceMonthly": 5,
        "priceYearly": 48,
        "currency": "USD",
        "trialDays": 7,
        "popular": True,
        "enabled": True,
        "open": True,
        "sort": 3,
        "limits": {
            "maxDevices": 8,
            "fixedLink": True,
            "screenStream": True,
            "maxScreenWidth": 1920,
            "maxScreenQuality": 80,
            "minScreenInterval": 500,
            "beta": False,
        },
        "featuresAr": ["حتى 8 أجهزة", "رابط ثابت دائم", "بث الشاشة والتحكم الكامل", "تجربة مجانية 7 أيام"],
        "featuresEn": ["Up to 8 devices", "Permanent fixed link", "Live screen stream & control", "7-day free trial"],
    },
]

_FIREBASE_ERROR_MESSAGES: dict[str, str] = {
    "EMAIL_EXISTS": "This email is already registered. Try signing in instead.",
    "EMAIL_NOT_FOUND": "No account found with this email address.",
    "INVALID_PASSWORD": "Incorrect password. Please try again.",
    "INVALID_LOGIN_CREDENTIALS": "Invalid email or password.",
    "USER_DISABLED": "This account has been disabled by an administrator.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many failed attempts. Please wait a few minutes.",
    "WEAK_PASSWORD": "Password must be at least 6 characters.",
    "INVALID_EMAIL": "Please enter a valid email address.",
    "OPERATION_NOT_ALLOWED": "Email/password sign-in is disabled on this project. Use Google Sign-In instead.",
}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _fs_val(v: Any) -> dict[str, Any]:
    if v is None:
        return {"nullValue": None}
    if isinstance(v, bool):
        return {"booleanValue": v}
    if isinstance(v, int):
        return {"integerValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, dict):
        return {"mapValue": {"fields": {str(k): _fs_val(x) for k, x in v.items()}}}
    if isinstance(v, (list, tuple)):
        return {"arrayValue": {"values": [_fs_val(x) for x in v]}}
    return {"stringValue": str(v)}


def _fs_unval(v: Any) -> Any:
    if not isinstance(v, dict):
        return v
    if "mapValue" in v:
        fields = v["mapValue"].get("fields") or {}
        return {k: _fs_unval(x) for k, x in fields.items()}
    if "arrayValue" in v:
        vals = v["arrayValue"].get("values") or []
        return [_fs_unval(x) for x in vals]
    for k in ("stringValue", "booleanValue", "doubleValue"):
        if k in v:
            return v[k]
    if "integerValue" in v:
        try:
            return int(v["integerValue"])
        except (TypeError, ValueError):
            return 0
    return None


def _default_http(
    method: str,
    url: str,
    body: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    form: bool = False,
    timeout: float = 20.0,
) -> dict[str, Any] | list[Any]:
    data: bytes | None = None
    headers: dict[str, str] = {"User-Agent": "NenKore/2.6.0"}
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        msg = ""
        try:
            err_body = json.loads(exc.read().decode("utf-8", errors="ignore"))
            if isinstance(err_body, dict):
                err_obj = err_body.get("error")
                if isinstance(err_obj, dict):
                    msg = str(err_obj.get("message") or "")
                elif err_obj:
                    msg = str(err_obj)
                elif err_body.get("message"):
                    msg = str(err_body.get("message"))
        except Exception:
            msg = ""
        raise RuntimeError(f"{exc.code} {msg}".strip()) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from None


def _friendly_auth_error(exc: Exception) -> str:
    raw = str(exc or "").strip()
    for code, friendly in _FIREBASE_ERROR_MESSAGES.items():
        if code in raw:
            return friendly
    return redact_secrets(raw) or "Authentication failed."


class CloudPortalManager:
    """Manages Firebase user authentication, profile, AgRemote plans, banners, and admin sync."""

    def __init__(
        self,
        config_dir: Path,
        *,
        portal_url: str = "",
        firebase_api_key: str = "",
        firebase_project_id: str = "",
        http_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.config_dir = Path(config_dir).expanduser()
        self.auth_file = self.config_dir / "account_auth.json"
        self.portal_url = (
            portal_url or os.environ.get("TCC_PORTAL_URL") or DEFAULT_PORTAL_URL
        ).strip().rstrip("/")
        self.firebase_api_key = (
            firebase_api_key or os.environ.get("TCC_FIREBASE_API_KEY") or DEFAULT_FIREBASE_API_KEY
        ).strip()
        self.firebase_project_id = (
            firebase_project_id or os.environ.get("TCC_FIREBASE_PROJECT_ID") or DEFAULT_FIREBASE_PROJECT_ID
        ).strip()
        self._http = http_fn or _default_http

        self._lock = threading.RLock()
        self._pending_pairs: dict[str, float] = {}
        self._id_token: str = ""
        self._id_token_exp: float = 0.0
        self._auth: dict[str, Any] = self._load_auth_file()

        self._plans_catalog: list[dict[str, Any]] = [
            dict(p, limits=dict(p["limits"])) for p in DEFAULT_PLANS
        ]
        self._default_plan: str = "free"
        self._plan: dict[str, Any] = {
            "tier": "free",
            "planId": "free",
            "trial": False,
            "proUntil": 0.0,
            "limits": dict(DEFAULT_PLANS[0]["limits"]),
        }
        self._remote_policy: dict[str, Any] = {
            "screenEnabled": True,
            "screenDisabled": False,
            "maxScreenWidth": 1920,
            "maxScreenQuality": 80,
            "minScreenInterval": 500,
            "heartbeatSeconds": 180,
            "termsVersion": "1.1",
            "minAppVersion": "",
            "voiceSttEnabled": True,
            "parallelWorkersAllowed": True,
            "userMessage": "",
            "bannerMessage": "",
            "announcement": "",
            "beta": False,
        }
        self._gate_blocked: bool = False
        self._gate_reason: str = ""
        self._safety_policy: dict[str, Any] = {}
        self._ban_active: bool = False
        self._ban_until: float = 0.0
        self._ban_reason: str = ""
        self._is_admin: bool = False
        self._devices: list[dict[str, Any]] = []
        self._sync_status: dict[str, Any] = {"last": 0.0, "error": "", "ok": False}

    # ------------------------------------------------------------------
    # Config & Storage (0o600 atomic)
    # ------------------------------------------------------------------

    @property
    def firestore_base(self) -> str:
        return f"https://firestore.googleapis.com/v1/projects/{self.firebase_project_id}/databases/(default)/documents"

    def configure(
        self,
        *,
        portal_url: str | None = None,
        firebase_api_key: str | None = None,
        firebase_project_id: str | None = None,
    ) -> None:
        with self._lock:
            if portal_url is not None and portal_url.strip():
                self.portal_url = portal_url.strip().rstrip("/")
            if firebase_api_key is not None and firebase_api_key.strip():
                self.firebase_api_key = firebase_api_key.strip()
            if firebase_project_id is not None and firebase_project_id.strip():
                self.firebase_project_id = firebase_project_id.strip()

    def _load_auth_file(self) -> dict[str, Any]:
        if not self.auth_file.is_file():
            return {}
        try:
            data = json.loads(self.auth_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_auth_file(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".account_auth.", dir=str(self.config_dir), text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._auth, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self.auth_file)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def is_cloud_configured(self) -> bool:
        with self._lock:
            return bool(self.portal_url and self.firebase_api_key and self.firebase_project_id)

    def is_authenticated(self) -> bool:
        with self._lock:
            return bool(self._auth.get("uid") and self._auth.get("refresh_token"))

    def get_fixed_tunnel(self) -> dict[str, str] | None:
        with self._lock:
            fixed = self._auth.get("fixed")
            if isinstance(fixed, dict) and fixed.get("host") and fixed.get("token"):
                return {"host": str(fixed["host"]), "token": str(fixed["token"])}
            return None

    def get_screen_limits(self) -> dict[str, Any]:
        with self._lock:
            pl = self._plan.get("limits") or {}
            return {
                "screen_enabled": bool(self._remote_policy.get("screenEnabled", True)),
                "screen_disabled": bool(self._remote_policy.get("screenDisabled", False)),
                "max_width": min(
                    _clamp_int(self._remote_policy.get("maxScreenWidth"), 640, 1920, 1920),
                    _clamp_int(pl.get("maxScreenWidth"), 640, 1920, 1920),
                ),
                "max_quality": min(
                    _clamp_int(self._remote_policy.get("maxScreenQuality"), 30, 80, 80),
                    _clamp_int(pl.get("maxScreenQuality"), 30, 80, 80),
                ),
                "min_interval": max(
                    _clamp_int(self._remote_policy.get("minScreenInterval"), 500, 10000, 500),
                    _clamp_int(pl.get("minScreenInterval"), 500, 10000, 500),
                ),
            }

    def public_status(self) -> dict[str, Any]:
        """Return safe UI-facing account/plan/portal status (NEVER includes refresh/ID tokens)."""
        with self._lock:
            if not (self.portal_url and self.firebase_api_key and self.firebase_project_id):
                return {
                    "open_core": True,
                    "authenticated": True,
                    "gate_required": False,
                    "user": {
                        "uid": "local",
                        "email": "local@nenkore.open",
                        "display_name": "NenKore Local Studio",
                        "photo": "",
                        "device_id": socket.gethostname()[:60],
                        "created": 0.0,
                    },
                    "is_admin": False,
                    "plan": {
                        "tier": "open-core",
                        "plan_id": "open-core",
                        "name_ar": "نسخة مفتوحة المصدر (MIT)",
                        "name_en": "Open-Core (MIT)",
                        "trial": False,
                        "pro_until": 0.0,
                        "limits": {
                            "maxDevices": 1,
                            "fixedLink": False,
                            "screenStream": False,
                            "maxScreenWidth": 1280,
                            "maxScreenQuality": 60,
                            "minScreenInterval": 1000,
                            "beta": False,
                        },
                        "beta": False,
                        "screen_allowed": False,
                    },
                    "plans_catalog": [],
                    "banner_message": "",
                    "user_message": "",
                    "announcement": "",
                    "terms_required_version": "1.1",
                    "terms_accepted_version": "1.1",
                    "terms_accepted_at": 0.0,
                    "needs_terms_acceptance": False,
                    "min_app_version": "",
                    "voice_stt_enabled": True,
                    "parallel_workers_allowed": True,
                    "gate_blocked": False,
                    "gate_reason": "",
                    "ban_active": False,
                    "ban_until": 0.0,
                    "ban_reason": "",
                    "safety_policy": {},
                    "devices": [],
                    "fixed_host": "",
                    "portal_url": "",
                    "user_portal_url": "",
                    "upgrade_url": "",
                    "admin_url": "",
                    "firebase_project_id": "",
                    "sync_status": {"last": 0.0, "error": "", "ok": True},
                }

            authed = bool(self._auth.get("uid") and self._auth.get("refresh_token"))
            now = time.time()
            until = float(self._plan.get("proUntil") or 0.0)
            is_pro = authed and self._plan.get("tier") == "pro" and until > now
            plan_limits = dict(self._plan.get("limits") or DEFAULT_PLANS[0]["limits"])
            if not is_pro:
                plan_limits = dict(self._plan_limits_for(self._default_plan, False))

            user = (
                {
                    "uid": str(self._auth.get("uid") or ""),
                    "email": str(self._auth.get("email") or ""),
                    "display_name": str(self._auth.get("display_name") or ""),
                    "photo": str(self._auth.get("photo") or ""),
                    "device_id": str(self._auth.get("device_id") or ""),
                    "created": float(self._auth.get("created") or 0.0),
                }
                if authed
                else None
            )

            fixed = self._auth.get("fixed")
            fixed_host = str(fixed.get("host") or "") if isinstance(fixed, dict) else ""
            active_plan_id = str(self._plan.get("planId") or "free") if is_pro else self._default_plan
            active_plan_obj = self._find_plan(active_plan_id) or DEFAULT_PLANS[0]

            return {
                "authenticated": authed,
                "gate_required": not authed,
                "user": user,
                "is_admin": bool(self._is_admin) if authed else False,
                "plan": {
                    "tier": "pro" if is_pro else ("free" if authed else "unlinked"),
                    "plan_id": active_plan_id,
                    "name_ar": str(active_plan_obj.get("nameAr") or active_plan_obj.get("name") or active_plan_id),
                    "name_en": str(active_plan_obj.get("nameEn") or active_plan_obj.get("name") or active_plan_id),
                    "trial": bool(self._plan.get("trial")) if is_pro else False,
                    "pro_until": until if is_pro else 0.0,
                    "limits": plan_limits,
                    "beta": bool(self._remote_policy.get("beta") or plan_limits.get("beta")),
                    "screen_allowed": bool(
                        is_pro
                        and plan_limits.get("screenStream", False)
                        and self._remote_policy.get("screenEnabled", True)
                        and not self._remote_policy.get("screenDisabled", False)
                    ),
                },
                "plans_catalog": [
                    {
                        "id": str(p.get("id") or ""),
                        "name": str(p.get("name") or p.get("nameEn") or p.get("id") or ""),
                        "nameAr": str(p.get("nameAr") or p.get("name") or p.get("id") or ""),
                        "nameEn": str(p.get("nameEn") or p.get("name") or p.get("id") or ""),
                        "priceMonthly": float(p.get("priceMonthly") or 0),
                        "priceYearly": float(p.get("priceYearly") or 0),
                        "currency": str(p.get("currency") or "USD"),
                        "trialDays": int(p.get("trialDays") or 0),
                        "popular": bool(p.get("popular", False)),
                        "enabled": bool(p.get("enabled", True)),
                        "open": bool(p.get("open", True)),
                        "sort": int(p.get("sort") or 0),
                        "featuresAr": list(p.get("featuresAr") or []),
                        "featuresEn": list(p.get("featuresEn") or []),
                        "limits": dict(p.get("limits") or {}),
                    }
                    for p in sorted(
                        (x for x in self._plans_catalog if isinstance(x, dict) and x.get("enabled", True) is not False),
                        key=lambda x: int(x.get("sort") or 0),
                    )
                ],
                "banner_message": str(self._remote_policy.get("bannerMessage") or ""),
                "user_message": str(self._remote_policy.get("userMessage") or ""),
                "announcement": str(self._remote_policy.get("announcement") or ""),
                "terms_required_version": str(self._remote_policy.get("termsVersion") or "1.1"),
                "terms_accepted_version": str(self._auth.get("terms_version") or ""),
                "terms_accepted_at": float(self._auth.get("terms_accepted_at") or 0.0),
                "needs_terms_acceptance": bool(
                    authed
                    and str(self._auth.get("terms_version") or "")
                    != str(self._remote_policy.get("termsVersion") or "1.1")
                ),
                "min_app_version": str(self._remote_policy.get("minAppVersion") or ""),
                "voice_stt_enabled": bool(self._remote_policy.get("voiceSttEnabled", True)),
                "parallel_workers_allowed": bool(self._remote_policy.get("parallelWorkersAllowed", True)),
                "gate_blocked": bool(self._gate_blocked),
                "gate_reason": str(self._gate_reason or ""),
                "ban_active": bool(self._ban_active),
                "ban_until": float(self._ban_until or 0.0),
                "ban_reason": str(self._ban_reason or ""),
                "safety_policy": dict(self._safety_policy),
                "devices": list(self._devices),
                "fixed_host": fixed_host,
                "portal_url": self.portal_url,
                "user_portal_url": f"{self.portal_url}/portal/",
                "upgrade_url": f"{self.portal_url}/upgrade/",
                "admin_url": f"{self.portal_url}/account",
                "firebase_project_id": self.firebase_project_id,
                "sync_status": dict(self._sync_status),
            }

    # ------------------------------------------------------------------
    # Firebase Auth & Firestore Primitives
    # ------------------------------------------------------------------

    def _ensure_id_token(self) -> str:
        with self._lock:
            if self._id_token and self._id_token_exp > time.time() + 60:
                return self._id_token
            rt = str(self._auth.get("refresh_token") or "")
        if not rt:
            raise RuntimeError("Not signed in.")

        resp = self._http(
            "POST",
            f"https://securetoken.googleapis.com/v1/token?key={self.firebase_api_key}",
            {"grant_type": "refresh_token", "refresh_token": rt},
            form=True,
        )
        if not isinstance(resp, dict) or not resp.get("id_token"):
            raise RuntimeError("Failed to refresh session token.")
        new_id = str(resp["id_token"])
        exp = time.time() + int(resp.get("expires_in") or 3600)
        new_rt = str(resp.get("refresh_token") or "")
        with self._lock:
            self._id_token = new_id
            self._id_token_exp = exp
            if new_rt and new_rt != self._auth.get("refresh_token"):
                self._auth["refresh_token"] = new_rt
                self._save_auth_file()
        return new_id

    def _fs_get(self, doc_path: str, *, token: str | None = None) -> dict[str, Any] | None:
        tok = token or self._ensure_id_token()
        try:
            doc = self._http("GET", f"{self.firestore_base}/{doc_path}", token=tok)
        except RuntimeError as exc:
            if str(exc).startswith("404"):
                return None
            raise
        if not isinstance(doc, dict):
            return None
        fields = doc.get("fields") or {}
        return {k: _fs_unval(v) for k, v in fields.items()}

    def _fs_patch(self, doc_path: str, fields: dict[str, Any], *, token: str | None = None) -> Any:
        tok = token or self._ensure_id_token()
        mask = "&".join("updateMask.fieldPaths=" + urllib.parse.quote(str(k)) for k in fields)
        url = f"{self.firestore_base}/{doc_path}?{mask}" if mask else f"{self.firestore_base}/{doc_path}"
        return self._http(
            "PATCH",
            url,
            {"fields": {str(k): _fs_val(v) for k, v in fields.items()}},
            token=tok,
        )

    def _fs_delete(self, doc_path: str, *, token: str | None = None) -> Any:
        tok = token or self._ensure_id_token()
        return self._http("DELETE", f"{self.firestore_base}/{doc_path}", token=tok)

    def _find_plan(self, plan_id: str) -> dict[str, Any] | None:
        target = str(plan_id or "").strip()
        for item in self._plans_catalog:
            if isinstance(item, dict) and str(item.get("id") or "").strip() == target:
                return item
        return None

    def _plan_limits_for(self, plan_id: str, is_paid: bool) -> dict[str, Any]:
        found = self._find_plan(plan_id) or (self._find_plan("pro") if is_paid else self._find_plan("free"))
        base = (found or {}).get("limits") if isinstance((found or {}).get("limits"), dict) else {}
        return {
            "maxDevices": _clamp_int(base.get("maxDevices"), 1, 1000, PRO_DEVICES if is_paid else FREE_DEVICES),
            "fixedLink": bool(base["fixedLink"]) if base.get("fixedLink") is not None else bool(is_paid),
            "screenStream": bool(base["screenStream"]) if base.get("screenStream") is not None else bool(is_paid),
            "maxScreenWidth": _clamp_int(base.get("maxScreenWidth"), 640, 1920, 1920 if is_paid else 1280),
            "maxScreenQuality": _clamp_int(base.get("maxScreenQuality"), 30, 80, 80 if is_paid else 60),
            "minScreenInterval": _clamp_int(base.get("minScreenInterval"), 500, 10000, 500 if is_paid else 1000),
            "beta": bool(base.get("beta")),
        }

    def _apply_user_profile(self, prof: dict[str, Any] | None) -> None:
        prof = prof or {}
        now = time.time()
        raw_hint = str(prof.get("plan") or "").strip()
        raw_plan = raw_hint or self._default_plan
        is_base = raw_plan in ("free", self._default_plan)
        until = float(prof.get("proUntil") or 0.0)
        is_paid = (not is_base) and until > now
        plan_id = raw_plan if is_paid else self._default_plan
        limits = self._plan_limits_for(plan_id, is_paid)
        if prof.get("maxDevices") is not None:
            limits["maxDevices"] = _clamp_int(prof.get("maxDevices"), 1, 1000, limits["maxDevices"])
        trial = bool(
            is_paid
            and prof.get("trialUsed")
            and not prof.get("paid")
            and (prof.get("proSource") or prof.get("source")) != "paypal"
        )
        self._plan = {
            "tier": "pro" if is_paid else "free",
            "planId": plan_id,
            "trial": trial,
            "proUntil": until if is_paid else 0.0,
            "limits": limits,
        }
        self._remote_policy["screenDisabled"] = bool(prof.get("screenDisabled"))
        self._remote_policy["userMessage"] = str(prof.get("adminMessage") or "")[:300]
        self._remote_policy["beta"] = bool(prof.get("beta") or limits.get("beta"))
        if prof.get("name") and not self._auth.get("display_name"):
            self._auth["display_name"] = str(prof["name"])

    def _match_banner(self, banners_doc: dict[str, Any] | None) -> str:
        items = (banners_doc or {}).get("items") if isinstance(banners_doc, dict) else None
        if not isinstance(items, list):
            return ""
        now = time.time()
        plan_id = str(self._plan.get("planId") or "free")
        tier = str(self._plan.get("tier") or "free")
        pro_until = float(self._plan.get("proUntil") or 0.0)
        for banner in items:
            if not isinstance(banner, dict) or banner.get("enabled") is False:
                continue
            msg = str(banner.get("messageAr") or banner.get("message") or banner.get("messageEn") or "").strip()[:300]
            if not msg:
                continue
            target = str(banner.get("targetPlan") or "all").strip()
            if target not in ("all", plan_id, tier):
                continue
            try:
                exp_days = float(banner.get("expiringDays") or 0)
            except (TypeError, ValueError):
                exp_days = 0.0
            if exp_days > 0 and not (pro_until > now and (pro_until - now) <= exp_days * 86400):
                continue
            return msg
        return ""

    # ------------------------------------------------------------------
    # Authentication Actions
    # ------------------------------------------------------------------

    def begin_google_pair(self, local_port: int) -> dict[str, Any]:
        """Generate a one-time CSRF state token and AgRemote Google Sign-In pairing URL."""
        state = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            # Prune expired states
            self._pending_pairs = {k: v for k, v in self._pending_pairs.items() if v > now}
            self._pending_pairs[state] = now + 600.0
        pair_url = f"{self.portal_url}/pair?port={int(local_port)}&state={state}"
        return {"ok": True, "state": state, "pair_url": pair_url}

    def has_pending_pair_state(self, state: str) -> bool:
        if not state:
            return False
        now = time.time()
        with self._lock:
            exp = self._pending_pairs.get(state, 0.0)
            return exp > now

    def complete_google_pair(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Finish Google pairing after localhost `/pair` receives hash parameters."""
        state = str(payload.get("state") or "").strip()
        uid = str(payload.get("uid") or "").strip()
        rt = str(payload.get("rt") or payload.get("refresh_token") or "").strip()
        email = str(payload.get("email") or "").strip()
        name = str(payload.get("name") or payload.get("display_name") or "").strip()
        photo = str(payload.get("photo") or "").strip()

        with self._lock:
            exp = self._pending_pairs.pop(state, 0.0)
            if exp < time.time():
                return {"ok": False, "error": "Pairing session expired or invalid. Please try again."}
            if not uid or not rt:
                return {"ok": False, "error": "Incomplete Google sign-in credentials."}

            device_id = str(self._auth.get("device_id") or "") or f"pc-{secrets.token_hex(8)}"
            self._auth = {
                "uid": uid,
                "email": email,
                "display_name": name or (email.split("@")[0] if "@" in email else "User"),
                "photo": photo,
                "refresh_token": rt,
                "device_id": device_id,
                "created": float(self._auth.get("created") or time.time()),
                "registered": False,
                "fixed": None,
                "renewed": 0.0,
            }
            self._id_token = ""
            self._id_token_exp = 0.0
            self._save_auth_file()

        warning = ""
        try:
            self.sync()
        except Exception as exc:
            warning = redact_secrets(str(exc))[:180]
        return {"ok": True, "warning": warning, "auth": self.public_status()}

    def sign_in_email(
        self,
        email: str,
        password: str,
        *,
        terms_accepted: bool = False,
        terms_version: str = "",
    ) -> dict[str, Any]:
        """Sign in using Firebase Email & Password authentication."""
        clean_email = str(email or "").strip().lower()
        raw_pw = str(password or "")
        if not clean_email or "@" not in clean_email:
            return {"ok": False, "error": "Please enter a valid email address."}
        if len(raw_pw) < 6:
            return {"ok": False, "error": "Password must be at least 6 characters."}

        try:
            resp = self._http(
                "POST",
                f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={self.firebase_api_key}",
                {"email": clean_email, "password": raw_pw, "returnSecureToken": True},
            )
        except Exception as exc:
            return {"ok": False, "error": _friendly_auth_error(exc)}

        if not isinstance(resp, dict) or not resp.get("localId") or not resp.get("refreshToken"):
            return {"ok": False, "error": "Unexpected response from authentication server."}

        with self._lock:
            device_id = str(self._auth.get("device_id") or "") or f"pc-{secrets.token_hex(8)}"
            self._auth = {
                "uid": str(resp["localId"]),
                "email": str(resp.get("email") or clean_email),
                "display_name": str(resp.get("displayName") or clean_email.split("@")[0]),
                "photo": str(resp.get("profilePicture") or ""),
                "refresh_token": str(resp["refreshToken"]),
                "device_id": device_id,
                "created": float(self._auth.get("created") or time.time()),
                "registered": False,
                "fixed": None,
                "renewed": 0.0,
                "terms_version": (
                    (str(terms_version or "").strip() or str(self._remote_policy.get("termsVersion") or "1.1"))
                    if terms_accepted
                    else str(self._auth.get("terms_version") or "")
                ),
                "terms_accepted_at": (
                    time.time()
                    if terms_accepted
                    else float(self._auth.get("terms_accepted_at") or 0.0)
                ),
            }
            self._id_token = str(resp.get("idToken") or "")
            self._id_token_exp = time.time() + int(resp.get("expiresIn") or 3600)
            self._save_auth_file()

        if terms_accepted:
            try:
                self._fs_patch(
                    f"users/{resp['localId']}",
                    {
                        "termsVersion": str(self._auth.get("terms_version") or "1.1"),
                        "termsAcceptedAt": float(self._auth.get("terms_accepted_at") or time.time()),
                    },
                    token=self._id_token,
                )
            except Exception:
                pass

        warning = ""
        try:
            self.sync()
        except Exception as exc:
            warning = redact_secrets(str(exc))[:180]
        return {"ok": True, "warning": warning, "auth": self.public_status()}

    def sign_up_email(
        self,
        email: str,
        password: str,
        display_name: str = "",
        *,
        terms_accepted: bool = False,
        terms_version: str = "",
    ) -> dict[str, Any]:
        """Create a new Firebase account (honoring AgRemote `config/flags.pauseSignups`)."""
        clean_email = str(email or "").strip().lower()
        raw_pw = str(password or "")
        clean_name = str(display_name or "").strip()[:80]
        if not clean_email or "@" not in clean_email:
            return {"ok": False, "error": "Please enter a valid email address."}
        if len(raw_pw) < 6:
            return {"ok": False, "error": "Password must be at least 6 characters."}

        try:
            resp = self._http(
                "POST",
                f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={self.firebase_api_key}",
                {"email": clean_email, "password": raw_pw, "returnSecureToken": True},
            )
        except Exception as exc:
            return {"ok": False, "error": _friendly_auth_error(exc)}

        if not isinstance(resp, dict) or not resp.get("localId") or not resp.get("refreshToken"):
            return {"ok": False, "error": "Unexpected response creating account."}

        uid = str(resp["localId"])
        id_tok = str(resp.get("idToken") or "")
        rt = str(resp["refreshToken"])

        # Honor admin dashboard pauseSignups flag
        try:
            flags = self._fs_get("config/flags", token=id_tok) or {}
            if flags.get("pauseSignups"):
                is_adm = bool(self._fs_get(f"admins/{urllib.parse.quote(clean_email)}", token=id_tok))
                if not is_adm:
                    try:
                        self._http(
                            "POST",
                            f"https://identitytoolkit.googleapis.com/v1/accounts:delete?key={self.firebase_api_key}",
                            {"idToken": id_tok},
                        )
                    except Exception:
                        pass
                    return {
                        "ok": False,
                        "error": "New account sign-ups are temporarily paused by the administrator.",
                    }
        except Exception:
            pass

        final_name = clean_name or clean_email.split("@")[0]
        if clean_name and id_tok:
            try:
                self._http(
                    "POST",
                    f"https://identitytoolkit.googleapis.com/v1/accounts:update?key={self.firebase_api_key}",
                    {"idToken": id_tok, "displayName": final_name, "returnSecureToken": False},
                )
            except Exception:
                pass

        with self._lock:
            device_id = str(self._auth.get("device_id") or "") or f"pc-{secrets.token_hex(8)}"
            self._auth = {
                "uid": uid,
                "email": clean_email,
                "display_name": final_name,
                "photo": "",
                "refresh_token": rt,
                "device_id": device_id,
                "created": time.time(),
                "registered": False,
                "fixed": None,
                "renewed": 0.0,
                "terms_version": (
                    (str(terms_version or "").strip() or str(self._remote_policy.get("termsVersion") or "1.1"))
                    if terms_accepted
                    else ""
                ),
                "terms_accepted_at": time.time() if terms_accepted else 0.0,
            }
            self._id_token = id_tok
            self._id_token_exp = time.time() + int(resp.get("expiresIn") or 3600)
            self._save_auth_file()

        try:
            u_patch: dict[str, Any] = {
                "email": clean_email,
                "name": final_name,
                "plan": "free",
                "createdAt": time.time(),
            }
            if terms_accepted:
                u_patch["termsVersion"] = str(self._auth.get("terms_version") or "1.1")
                u_patch["termsAcceptedAt"] = float(self._auth.get("terms_accepted_at") or time.time())
            self._fs_patch(
                f"users/{uid}",
                u_patch,
                token=id_tok,
            )
        except Exception:
            pass

        warning = ""
        try:
            self.sync()
        except Exception as exc:
            warning = redact_secrets(str(exc))[:180]
        return {"ok": True, "warning": warning, "auth": self.public_status()}

    def accept_terms(self, version: str = "") -> dict[str, Any]:
        """Record user acceptance of NenKore Terms & Conditions locally and in Firestore."""
        if not self.is_authenticated():
            return {"ok": False, "error": "Sign in first to accept the terms."}
        with self._lock:
            ver = (
                str(version or "").strip()[:20]
                or str(self._remote_policy.get("termsVersion") or "1.1")
            )
            now = time.time()
            self._auth["terms_version"] = ver
            self._auth["terms_accepted_at"] = now
            uid = str(self._auth.get("uid") or "")
            self._save_auth_file()
        warning = ""
        try:
            tok = self._ensure_id_token()
            self._fs_patch(
                f"users/{uid}",
                {"termsVersion": ver, "termsAcceptedAt": now},
                token=tok,
            )
        except Exception as exc:
            warning = redact_secrets(str(exc))[:180]
        return {"ok": True, "warning": warning, "auth": self.public_status()}

    def send_password_reset(self, email: str) -> dict[str, Any]:
        clean_email = str(email or "").strip().lower()
        if not clean_email or "@" not in clean_email:
            return {"ok": False, "error": "Please enter a valid email address."}
        try:
            self._http(
                "POST",
                f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={self.firebase_api_key}",
                {"requestType": "PASSWORD_RESET", "email": clean_email},
            )
        except Exception as exc:
            return {"ok": False, "error": _friendly_auth_error(exc)}
        return {"ok": True, "email": clean_email}

    def update_profile(self, *, display_name: str) -> dict[str, Any]:
        clean_name = str(display_name or "").strip()[:80]
        if not clean_name:
            return {"ok": False, "error": "Display name cannot be empty."}
        if not self.is_authenticated():
            return {"ok": False, "error": "Not signed in."}

        uid = str(self._auth.get("uid") or "")
        warning = ""
        try:
            tok = self._ensure_id_token()
            self._http(
                "POST",
                f"https://identitytoolkit.googleapis.com/v1/accounts:update?key={self.firebase_api_key}",
                {"idToken": tok, "displayName": clean_name, "returnSecureToken": False},
            )
            self._fs_patch(f"users/{uid}", {"name": clean_name}, token=tok)
        except Exception as exc:
            warning = redact_secrets(str(exc))[:180]

        with self._lock:
            self._auth["display_name"] = clean_name
            self._save_auth_file()
        return {"ok": True, "warning": warning, "auth": self.public_status()}

    def sign_out(self, *, remove_device: bool = False) -> dict[str, Any]:
        with self._lock:
            device_id = str(self._auth.get("device_id") or "")
            was_authed = self.is_authenticated()

        if remove_device and was_authed and device_id:
            try:
                self._fs_delete(f"devices/{device_id}")
            except Exception:
                pass

        with self._lock:
            self._auth = {}
            self._id_token = ""
            self._id_token_exp = 0.0
            self._is_admin = False
            self._devices = []
            self._gate_blocked = False
            self._gate_reason = ""
            self._plan = {
                "tier": "free",
                "planId": "free",
                "trial": False,
                "proUntil": 0.0,
                "limits": dict(DEFAULT_PLANS[0]["limits"]),
            }
            self._remote_policy.update(
                userMessage="",
                bannerMessage="",
                announcement="",
                beta=False,
                screenDisabled=False,
            )
            self._sync_status = {"last": 0.0, "error": "", "ok": False}
            try:
                self.auth_file.unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": True, "auth": self.public_status()}

    # ------------------------------------------------------------------
    # Cloud Heartbeat, Plans, Devices, Coupons & Admin Portal
    # ------------------------------------------------------------------

    def sync(
        self,
        *,
        public_link: str = "",
        lan_link: str = "",
        remote_port: int = 8785,
        app_version: str = "2.6.0",
        ag_connected: bool = True,
        cloudflared_ok: bool = False,
        telemetry: dict[str, Any] | None = None,
        on_renew_request: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Sync account plan, admin role, banners, fixed tunnel, and device heartbeat with AgRemote Firestore."""
        if not self.is_authenticated():
            return self.public_status()

        try:
            tok = self._ensure_id_token()
            with self._lock:
                uid = str(self._auth.get("uid") or "")
                email = str(self._auth.get("email") or "")
                device_id = str(self._auth.get("device_id") or "") or f"pc-{secrets.token_hex(8)}"
                created = float(self._auth.get("created") or time.time())
                self._auth["device_id"] = device_id
                self._auth["created"] = created

            # 1. Plans catalog
            try:
                plans_doc = self._fs_get("config/plans", token=tok) or {}
                items = plans_doc.get("items")
                if isinstance(items, list) and items:
                    self._plans_catalog = items
                    self._default_plan = str(plans_doc.get("defaultPlan") or "free")
            except Exception:
                pass

            # 2. User profile & plan
            prof = self._fs_get(f"users/{uid}", token=tok) or {}
            with self._lock:
                self._apply_user_profile(prof)
                cloud_tv = str(prof.get("termsVersion") or "").strip()[:20]
                if cloud_tv and cloud_tv != str(self._auth.get("terms_version") or ""):
                    self._auth["terms_version"] = cloud_tv
                    if prof.get("termsAcceptedAt"):
                        try:
                            self._auth["terms_accepted_at"] = float(prof.get("termsAcceptedAt"))
                        except (TypeError, ValueError):
                            pass
                    self._save_auth_file()

            # 3. Admin check (`admins/{email}`)
            is_admin = False
            if email:
                try:
                    adm_doc = self._fs_get(f"admins/{urllib.parse.quote(email.lower())}", token=tok)
                    if adm_doc is None and email != email.lower():
                        adm_doc = self._fs_get(f"admins/{urllib.parse.quote(email)}", token=tok)
                    is_admin = adm_doc is not None
                except Exception:
                    is_admin = False
            with self._lock:
                self._is_admin = is_admin

            # 4. Query user's linked PCs
            devices_list: list[dict[str, Any]] = []
            try:
                query_body = {
                    "structuredQuery": {
                        "from": [{"collectionId": "devices"}],
                        "where": {
                            "fieldFilter": {
                                "field": {"fieldPath": "owner"},
                                "op": "EQUAL",
                                "value": {"stringValue": uid},
                            }
                        },
                    }
                }
                rows = self._http("POST", f"{self.firestore_base}:runQuery", query_body, token=tok)
                if isinstance(rows, list):
                    for row in rows:
                        doc = row.get("document") if isinstance(row, dict) else None
                        if not isinstance(doc, dict):
                            continue
                        did = str(doc.get("name") or "").rsplit("/", 1)[-1]
                        fields = {k: _fs_unval(v) for k, v in (doc.get("fields") or {}).items()}
                        devices_list.append(
                            {
                                "id": did,
                                "name": str(fields.get("name") or did),
                                "os": str(fields.get("os") or ""),
                                "version": str(fields.get("version") or ""),
                                "last_seen": float(fields.get("lastSeen") or 0.0),
                                "tunnel_mode": str(fields.get("tunnelMode") or "quick"),
                                "is_current": did == device_id,
                                "revoked": bool(fields.get("revoked")),
                            }
                        )
            except Exception:
                pass

            # 5. Device quota check (only before first registration)
            with self._lock:
                registered = bool(self._auth.get("registered"))
                max_devices = int((self._plan.get("limits") or {}).get("maxDevices") or FREE_DEVICES)
            known_ids = {d["id"] for d in devices_list}
            if not registered and device_id not in known_ids and len(known_ids) >= max_devices:
                with self._lock:
                    self._gate_blocked = True
                    self._gate_reason = f"Device limit reached ({max_devices}). Remove an old PC or upgrade your plan."
                    self._devices = devices_list
                    self._sync_status = {"last": time.time(), "error": "device limit", "ok": False}
                return self.public_status()

            # 6. Patch this computer's heartbeat + private link
            os_label = (
                f"macOS {platform.mac_ver()[0]}"
                if platform.system() == "Darwin"
                else f"{platform.system()} {platform.release()}"
            )
            with self._lock:
                tunnel_mode = "fixed" if self._auth.get("fixed") else "quick"
                renewed_ack = float(self._auth.get("renewed") or 0.0)
            self._fs_patch(
                f"devices/{device_id}",
                {
                    "owner": uid,
                    "ownerEmail": email,
                    "name": socket.gethostname(),
                    "os": os_label,
                    "lastSeen": time.time(),
                    "version": app_version,
                    "created": created,
                    "renewAck": renewed_ack,
                    "tunnelMode": tunnel_mode,
                    "agConnected": bool(ag_connected),
                    "agRunning": True,
                    "cloudflared": bool(cloudflared_ok),
                    "appSlug": "nenkore",
                },
                token=tok,
            )
            self._fs_patch(
                f"devices/{device_id}/private/link",
                {"link": public_link or "", "lan": lan_link or ""},
                token=tok,
            )
            if isinstance(telemetry, dict) and telemetry:
                safe_accounts: list[dict[str, Any]] = []
                for item in (telemetry.get("ai_accounts") or [])[:25]:
                    if not isinstance(item, dict):
                        continue
                    safe_accounts.append(
                        {
                            "role": redact_secrets(str(item.get("role") or ""))[:40],
                            "email": redact_secrets(str(item.get("email") or ""))[:120],
                            "tier": str(item.get("tier") or "Free")[:24],
                            "state": str(item.get("state") or "")[:24],
                            "geminiWeekly": item.get("gemini_weekly"),
                            "claudeWeekly": item.get("claude_weekly"),
                        }
                    )
                t_patch: dict[str, Any] = {
                    "aiAccountsCount": int(telemetry.get("ai_accounts_count") or len(safe_accounts)),
                    "aiAccounts": safe_accounts,
                    "dailyTokens": int(telemetry.get("daily_tokens") or 0),
                    "dailyTurns": int(telemetry.get("daily_turns") or 0),
                    "totalTokens": int(telemetry.get("total_tokens") or 0),
                    "tokensDate": str(telemetry.get("tokens_date") or "")[:16],
                    "remoteEnabled": bool(telemetry.get("remote_enabled", False)),
                    "publicLink": redact_secrets(str(public_link or telemetry.get("public_link") or ""))[:240],
                    "lanLink": redact_secrets(str(lan_link or telemetry.get("lan_link") or ""))[:160],
                    "tunnelMode": str(telemetry.get("tunnel_mode") or tunnel_mode)[:24],
                    "hasRemotePassword": bool(telemetry.get("has_remote_password", False)),
                    "connectedPhones": int(telemetry.get("connected_phones") or 0),
                    "telemetryUpdatedAt": time.time(),
                }
                try:
                    self._fs_patch(f"users/{uid}", t_patch, token=tok)
                except Exception:
                    pass
            with self._lock:
                if not self._auth.get("registered"):
                    self._auth["registered"] = True
                    self._save_auth_file()

            # Ensure current PC appears in devices list
            if device_id not in known_ids:
                devices_list.insert(
                    0,
                    {
                        "id": device_id,
                        "name": socket.gethostname(),
                        "os": os_label,
                        "version": app_version,
                        "last_seen": time.time(),
                        "tunnel_mode": tunnel_mode,
                        "is_current": True,
                        "revoked": False,
                    },
                )
            with self._lock:
                self._devices = devices_list

            # 7. Pro fixed tunnel check
            is_pro = self._plan.get("tier") == "pro" and float(self._plan.get("proUntil") or 0.0) > time.time()
            fixed_allowed = is_pro and bool((self._plan.get("limits") or {}).get("fixedLink", True))
            if not fixed_allowed:
                with self._lock:
                    if self._auth.get("fixed"):
                        self._auth["fixed"] = None
                        self._save_auth_file()
            elif not self._auth.get("fixed"):
                try:
                    r = self._http(
                        "POST",
                        f"{self.portal_url}/api/pro/tunnel",
                        {"deviceId": device_id, "port": int(remote_port)},
                        token=tok,
                    )
                    if isinstance(r, dict) and r.get("hostname") and r.get("token"):
                        with self._lock:
                            self._auth["fixed"] = {"host": str(r["hostname"]), "token": str(r["token"])}
                            self._save_auth_file()
                except Exception:
                    pass

            # 8. App config, banners, and gates
            try:
                app_doc = self._fs_get("config/app", token=tok) or {}
            except Exception:
                app_doc = {}
            try:
                banners_doc = self._fs_get("config/banners", token=tok) or {}
            except Exception:
                banners_doc = {}
            try:
                safety_doc = self._fs_get("config/safety_policy", token=tok) or {}
            except Exception:
                safety_doc = {}

            reason = ""
            ban_active = False
            ban_until = 0.0
            ban_reason = ""
            if app_doc.get("killSwitch"):
                reason = "Application is temporarily paused by administrator."
            else:
                try:
                    blk_doc = self._fs_get(f"blocked/{uid}", token=tok)
                    if isinstance(blk_doc, dict) and blk_doc:
                        b_until = float(blk_doc.get("until") or 0.0)
                        if b_until <= 0.0 or b_until > time.time():
                            ban_active = True
                            ban_until = b_until
                            ban_reason = str(
                                blk_doc.get("reason") or "Account is suspended by administrator."
                            )[:300]
                            reason = ban_reason
                except Exception:
                    pass
                if not reason:
                    try:
                        dev_doc = self._fs_get(f"devices/{device_id}", token=tok) or {}
                        if dev_doc.get("revoked"):
                            reason = "This computer was revoked by administrator."
                        else:
                            ask_renew = dev_doc.get("renewAt")
                            if ask_renew and float(ask_renew) != float(self._auth.get("renewed") or 0.0):
                                with self._lock:
                                    self._auth["renewed"] = float(ask_renew)
                                    self._save_auth_file()
                                if on_renew_request is not None:
                                    on_renew_request()
                    except Exception:
                        pass

            with self._lock:
                self._remote_policy["screenEnabled"] = (
                    True if app_doc.get("screenEnabled") is None else bool(app_doc.get("screenEnabled"))
                )
                self._remote_policy["maxScreenWidth"] = _clamp_int(app_doc.get("maxScreenWidth"), 640, 1920, 1920)
                self._remote_policy["maxScreenQuality"] = _clamp_int(app_doc.get("maxScreenQuality"), 30, 80, 80)
                self._remote_policy["minScreenInterval"] = _clamp_int(app_doc.get("minScreenInterval"), 500, 10000, 500)
                self._remote_policy["heartbeatSeconds"] = _clamp_int(app_doc.get("heartbeatSeconds"), 60, 900, 180)
                if app_doc.get("termsVersion"):
                    self._remote_policy["termsVersion"] = str(app_doc.get("termsVersion")).strip()[:20]
                if app_doc.get("minAppVersion") is not None:
                    self._remote_policy["minAppVersion"] = str(app_doc.get("minAppVersion") or "").strip()[:24]
                if app_doc.get("voiceSttEnabled") is not None:
                    self._remote_policy["voiceSttEnabled"] = bool(app_doc.get("voiceSttEnabled"))
                if app_doc.get("parallelWorkersAllowed") is not None:
                    self._remote_policy["parallelWorkersAllowed"] = bool(app_doc.get("parallelWorkersAllowed"))
                self._remote_policy["announcement"] = str(app_doc.get("announcement") or "")[:300]
                self._remote_policy["bannerMessage"] = self._match_banner(banners_doc)
                if isinstance(safety_doc, dict) and safety_doc:
                    self._safety_policy = dict(safety_doc)
                self._ban_active = ban_active
                self._ban_until = ban_until
                self._ban_reason = ban_reason
                self._gate_blocked = bool(reason)
                self._gate_reason = reason
                self._sync_status = {"last": time.time(), "error": "", "ok": True}

        except Exception as exc:
            with self._lock:
                self._sync_status = {"last": time.time(), "error": redact_secrets(str(exc))[:200], "ok": False}
            raise

        return self.public_status()

    def redeem_coupon(self, code: str) -> dict[str, Any]:
        clean = str(code or "").strip().upper()
        if not clean:
            return {"ok": False, "error": "Please enter a coupon code."}
        if not self.is_authenticated():
            return {"ok": False, "error": "Sign in first to redeem a coupon."}
        try:
            tok = self._ensure_id_token()
            resp = self._http("POST", f"{self.portal_url}/api/coupons/redeem", {"code": clean}, token=tok)
            try:
                self.sync()
            except Exception:
                pass
            return {
                "ok": True,
                "result": resp if isinstance(resp, dict) else {"data": resp},
                "auth": self.public_status(),
            }
        except Exception as exc:
            return {"ok": False, "error": redact_secrets(str(exc))}

    def submit_payment_request(
        self,
        *,
        plan_id: str,
        cycle: str = "monthly",
        method: str = "instapay",
        reference: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        if not self.is_authenticated():
            return {"ok": False, "error": "Sign in first."}
        if not str(reference or "").strip():
            return {"ok": False, "error": "Payment reference / transaction ID is required."}
        try:
            tok = self._ensure_id_token()
            resp = self._http(
                "POST",
                f"{self.portal_url}/api/payments/request",
                {
                    "planId": str(plan_id or "pro").strip(),
                    "cycle": str(cycle or "monthly").strip(),
                    "method": str(method or "instapay").strip(),
                    "reference": str(reference).strip()[:120],
                    "note": str(note or "").strip()[:300],
                },
                token=tok,
            )
            return {"ok": True, "result": resp if isinstance(resp, dict) else {"data": resp}}
        except Exception as exc:
            return {"ok": False, "error": redact_secrets(str(exc))}

    def fetch_admin_overview(self) -> dict[str, Any]:
        """Fetch live AgRemote Admin Portal summary when signed in as an admin."""
        status = self.public_status()
        if not status["authenticated"]:
            return {
                "ok": False,
                "error": "Not signed in.",
                "is_admin": False,
                "admin_url": f"{self.portal_url}/account",
            }
        if not status["is_admin"]:
            return {
                "ok": True,
                "is_admin": False,
                "admin_url": f"{self.portal_url}/account",
                "message": "Your account does not have admin privileges.",
            }

        tok = self._ensure_id_token()
        overview: dict[str, Any] = {
            "ok": True,
            "is_admin": True,
            "admin_url": f"{self.portal_url}/account",
            "portal_url": self.portal_url,
            "revenue": None,
            "plans": None,
            "pending_payments": [],
            "errors": [],
        }
        for key, endpoint in (
            ("revenue", "/api/admin/revenue"),
            ("plans", "/api/admin/plans"),
            ("payments", "/api/admin/payments"),
        ):
            try:
                res = self._http("GET", f"{self.portal_url}{endpoint}", token=tok, timeout=12.0)
                if key == "payments":
                    items = res.get("items") if isinstance(res, dict) else (res if isinstance(res, list) else [])
                    overview["pending_payments"] = [
                        p for p in items if isinstance(p, dict) and str(p.get("status") or "pending") == "pending"
                    ][:20]
                else:
                    overview[key] = res
            except Exception as exc:
                overview["errors"].append(f"{endpoint}: {redact_secrets(str(exc))[:120]}")
        return overview

    def report_safety_violation(
        self,
        decision: dict[str, Any],
        *,
        source: str = "desktop_chat",
    ) -> dict[str, Any]:
        """Report a confirmed policy violation to Cloud Trust & Safety API (`/api/safety/report`)."""
        if not self.is_authenticated():
            return {"ok": False, "error": "Not signed in."}
        try:
            tok = self._ensure_id_token()
            payload = {
                "category": str(decision.get("category") or "policy_bypass")[:40],
                "ruleId": str(decision.get("rule_id") or "")[:64],
                "severity": str(decision.get("severity") or "severe")[:24],
                "excerpt": redact_secrets(str(decision.get("excerpt") or ""))[:140],
                "source": str(source or "desktop_chat")[:40],
                "localStrike": int(decision.get("strike_number") or 1),
            }
            resp = self._http("POST", f"{self.portal_url}/api/safety/report", payload, token=tok, timeout=12.0)
            if isinstance(resp, dict) and resp.get("banned"):
                with self._lock:
                    self._ban_active = True
                    self._ban_until = float(resp.get("banUntil") or 0.0)
                    self._ban_reason = str(resp.get("reasonAr") or decision.get("reason_ar") or "")[:300]
                    self._gate_blocked = True
                    self._gate_reason = self._ban_reason
            return resp if isinstance(resp, dict) else {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": redact_secrets(str(exc))[:180]}
