"""Loader for the upgraded AgRemote-inspired NenKore Mobile Remote PWA static templates."""

from __future__ import annotations

import html
from pathlib import Path

_REMOTE_STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "static" / "remote"


def _read_asset(name: str) -> str:
    return (_REMOTE_STATIC_DIR / name).read_text(encoding="utf-8")


NENKORE_ICON_SVG: str = _read_asset("icon.svg")
MOBILE_MANIFEST_JSON: str = _read_asset("manifest.json")
MOBILE_PWA_HTML: str = _read_asset("mobile_app.html")


def render_mobile_login_html(error_msg: str = "") -> str:
    """Render the upgraded AgRemote-inspired NenKore Mobile Remote login page."""
    template = _read_asset("mobile_login.html")
    err_block = f'<div class="err">{html.escape(error_msg)}</div>' if error_msg else ""
    return template.replace("{{ERROR_BLOCK}}", err_block)
