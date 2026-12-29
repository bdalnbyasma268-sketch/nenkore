"""Isolated opt-in Remote Control Gateway, Cloudflare tunnel supervisor, QR SVG, Live Screen & Mobile PWA.

Security invariants:
- OFF (`enabled=False`) by default until explicitly enabled by the user.
- Listens on its own dedicated port (default 8785), strictly separate from the main 127.0.0.1 desktop server.
- Protects all mobile endpoints with scrypt password hashing (>=8 chars), per-IP login rate limiting
  (5 failures / 5 min), and HttpOnly SameSite=Lax session cookies (only SHA-256 cookie hashes stored).
- Tap-to-click / keyboard input over live screen is OFF by default (`screen_control_enabled=False`).
- Zero `shell=True`; guaranteed process-group cleanup of `cloudflared` on disable/shutdown.
"""

from __future__ import annotations

import asyncio
import atexit
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aiohttp import web

from tonytak_cc.core.interfaces import redact_secrets
from tonytak_cc.core.remote_mobile_ui import (
    MOBILE_MANIFEST_JSON,
    MOBILE_PWA_HTML,
    NENKORE_ICON_SVG,
    render_mobile_login_html,
)

DEFAULT_REMOTE_PORT = 8785
REMOTE_COOKIE = "tcc_remote_tok"
_TRYCF_RE = re.compile(r"https://(?!api\.)([a-z0-9-]+\.trycloudflare\.com)")
_ALLOWED_KEYS = frozenset(
    {
        "Return",
        "BackSpace",
        "Escape",
        "Tab",
        "space",
        "Up",
        "Down",
        "Left",
        "Right",
        "Home",
        "End",
        "Page_Up",
        "Page_Down",
        "ctrl+c",
        "ctrl+v",
        "ctrl+a",
        "ctrl+z",
        "alt+Tab",
    }
)


def find_cloudflared_bin(preferred: str = "") -> str:
    """Locate an executable cloudflared binary without hardcoded user paths."""
    candidates: list[str] = []
    if preferred and preferred.strip():
        candidates.append(preferred.strip())
    which = shutil.which("cloudflared")
    if which:
        candidates.append(which)
    candidates.extend(
        [
            "/opt/antigravity-remote/cloudflared",
            str(Path.home() / ".local" / "bin" / "cloudflared"),
            "/usr/local/bin/cloudflared",
            "/usr/bin/cloudflared",
        ]
    )
    for cand in candidates:
        p = Path(cand).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return ""


def hash_remote_password(password: str) -> str:
    """Hash a remote password with scrypt and a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_remote_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored `scrypt$<salt>$<hash>` string."""
    if not password or not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=len(expected))
    return hmac.compare_digest(actual, expected)


def generate_qr_svg(data: str) -> str:
    """Generate a clean inline SVG QR code using the installed `qrcode` library."""
    if not data:
        return ""
    try:
        import qrcode
        import qrcode.image.svg

        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=2,
        )
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8", errors="ignore")
    except Exception:
        return ""


def get_lan_ip() -> str:
    """Best-effort local LAN IPv4 address for phones on the same Wi-Fi."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return ""


def _kill_proc_group(proc: subprocess.Popen[Any] | None) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except OSError:
            proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            try:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                proc.kill()
            proc.wait(timeout=2.0)
    except Exception:
        pass


def _screen_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    return env


def capture_screen_jpeg(*, max_width: int = 1280, quality: int = 60) -> tuple[bytes, int, int, str]:
    """Capture the X11 desktop via `scrot` and encode resized JPEG via Pillow."""
    scrot = shutil.which("scrot")
    if not scrot:
        return b"", 0, 0, "scrot is not installed."
    width = max(640, min(1920, int(max_width)))
    qual = max(30, min(80, int(quality)))
    fd, tmp_png = tempfile.mkstemp(prefix="tcc_screen_", suffix=".png")
    os.close(fd)
    tmp_path = Path(tmp_png)
    try:
        proc = subprocess.run(
            [scrot, "-o", str(tmp_path)],
            env=_screen_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            return b"", 0, 0, redact_secrets((proc.stderr or "scrot failed").strip())
        from PIL import Image

        with Image.open(tmp_path) as img:
            orig_w, orig_h = img.size
            rgb = img.convert("RGB")
            if orig_w > width:
                new_h = max(1, int(orig_h * (width / float(orig_w))))
                rgb = rgb.resize((width, new_h), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=qual, optimize=True)
            return out.getvalue(), orig_w, orig_h, ""
    except Exception as exc:
        return b"", 0, 0, redact_secrets(str(exc))
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def send_screen_input(
    *,
    action: str,
    x_norm: float = 0.0,
    y_norm: float = 0.0,
    screen_w: int = 1920,
    screen_h: int = 1080,
    text: str = "",
    key: str = "",
) -> tuple[bool, str]:
    """Send safe whitelisted X11 click/type/key input via `xdotool` (shell=False)."""
    xdotool = shutil.which("xdotool")
    if not xdotool:
        return False, "xdotool is not installed."
    act = str(action or "").strip().lower()
    env = _screen_env()

    if act in ("click", "right_click", "double_click", "move"):
        nx = max(0.0, min(1.0, float(x_norm)))
        ny = max(0.0, min(1.0, float(y_norm)))
        px = int(round(nx * max(1, screen_w)))
        py = int(round(ny * max(1, screen_h)))
        cmd = [xdotool, "mousemove", "--sync", str(px), str(py)]
        if act == "click":
            cmd.extend(["click", "1"])
        elif act == "right_click":
            cmd.extend(["click", "3"])
        elif act == "double_click":
            cmd.extend(["click", "--repeat", "2", "1"])
    elif act == "type":
        clean = str(text or "")[:400]
        if not clean:
            return False, "Text is empty."
        cmd = [xdotool, "type", "--clearmodifiers", "--delay", "12", "--", clean]
    elif act == "key":
        k = str(key or "").strip()
        if k not in _ALLOWED_KEYS:
            return False, f"Key '{k}' is not in the allowed key list."
        cmd = [xdotool, "key", "--clearmodifiers", k]
    else:
        return False, f"Unsupported action '{act}'."

    try:
        proc = subprocess.run(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode != 0:
            return False, redact_secrets((proc.stderr or "xdotool error").strip())
        return True, ""
    except Exception as exc:
        return False, redact_secrets(str(exc))


class RemoteControlManager:
    """Isolated opt-in Remote Mobile Gateway + Cloudflare tunnel supervisor."""

    def __init__(
        self,
        config_dir: Path,
        *,
        on_status_change: Callable[[dict[str, Any]], None] | None = None,
        get_fixed_tunnel: Callable[[], dict[str, str] | None] | None = None,
        get_screen_limits: Callable[[], dict[str, Any]] | None = None,
        chat_bridge: dict[str, Callable[..., Any]] | None = None,
    ) -> None:
        self.config_dir = Path(config_dir).expanduser()
        self.config_file = self.config_dir / "remote_control.json"
        self._on_status_change = on_status_change
        self._get_fixed_tunnel = get_fixed_tunnel
        self._get_screen_limits = get_screen_limits
        self._chat_bridge = chat_bridge or {}

        self._lock = threading.RLock()
        self._cfg: dict[str, Any] = self._load_config()
        self._login_failures: dict[str, list[float]] = {}

        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._bound_port: int = 0
        self._running: bool = False

        self._tunnel_proc: subprocess.Popen[str] | None = None
        self._tunnel_thread: threading.Thread | None = None
        self._tunnel_stop = threading.Event()
        self._public_url: str = ""
        self._tunnel_mode: str = "none"
        self._tunnel_status: str = "stopped"
        self._last_error: str = ""
        self._last_screen_size: tuple[int, int] = (1920, 1080)

        atexit.register(self._atexit_cleanup)

    # ------------------------------------------------------------------
    # Config Storage (0o600 atomic)
    # ------------------------------------------------------------------

    def _default_cfg(self) -> dict[str, Any]:
        return {
            "enabled": False,
            "port": DEFAULT_REMOTE_PORT,
            "password_hash": "",
            "screen_control_enabled": False,
            "ntfy_topic": "",
            "devices": {},
        }

    def _load_config(self) -> dict[str, Any]:
        cfg = self._default_cfg()
        if self.config_file.is_file():
            try:
                raw = json.loads(self.config_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cfg["enabled"] = bool(raw.get("enabled", False))
                    try:
                        p = int(raw.get("port", DEFAULT_REMOTE_PORT))
                        cfg["port"] = p if 1024 <= p <= 65535 else DEFAULT_REMOTE_PORT
                    except (TypeError, ValueError):
                        cfg["port"] = DEFAULT_REMOTE_PORT
                    cfg["password_hash"] = str(raw.get("password_hash") or "")
                    cfg["screen_control_enabled"] = bool(raw.get("screen_control_enabled", False))
                    cfg["ntfy_topic"] = str(raw.get("ntfy_topic") or "").strip()[:120]
                    if isinstance(raw.get("devices"), dict):
                        cfg["devices"] = raw["devices"]
            except (OSError, ValueError):
                pass
        return cfg

    def _save_config(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".remote_control.", dir=str(self.config_dir), text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._cfg, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self.config_file)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _notify_status(self) -> None:
        if self._on_status_change is not None:
            try:
                self._on_status_change(self.status())
            except Exception:
                pass

    def _atexit_cleanup(self) -> None:
        self._stop_tunnel_sync()

    # ------------------------------------------------------------------
    # Public Status & Config Mutations
    # ------------------------------------------------------------------

    def should_auto_resume(self) -> bool:
        """Return True when Remote Control was left enabled with a saved password."""
        with self._lock:
            return bool(self._cfg.get("enabled", False)) and bool(self._cfg.get("password_hash"))

    def get_lan_url(self) -> str:
        with self._lock:
            if not self._running or not self._bound_port:
                return ""
            ip = get_lan_ip()
            return f"http://{ip}:{self._bound_port}/remote/app" if ip else f"http://127.0.0.1:{self._bound_port}/remote/app"

    def status(self) -> dict[str, Any]:
        with self._lock:
            pub_base = self._public_url.rstrip("/") if self._public_url else ""
            pub_app = f"{pub_base}/remote/app" if pub_base else ""
            lan_app = self.get_lan_url()
            qr_target = pub_app or lan_app
            devices = [
                {
                    "id": str(k),
                    "label": str(v.get("label") or "Mobile Device"),
                    "ip": str(v.get("ip") or ""),
                    "created_at": float(v.get("created_at") or 0.0),
                    "last_seen": float(v.get("last_seen") or 0.0),
                }
                for k, v in (self._cfg.get("devices") or {}).items()
                if isinstance(v, dict)
            ]
            devices.sort(key=lambda d: d["last_seen"], reverse=True)
            cf_bin = find_cloudflared_bin()
            return {
                "ok": True,
                "enabled": bool(self._cfg.get("enabled", False)),
                "running": bool(self._running),
                "port": int(self._bound_port or self._cfg.get("port", DEFAULT_REMOTE_PORT)),
                "configured_port": int(self._cfg.get("port", DEFAULT_REMOTE_PORT)),
                "public_url": pub_app,
                "public_origin": pub_base,
                "lan_url": lan_app,
                "tunnel_mode": self._tunnel_mode,
                "tunnel_status": self._tunnel_status,
                "has_password": bool(self._cfg.get("password_hash")),
                "screen_control_enabled": bool(self._cfg.get("screen_control_enabled", False)),
                "ntfy_topic": str(self._cfg.get("ntfy_topic") or ""),
                "cloudflared_found": bool(cf_bin),
                "cloudflared_bin": cf_bin,
                "qr_svg": generate_qr_svg(qr_target) if (self._running and qr_target) else "",
                "devices": devices,
                "last_error": redact_secrets(self._last_error),
            }

    def set_password(self, raw_password: str) -> dict[str, Any]:
        pw = str(raw_password or "")
        if len(pw) < 8:
            return {"ok": False, "error": "Remote password must be at least 8 characters."}
        with self._lock:
            self._cfg["password_hash"] = hash_remote_password(pw)
            self._save_config()
        self._notify_status()
        return self.status()

    def update_config(
        self,
        *,
        port: int | None = None,
        screen_control_enabled: bool | None = None,
        ntfy_topic: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if port is not None:
                try:
                    p = int(port)
                    if 1024 <= p <= 65535 or p == 0:
                        self._cfg["port"] = p
                except (TypeError, ValueError):
                    pass
            if screen_control_enabled is not None:
                self._cfg["screen_control_enabled"] = bool(screen_control_enabled)
            if ntfy_topic is not None:
                self._cfg["ntfy_topic"] = str(ntfy_topic).strip()[:120]
            self._save_config()
        self._notify_status()
        return self.status()

    def logout_all_devices(self) -> dict[str, Any]:
        with self._lock:
            self._cfg["devices"] = {}
            self._save_config()
        self._notify_status()
        return self.status()

    def send_ntfy(self, title: str, message: str) -> bool:
        with self._lock:
            topic = str(self._cfg.get("ntfy_topic") or "").strip()
        if not topic:
            return False
        url = topic if topic.startswith(("http://", "https://")) else f"https://ntfy.sh/{topic}"
        req = urllib.request.Request(
            url,
            data=redact_secrets(message).encode("utf-8"),
            method="POST",
            headers={"Title": redact_secrets(title)[:80], "Content-Type": "text/plain; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8.0):
                return True
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Gateway Lifecycle & Cloudflare Tunnel
    # ------------------------------------------------------------------

    async def enable(
        self,
        *,
        password: str = "",
        port: int | None = None,
        start_tunnel: bool = False,
        screen_control_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Enable and start the isolated Remote Mobile Gateway (+ optional Cloudflare tunnel)."""
        if password:
            if len(password) < 8:
                return {"ok": False, "error": "Remote password must be at least 8 characters."}
            with self._lock:
                self._cfg["password_hash"] = hash_remote_password(password)
        with self._lock:
            if port is not None:
                try:
                    p = int(port)
                    if p == 0 or 1024 <= p <= 65535:
                        self._cfg["port"] = p
                except (TypeError, ValueError):
                    pass
            if screen_control_enabled is not None:
                self._cfg["screen_control_enabled"] = bool(screen_control_enabled)
            self._cfg["enabled"] = True
            self._last_error = ""
            self._save_config()
            desired_port = int(self._cfg.get("port", DEFAULT_REMOTE_PORT))

        if not self._running:
            app = self._build_mobile_app()
            self._runner = web.AppRunner(app, access_log=None)
            await self._runner.setup()
            try:
                self._site = web.TCPSite(self._runner, host="0.0.0.0", port=desired_port)
                await self._site.start()
            except OSError:
                # Fallback to ephemeral port if configured port is busy
                self._site = web.TCPSite(self._runner, host="0.0.0.0", port=0)
                await self._site.start()
            sockets = getattr(self._site._server, "sockets", None) or []
            self._bound_port = int(sockets[0].getsockname()[1]) if sockets else desired_port
            self._running = True

        if start_tunnel:
            await asyncio.to_thread(self._start_tunnel_sync)

        st = self.status()
        self._notify_status()
        return st

    async def disable(self) -> dict[str, Any]:
        """Disable and completely shut down the Remote Gateway and tunnel."""
        with self._lock:
            self._cfg["enabled"] = False
            self._save_config()
        await self.shutdown()
        st = self.status()
        self._notify_status()
        return st

    async def rotate_link(self) -> dict[str, Any]:
        """Restart the Cloudflare tunnel to obtain a fresh public URL."""
        if not self._running:
            return await self.enable(start_tunnel=False)
        await asyncio.to_thread(self._stop_tunnel_sync)
        await asyncio.to_thread(self._start_tunnel_sync)
        st = self.status()
        self._notify_status()
        return st

    async def shutdown(self) -> None:
        """Stop Cloudflare tunnel and aiohttp remote server cleanly."""
        await asyncio.to_thread(self._stop_tunnel_sync)
        if self._runner is not None:
            try:
                await self._runner.cleanup()
            except Exception:
                pass
            self._runner = None
            self._site = None
        self._running = False
        self._bound_port = 0

    def _stop_tunnel_sync(self) -> None:
        self._tunnel_stop.set()
        with self._lock:
            proc = self._tunnel_proc
            self._tunnel_proc = None
            self._public_url = ""
            self._tunnel_mode = "none"
            self._tunnel_status = "stopped"
        _kill_proc_group(proc)

    def _start_tunnel_sync(self) -> None:
        self._stop_tunnel_sync()
        cf_bin = find_cloudflared_bin()
        if not cf_bin:
            with self._lock:
                self._tunnel_status = "missing_binary"
                self._last_error = "cloudflared binary not found (LAN URL still works on local Wi-Fi)."
            return
        if not self._running or not self._bound_port:
            return

        fixed = self._get_fixed_tunnel() if self._get_fixed_tunnel is not None else None
        self._tunnel_stop.clear()

        if fixed and fixed.get("host") and fixed.get("token"):
            cmd = [
                cf_bin,
                "tunnel",
                "--no-autoupdate",
                "--protocol",
                "http2",
                "--ha-connections",
                "1",
                "run",
                "--token",
                fixed["token"],
            ]
            mode = "fixed"
            initial_url = f"https://{fixed['host']}"
        else:
            cmd = [
                cf_bin,
                "tunnel",
                "--no-autoupdate",
                "--protocol",
                "http2",
                "--ha-connections",
                "1",
                "--url",
                f"http://127.0.0.1:{self._bound_port}",
            ]
            mode = "quick"
            initial_url = ""

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
        except OSError as exc:
            with self._lock:
                self._tunnel_status = "error"
                self._last_error = redact_secrets(f"Failed to launch cloudflared: {exc}")
            return

        with self._lock:
            self._tunnel_proc = proc
            self._tunnel_mode = mode
            self._tunnel_status = "connected" if initial_url else "starting"
            self._public_url = initial_url

        ready_evt = threading.Event()
        if initial_url:
            ready_evt.set()

        def _reader() -> None:
            assert proc.stdout is not None
            try:
                for raw_line in proc.stdout:
                    if self._tunnel_stop.is_set():
                        break
                    m = _TRYCF_RE.search(raw_line)
                    if m and not self._public_url:
                        url = m.group(0)
                        with self._lock:
                            self._public_url = url
                            self._tunnel_status = "connected"
                            self._last_error = ""
                        ready_evt.set()
                        self._notify_status()
            except Exception:
                pass
            finally:
                if not self._tunnel_stop.is_set():
                    with self._lock:
                        if self._tunnel_proc is proc:
                            self._tunnel_status = "stopped"
                            self._public_url = ""
                    self._notify_status()

        t = threading.Thread(target=_reader, daemon=True)
        self._tunnel_thread = t
        t.start()
        # Wait briefly (up to 6s) so quick-tunnel URL is ready immediately in the HTTP response
        ready_evt.wait(timeout=6.0)

    # ------------------------------------------------------------------
    # Mobile Auth Helpers & Rate Limiter
    # ------------------------------------------------------------------

    def _client_ip(self, request: web.Request) -> str:
        raw_fwd = request.headers.get("CF-Connecting-IP") or request.headers.get("X-Forwarded-For") or ""
        fwd = raw_fwd.split(",")[0].strip()
        return fwd or (request.remote or "unknown")

    def _is_rate_limited(self, ip: str) -> bool:
        now = time.time()
        with self._lock:
            hist = [t for t in self._login_failures.get(ip, []) if now - t < 300.0]
            self._login_failures[ip] = hist
            return len(hist) >= 5

    def _record_login_failure(self, ip: str) -> None:
        now = time.time()
        with self._lock:
            hist = [t for t in self._login_failures.get(ip, []) if now - t < 300.0]
            hist.append(now)
            self._login_failures[ip] = hist

    def _clear_login_failures(self, ip: str) -> None:
        with self._lock:
            self._login_failures.pop(ip, None)

    def _issue_device_token(self, ip: str, label: str, ua: str) -> str:
        raw_tok = secrets.token_urlsafe(32)
        tok_hash = hashlib.sha256(raw_tok.encode("utf-8")).hexdigest()
        dev_id = f"mob_{secrets.token_hex(6)}"
        now = time.time()
        with self._lock:
            devices = self._cfg.setdefault("devices", {})
            devices[dev_id] = {
                "id": dev_id,
                "label": redact_secrets(label.strip())[:60] or "Mobile Browser",
                "ip": ip[:64],
                "ua": redact_secrets(ua)[:120],
                "token_hash": tok_hash,
                "created_at": now,
                "last_seen": now,
            }
            self._save_config()
        self._notify_status()
        return raw_tok

    def _verify_cookie(self, request: web.Request) -> str | None:
        raw_tok = request.cookies.get(REMOTE_COOKIE) or ""
        if not raw_tok:
            return None
        tok_hash = hashlib.sha256(raw_tok.encode("utf-8")).hexdigest()
        with self._lock:
            devices = self._cfg.get("devices") or {}
            for dev_id, info in devices.items():
                if isinstance(info, dict) and hmac.compare_digest(str(info.get("token_hash") or ""), tok_hash):
                    info["last_seen"] = time.time()
                    return str(dev_id)
        return None

    # ------------------------------------------------------------------
    # Mobile PWA Web Application
    # ------------------------------------------------------------------

    def _build_mobile_app(self) -> web.Application:
        app = web.Application(client_max_size=20 * 1024 * 1024)
        app.router.add_get("/", self._mob_root)
        app.router.add_get("/remote/icon.svg", self._mob_icon_svg)
        app.router.add_get("/remote/manifest.json", self._mob_manifest_json)
        app.router.add_get("/remote/login", self._mob_login_page)
        app.router.add_post("/remote/login-form", self._mob_login_form)
        app.router.add_post("/remote/api/login", self._mob_api_login)
        app.router.add_post("/remote/api/logout", self._mob_api_logout)
        app.router.add_post("/remote/api/password", self._mob_api_password)
        app.router.add_get("/remote/app", self._mob_app_page)
        app.router.add_get("/remote/screen", self._mob_screen_redirect)
        app.router.add_get("/remote/api/status", self._mob_api_status)
        app.router.add_get("/remote/api/conversations", self._mob_api_conversations)
        app.router.add_post("/remote/api/conversations", self._mob_api_create_conversation)
        app.router.add_get("/remote/api/conversations/{id}", self._mob_api_get_conversation)
        app.router.add_post("/remote/api/chat", self._mob_api_chat)
        app.router.add_post("/remote/api/chat/stop", self._mob_api_chat_stop)
        app.router.add_post("/remote/api/upload", self._mob_api_upload)
        app.router.add_post("/remote/api/voice", self._mob_api_voice)
        app.router.add_get("/remote/api/screen.jpg", self._mob_api_screen_jpg)
        app.router.add_post("/remote/api/screen/input", self._mob_api_screen_input)
        return app

    async def _mob_icon_svg(self, request: web.Request) -> web.Response:
        return web.Response(text=NENKORE_ICON_SVG, content_type="image/svg+xml")

    async def _mob_manifest_json(self, request: web.Request) -> web.Response:
        return web.Response(text=MOBILE_MANIFEST_JSON, content_type="application/manifest+json")

    async def _mob_root(self, request: web.Request) -> web.StreamResponse:
        if self._verify_cookie(request):
            raise web.HTTPFound("/remote/app")
        raise web.HTTPFound("/remote/login")

    async def _mob_login_page(self, request: web.Request) -> web.Response:
        return web.Response(text=render_mobile_login_html(), content_type="text/html")

    async def _mob_login_form(self, request: web.Request) -> web.StreamResponse:
        ip = self._client_ip(request)
        if self._is_rate_limited(ip):
            return web.Response(
                text=render_mobile_login_html("محاولات كثيرة خاطئة. انتظر 5 دقائق ثم حاول مجددًا."),
                status=429,
                content_type="text/html",
            )
        data = await request.post()
        pw = str(data.get("password") or "")
        label = str(data.get("label") or "")
        pw_hash = str(self._cfg.get("password_hash") or "")
        if not pw_hash:
            return web.Response(
                text=render_mobile_login_html("عيّن كلمة مرور التحكم عن بُعد من الكمبيوتر أولاً."),
                status=403,
                content_type="text/html",
            )
        if not verify_remote_password(pw, pw_hash):
            self._record_login_failure(ip)
            return web.Response(
                text=render_mobile_login_html("كلمة المرور غير صحيحة."),
                status=401,
                content_type="text/html",
            )
        self._clear_login_failures(ip)
        tok = self._issue_device_token(ip, label, request.headers.get("User-Agent", ""))
        resp = web.HTTPFound("/remote/app")
        resp.set_cookie(REMOTE_COOKIE, tok, httponly=True, samesite="Lax", path="/", max_age=30 * 86400)
        raise resp

    async def _mob_api_login(self, request: web.Request) -> web.Response:
        ip = self._client_ip(request)
        if self._is_rate_limited(ip):
            return web.json_response({"ok": False, "error": "Too many failed attempts. Wait 5 minutes."}, status=429)
        try:
            body = await request.json()
        except Exception:
            body = {}
        pw = str((body or {}).get("password") or "")
        label = str((body or {}).get("label") or "")
        pw_hash = str(self._cfg.get("password_hash") or "")
        if not pw_hash:
            return web.json_response(
                {"ok": False, "error": "Remote password is not configured on host PC."},
                status=403,
            )
        if not verify_remote_password(pw, pw_hash):
            self._record_login_failure(ip)
            return web.json_response({"ok": False, "error": "Invalid password."}, status=401)
        self._clear_login_failures(ip)
        tok = self._issue_device_token(ip, label, request.headers.get("User-Agent", ""))
        resp = web.json_response({"ok": True})
        resp.set_cookie(REMOTE_COOKIE, tok, httponly=True, samesite="Lax", path="/", max_age=30 * 86400)
        return resp

    async def _mob_api_logout(self, request: web.Request) -> web.Response:
        dev_id = self._verify_cookie(request)
        if dev_id:
            with self._lock:
                (self._cfg.get("devices") or {}).pop(dev_id, None)
                self._save_config()
            self._notify_status()
        resp = web.json_response({"ok": True})
        resp.del_cookie(REMOTE_COOKIE, path="/")
        return resp

    async def _mob_app_page(self, request: web.Request) -> web.StreamResponse:
        if not self._verify_cookie(request):
            raise web.HTTPFound("/remote/login")
        return web.Response(text=MOBILE_PWA_HTML, content_type="text/html")

    async def _mob_api_password(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        try:
            body = await request.json()
        except Exception:
            body = {}
        old_pw = str((body or {}).get("old_password") or "")
        new_pw = str((body or {}).get("new_password") or "")
        pw_hash = str(self._cfg.get("password_hash") or "")
        if pw_hash and not verify_remote_password(old_pw, pw_hash):
            return web.json_response({"ok": False, "error": "Current password is incorrect."}, status=400)
        res = self.set_password(new_pw)
        if not res.get("ok"):
            return web.json_response(res, status=400)
        return web.json_response({"ok": True})

    async def _mob_screen_redirect(self, request: web.Request) -> web.StreamResponse:
        if not self._verify_cookie(request):
            raise web.HTTPFound("/remote/login")
        raise web.HTTPFound("/remote/app#screen")

    async def _mob_api_status(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        fn = self._chat_bridge.get("get_status")
        payload = await asyncio.to_thread(fn) if fn else {}
        return web.json_response({"ok": True, **payload})

    async def _mob_api_conversations(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        fn = self._chat_bridge.get("list_conversations")
        convs = await asyncio.to_thread(fn) if fn else []
        return web.json_response({"ok": True, "conversations": convs})

    async def _mob_api_create_conversation(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        try:
            body = await request.json()
        except Exception:
            body = {}
        fn = self._chat_bridge.get("create_conversation")
        conv = await asyncio.to_thread(fn, str((body or {}).get("title") or "Mobile Chat")) if fn else None
        return web.json_response({"ok": True, "conversation": conv})

    async def _mob_api_get_conversation(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        conv_id = request.match_info["id"]
        fn = self._chat_bridge.get("get_conversation")
        if not fn:
            return web.json_response({"ok": False, "error": "Chat bridge unavailable"}, status=503)
        conv, msgs = await asyncio.to_thread(fn, conv_id)
        if conv is None:
            return web.json_response({"ok": False, "error": "Conversation not found"}, status=404)
        return web.json_response({"ok": True, "conversation": conv, "messages": msgs})

    async def _mob_api_chat(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        try:
            body = await request.json()
        except Exception:
            body = {}
        content = str((body or {}).get("content") or "").strip()
        conv_id = str((body or {}).get("conversation_id") or "").strip()
        attachments = (body or {}).get("attachments") or []
        if not isinstance(attachments, list):
            attachments = []
        if not content and not attachments:
            return web.json_response({"ok": False, "error": "Message is empty."}, status=400)
        fn = self._chat_bridge.get("send_chat")
        if not fn:
            return web.json_response({"ok": False, "error": "Chat bridge unavailable"}, status=503)
        res = await fn(
            conv_id,
            content,
            model=str((body or {}).get("model") or ""),
            effort=str((body or {}).get("effort") or ""),
            role=str((body or {}).get("role") or "auto"),
            attachments=attachments,
        )
        status = 200 if res.get("ok") else (403 if res.get("error_code") == "policy_violation" else 400)
        return web.json_response(res, status=status)

    async def _mob_api_chat_stop(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        try:
            body = await request.json()
        except Exception:
            body = {}
        conv_id = str((body or {}).get("conversation_id") or "").strip()
        fn = self._chat_bridge.get("stop_chat")
        if not fn or not conv_id:
            return web.json_response({"ok": True, "cancelled": False})
        cancelled = await fn(conv_id)
        return web.json_response({"ok": True, "cancelled": bool(cancelled)})

    async def _mob_api_upload(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        fn = self._chat_bridge.get("upload_file")
        if not fn:
            return web.json_response({"ok": False, "error": "Upload unavailable"}, status=503)
        return await fn(request)

    async def _mob_api_voice(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        fn = self._chat_bridge.get("transcribe_voice")
        if not fn:
            return web.json_response({"ok": False, "error": "Voice STT unavailable"}, status=503)
        return await fn(request)

    async def _mob_api_screen_jpg(self, request: web.Request) -> web.StreamResponse:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        limits = self._get_screen_limits() if self._get_screen_limits is not None else {}
        if limits.get("screen_disabled") or limits.get("screen_enabled") is False:
            return web.json_response({"ok": False, "error": "Live screen is disabled by policy."}, status=403)
        try:
            req_w = int(request.query.get("w", "1280"))
        except ValueError:
            req_w = 1280
        try:
            req_q = int(request.query.get("q", "60"))
        except ValueError:
            req_q = 60
        max_w = min(req_w, int(limits.get("max_width", 1920)))
        max_q = min(req_q, int(limits.get("max_quality", 80)))
        jpeg_bytes, orig_w, orig_h, err = await asyncio.to_thread(capture_screen_jpeg, max_width=max_w, quality=max_q)
        if err or not jpeg_bytes:
            return web.json_response({"ok": False, "error": err or "Screen capture failed"}, status=500)
        self._last_screen_size = (orig_w or 1920, orig_h or 1080)
        return web.Response(
            body=jpeg_bytes,
            content_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    async def _mob_api_screen_input(self, request: web.Request) -> web.Response:
        if not self._verify_cookie(request):
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        if not self._cfg.get("screen_control_enabled", False):
            return web.json_response(
                {"ok": False, "error": "Remote screen touch/keyboard input is disabled on the PC."},
                status=403,
            )
        try:
            body = await request.json()
        except Exception:
            body = {}
        w, h = self._last_screen_size
        ok, err = await asyncio.to_thread(
            send_screen_input,
            action=str((body or {}).get("action") or "click"),
            x_norm=float((body or {}).get("x") or 0.0),
            y_norm=float((body or {}).get("y") or 0.0),
            screen_w=w,
            screen_h=h,
            text=str((body or {}).get("text") or ""),
            key=str((body or {}).get("key") or ""),
        )
        return web.json_response({"ok": ok, "error": err}, status=200 if ok else 400)
