"""Build a native double-clickable macOS NenKore.app bundle packaged as .app.zip.

Unzips cleanly in macOS Finder directly into `NenKore.app` with a valid Apple `.icns` icon.
Double-clicking `NenKore.app` auto-bootstraps its isolated venv on first launch and opens
NenKore + Smart Dependency Doctor with zero Terminal commands required.
"""

from __future__ import annotations

import argparse
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from make_icns import build_icns  # noqa: E402


def build_macos_app_zip(repo_root: Path, version: str, out_zip: Path) -> Path:
    out_zip = out_zip.resolve()
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="nenkore_mac_app_") as td:
        app_root = Path(td) / "NenKore.app"
        contents = app_root / "Contents"
        macos_dir = contents / "MacOS"
        res_dir = contents / "Resources"
        src_dest = res_dir / "app" / "src" / "tonytak_cc"
        macos_dir.mkdir(parents=True)
        res_dir.mkdir(parents=True)

        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")
        shutil.copytree(repo_root / "src" / "tonytak_cc", src_dest, ignore=ignore)

        png_src = repo_root / "docs" / "assets" / "nenkore-icon.png"
        if png_src.is_file():
            build_icns(png_src, res_dir / "NenKore.icns")

        info_plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>NenKore</string>
  <key>CFBundleDisplayName</key><string>NenKore</string>
  <key>CFBundleIdentifier</key><string>dev.nenkore.studio</string>
  <key>CFBundleVersion</key><string>{version}</string>
  <key>CFBundleShortVersionString</key><string>{version}</string>
  <key>CFBundleExecutable</key><string>NenKore</string>
  <key>CFBundleIconFile</key><string>NenKore</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
"""
        (contents / "Info.plist").write_text(info_plist, encoding="utf-8")

        launcher = """#!/usr/bin/env bash
set -euo pipefail
CONTENTS_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_SRC="${CONTENTS_DIR}/Resources/app/src"
DATA_DIR="$HOME/Library/Application Support/NenKore"
VENV_DIR="${DATA_DIR}/venv"

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

PY_BIN=""
for cand in python3.12 python3.11 python3.10 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
      PY_BIN="$(command -v "$cand")"
      break
    fi
  fi
done

if [ -z "$PY_BIN" ]; then
  MSG="NenKore requires Python 3.10+ on macOS."
  MSG="${MSG} Install via Homebrew (brew install python@3.12) or python.org/downloads."
  osascript -e "display dialog \"${MSG}\" with title \"NenKore — Python Required\"" \
    && open "https://www.python.org/downloads/macos/" || true
  exit 1
fi

mkdir -p "${DATA_DIR}"
if [ ! -x "${VENV_DIR}/bin/python" ]; then
  "$PY_BIN" -m venv "${VENV_DIR}"
  "${VENV_DIR}/bin/pip" install --quiet --disable-pip-version-check "aiohttp>=3.9" "websockets>=10" "qrcode>=7.4"
fi

export PYTHONPATH="${APP_SRC}${PYTHONPATH:+:${PYTHONPATH}}"
exec "${VENV_DIR}/bin/python" -m tonytak_cc "$@"
"""
        launcher_path = macos_dir / "NenKore"
        launcher_path.write_text(launcher, encoding="utf-8")
        launcher_path.chmod(0o755)

        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for item in sorted(app_root.rglob("*")):
                if item.is_dir():
                    continue
                rel = item.relative_to(td).as_posix()
                zinfo = zipfile.ZipInfo(rel)
                mode = item.stat().st_mode
                if item == launcher_path:
                    mode = stat.S_IFREG | 0o755
                zinfo.external_attr = (mode & 0xFFFF) << 16
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zinfo, item.read_bytes())

    size_kb = out_zip.stat().st_size / 1024
    print(f"[macos-app-zip] Built {out_zip} ({size_kb:.1f} KiB)")
    return out_zip


def main() -> int:
    parser = argparse.ArgumentParser(description="Build double-clickable macOS NenKore.app.zip")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--version", default="2.7.0")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build_macos_app_zip(args.repo.resolve(), args.version, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
