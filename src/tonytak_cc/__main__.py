"""Module entry point launching the Antigravity-style web desktop UI by default.

Supports `--legacy-qt` to open the optional PyQt5 desktop UI.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tonytak_cc import __app_name__, __version__


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and launch tonytak Control Center."""
    parser = argparse.ArgumentParser(description=f"{__app_name__} v{__version__}")
    parser.add_argument("--settings", type=Path, default=None, help="Path to custom settings.json")
    parser.add_argument("--port", type=int, default=0, help="Localhost port (default: ephemeral)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Run the local 127.0.0.1 server without opening a browser window",
    )
    parser.add_argument("--browser", default="", help="Path or binary name for Chrome/Chromium")
    parser.add_argument(
        "--tray",
        action="store_true",
        help="Keep the local server running in a desktop system tray icon",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run the Smart Dependency Doctor to inspect installed/missing/incompatible tools",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON when combined with --doctor",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Prompt for explicit approval to install or upgrade missing/incompatible tools (--doctor)",
    )
    parser.add_argument(
        "--legacy-qt",
        action="store_true",
        help="Launch the legacy PyQt5 desktop UI instead of the web desktop app",
    )
    args = parser.parse_args(argv)

    if args.doctor:
        from tonytak_cc.core.dependency_doctor import run_cli_doctor

        return run_cli_doctor(as_json=args.json, interactive=args.interactive)

    if args.legacy_qt:
        from tonytak_cc.app import main as qt_main

        qt_args: list[str] = []
        if args.settings is not None:
            qt_args.extend(["--settings", str(args.settings)])
        return qt_main(qt_args)

    from tonytak_cc.web.launcher import launch_desktop_app

    return launch_desktop_app(
        settings_path=args.settings,
        port=args.port,
        no_browser=args.no_browser,
        browser_bin=args.browser,
        tray=args.tray,
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
