"""Frameless isolated Chrome/Chromium --app desktop launcher for tonytak Control Center."""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import subprocess
import threading
import webbrowser
from pathlib import Path

from tonytak_cc.web.server import WebServer

_BROWSER_NAMES = (
    "google-chrome-stable",
    "google-chrome",
    "chromium",
    "chromium-browser",
)
_EXTRA_BROWSER_PATHS = (
    Path("/usr/bin/google-chrome-stable"),
    Path("/usr/bin/google-chrome"),
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
    Path("/snap/bin/chromium"),
)


def find_app_browser(preferred: str = "") -> str:
    """Locate an executable Chrome/Chromium binary for isolated --app mode."""
    clean = (preferred or "").strip()
    if clean:
        pref_path = Path(clean).expanduser()
        if pref_path.is_file() and os.access(pref_path, os.X_OK):
            return str(pref_path)
        found = shutil.which(clean)
        if found:
            return found

    for name in _BROWSER_NAMES:
        found = shutil.which(name)
        if found:
            return found

    for candidate in _EXTRA_BROWSER_PATHS:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return ""


def ensure_isolated_browser_profile(data_dir: Path) -> Path:
    """Create and chmod 0o700 an isolated browser profile directory inside data_dir."""
    profile_dir = Path(data_dir).expanduser() / "app-browser-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(profile_dir, 0o700)
    except OSError:
        pass
    return profile_dir


def build_app_browser_command(browser_bin: str, url: str, profile_dir: Path) -> list[str]:
    """Build the argument list for launching a frameless isolated --app desktop window."""
    return [
        str(browser_bin),
        f"--app={url}",
        f"--user-data-dir={profile_dir}",
        "--class=tonytak-control-center",
        "--no-first-run",
        "--no-default-browser-check",
    ]


async def _run_launcher(
    settings_path: Path | None = None,
    port: int = 0,
    no_browser: bool = False,
    browser_bin: str = "",
) -> int:
    server = WebServer(
        settings_path=settings_path,
        enable_background_poll=True,
        enable_warmup=True,
    )
    await server.start(port=port)
    url = server.launch_url
    proc: subprocess.Popen[bytes] | None = None

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, server.shutdown_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        if no_browser:
            print(f"tonytak Control Center running at: {url}", flush=True)
            await server.shutdown_event.wait()
        else:
            resolved_browser = find_app_browser(browser_bin or server.settings.chrome_bin)
            if resolved_browser:
                isolated_dir = ensure_isolated_browser_profile(server.settings.data_dir)
                cmd = build_app_browser_command(resolved_browser, url, isolated_dir)
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                while not server.shutdown_event.is_set():
                    if proc.poll() is not None:
                        break
                    await asyncio.sleep(0.25)
            else:
                print(f"Chrome/Chromium not found. Open this URL in your browser:\n{url}", flush=True)
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
                await server.shutdown_event.wait()
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                proc.wait(timeout=3)
            except (ProcessLookupError, OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    pass
        await server.shutdown()
    return 0


def _launch_with_system_tray(
    settings_path: Path | None,
    port: int,
    browser_bin: str,
) -> int | None:
    """Keep the local WebServer alive in a PyQt5 system tray icon; return None if Qt tray unavailable."""
    try:
        from PyQt5.QtGui import QIcon
        from PyQt5.QtWidgets import QAction, QApplication, QMenu, QSystemTrayIcon
    except Exception:
        return None

    app = QApplication.instance() or QApplication([])
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None

    ready = threading.Event()
    holder: dict[str, object] = {}

    def _server_thread() -> None:
        async def _serve() -> None:
            srv = WebServer(settings_path=settings_path, enable_background_poll=True, enable_warmup=True)
            await srv.start(port=port)
            holder["server"] = srv
            holder["loop"] = asyncio.get_running_loop()
            holder["url"] = srv.launch_url
            ready.set()
            await srv.shutdown_event.wait()
            await srv.shutdown()

        asyncio.run(_serve())

    t = threading.Thread(target=_server_thread, name="tcc-tray-server", daemon=True)
    t.start()
    if not ready.wait(timeout=10.0) or "url" not in holder:
        return None

    url = str(holder["url"])
    srv = holder["server"]
    assert isinstance(srv, WebServer)
    resolved_browser = find_app_browser(browser_bin or srv.settings.chrome_bin)
    isolated_dir = ensure_isolated_browser_profile(srv.settings.data_dir)

    def _open_window() -> None:
        if resolved_browser:
            cmd = build_app_browser_command(resolved_browser, url, isolated_dir)
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        else:
            webbrowser.open(url)

    icon_path = Path(__file__).resolve().parents[1] / "resources" / "icon.svg"
    tray = QSystemTrayIcon(QIcon(str(icon_path)) if icon_path.is_file() else QIcon(), app)
    tray.setToolTip("tonytak Control Center")
    menu = QMenu()
    act_open = QAction("Open Control Center", menu)
    act_open.triggered.connect(_open_window)
    menu.addAction(act_open)
    menu.addSeparator()
    act_quit = QAction("Quit Control Center", menu)

    def _quit_all() -> None:
        loop = holder.get("loop")
        if loop is not None and isinstance(loop, asyncio.AbstractEventLoop):
            loop.call_soon_threadsafe(srv.shutdown_event.set)
        tray.hide()
        app.quit()

    act_quit.triggered.connect(_quit_all)
    menu.addAction(act_quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: _open_window() if reason == QSystemTrayIcon.Trigger else None)
    tray.show()
    _open_window()
    rc = int(app.exec_())
    t.join(timeout=4.0)
    return rc


def launch_desktop_app(
    settings_path: Path | None = None,
    port: int = 0,
    no_browser: bool = False,
    browser_bin: str = "",
    tray: bool = False,
) -> int:
    """Start the local desktop backend and open an isolated frameless Chrome/Chromium window."""
    resolved_settings = Path(settings_path).expanduser() if settings_path is not None else None
    if tray and not no_browser:
        tray_rc = _launch_with_system_tray(resolved_settings, port, browser_bin)
        if tray_rc is not None:
            return tray_rc
    try:
        return asyncio.run(
            _run_launcher(
                settings_path=resolved_settings,
                port=port,
                no_browser=no_browser,
                browser_bin=browser_bin,
            )
        )
    except KeyboardInterrupt:
        return 0
