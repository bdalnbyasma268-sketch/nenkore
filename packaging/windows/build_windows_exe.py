"""Build a standalone Windows GUI Setup .exe installer (NSIS Modern UI 2 + Embedded Python 3.12).

Works identically on Windows (GitHub Actions `windows-latest`) AND Linux (with `makensis`),
requiring ZERO Python installation on the end user's Windows PC.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PYEMBED_VERSION = "3.12.8"
PYEMBED_URL = f"https://www.python.org/ftp/python/{PYEMBED_VERSION}/python-{PYEMBED_VERSION}-embed-amd64.zip"
WIN_DEPS = ("aiohttp>=3.9", "websockets>=10", "qrcode>=7.4")


def _find_makensis(explicit: str = "") -> tuple[str, str]:
    """Return (makensis_exe, nsisdir_env)."""
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return str(p), ""
    found = shutil.which("makensis")
    if found:
        return found, ""
    if sys.platform.startswith("win"):
        for cand in (
            Path(r"C:\Program Files (x86)\NSIS\makensis.exe"),
            Path(r"C:\Program Files\NSIS\makensis.exe"),
        ):
            if cand.is_file():
                return str(cand), ""
    return "", ""


def _ensure_pyembed(cache_dir: Path, pyembed_zip: Path | None) -> Path:
    if pyembed_zip and pyembed_zip.is_file():
        return pyembed_zip
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"python-{PYEMBED_VERSION}-embed-amd64.zip"
    if not target.is_file():
        print(f"[win-exe] Downloading Python {PYEMBED_VERSION} embeddable (amd64)...")
        urllib.request.urlretrieve(PYEMBED_URL, target)
    return target


def _download_win_wheels(wheels_dir: Path) -> list[Path]:
    wheels_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "--only-binary=:all:",
        "--platform",
        "win_amd64",
        "--python-version",
        "312",
        "--implementation",
        "cp",
        "-d",
        str(wheels_dir),
        *WIN_DEPS,
    ]
    print("[win-exe] Downloading cp312/abi3 win_amd64 wheels:", " ".join(WIN_DEPS))
    subprocess.run(cmd, check=True)
    return sorted(wheels_dir.glob("*.whl"))


def _unpack_wheels(wheels: list[Path], site_packages: Path) -> None:
    site_packages.mkdir(parents=True, exist_ok=True)
    for whl in wheels:
        with zipfile.ZipFile(whl, "r") as zf:
            for member in zf.namelist():
                if member.endswith("/") or ".data/" in member:
                    continue
                target = site_packages / member
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)


def build_windows_exe(
    *,
    repo_root: Path,
    version: str,
    out_file: Path,
    makensis_bin: str = "",
    nsis_dir: str = "",
    pyembed_zip: Path | None = None,
    cache_dir: Path | None = None,
    extra_app_name: str = "NenKore",
) -> Path:
    exe, auto_nsis_dir = _find_makensis(makensis_bin)
    if not exe:
        raise RuntimeError("makensis not found. Install NSIS (choco install nsis / apt install nsis).")

    cache = cache_dir or (repo_root / ".build_cache" / "win")
    py_zip = _ensure_pyembed(cache, pyembed_zip)
    wheels_dir = cache / "wheels_cp312"
    wheels = sorted(wheels_dir.glob("*.whl"))
    if not any(w.name.startswith("aiohttp") for w in wheels):
        wheels = _download_win_wheels(wheels_dir)

    out_file = out_file.resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="nenkore_win_stage_") as td:
        stage = Path(td) / "stage"
        py_stage = stage / "python"
        app_stage = stage / "app"
        site_dir = py_stage / "Lib" / "site-packages"
        py_stage.mkdir(parents=True)
        app_stage.mkdir(parents=True)

        # 1. Extract embedded Python 3.12
        with zipfile.ZipFile(py_zip, "r") as zf:
            zf.extractall(py_stage)

        # 2. Unpack cp312 win_amd64 wheels into Lib/site-packages
        _unpack_wheels(wheels, site_dir)

        # 3. Copy NenKore source tree (clean, excluding pycache)
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")
        shutil.copytree(repo_root / "src" / "tonytak_cc", app_stage / "src" / "tonytak_cc", ignore=ignore)

        # 4. Copy Windows icon + license
        ico_candidates = [
            repo_root / "docs" / "assets" / "nenkore.ico",
            repo_root / "src" / "tonytak_cc" / "resources" / "nenkore.ico",
        ]
        ico_src = next((p for p in ico_candidates if p.is_file()), None)
        if ico_src is None:
            raise FileNotFoundError("nenkore.ico not found in docs/assets or resources")
        shutil.copy2(ico_src, app_stage / "nenkore.ico")

        lic_src = repo_root / "LICENSE"
        if lic_src.is_file():
            shutil.copy2(lic_src, stage / "LICENSE.txt")
        else:
            (stage / "LICENSE.txt").write_text("NenKore License — Copyright (c) 2026 Yusef Altony\n", encoding="utf-8")

        # 5. Configure python312._pth so python/pythonw immediately find site-packages & app/src
        pth_files = list(py_stage.glob("python*._pth"))
        pth_target = pth_files[0] if pth_files else (py_stage / "python312._pth")
        zip_name = next((p.name for p in py_stage.glob("python*.zip")), "python312.zip")
        pth_target.write_text(
            f"{zip_name}\r\n.\r\nLib\\site-packages\r\n..\\app\\src\r\nimport site\r\n",
            encoding="utf-8",
        )

        # 6. Compile NSIS installer
        nsi_src = repo_root / "packaging" / "windows" / "nenkore.nsi"
        nsi_copy = Path(td) / "nenkore.nsi"
        shutil.copy2(nsi_src, nsi_copy)

        env = os.environ.copy()
        effective_nsis_dir = nsis_dir or auto_nsis_dir
        if effective_nsis_dir:
            env["NSISDIR"] = effective_nsis_dir

        cmd = [
            exe,
            "-V2",
            f"-DAPPNAME={extra_app_name}",
            f"-DAPPVER={version}",
            f"-DOUTFILE={out_file}",
            f"-DSTAGEDIR={stage}",
            f"-DLICENSEFILE={stage / 'LICENSE.txt'}",
            str(nsi_copy),
        ]
        print(f"[win-exe] Compiling {out_file.name} via NSIS...")
        subprocess.run(cmd, env=env, check=True)

    size_mb = out_file.stat().st_size / (1024 * 1024)
    print(f"[win-exe] Built {out_file} ({size_mb:.2f} MiB)")
    return out_file


def main() -> int:
    parser = argparse.ArgumentParser(description="Build NenKore Windows Setup .exe installer")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--version", default="2.7.0")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--makensis", default="")
    parser.add_argument("--nsis-dir", default="")
    parser.add_argument("--pyembed-zip", type=Path, default=None)
    parser.add_argument("--cache-dir", type=Path, default=None)
    args = parser.parse_args()

    build_windows_exe(
        repo_root=args.repo.resolve(),
        version=args.version,
        out_file=args.out,
        makensis_bin=args.makensis,
        nsis_dir=args.nsis_dir,
        pyembed_zip=args.pyembed_zip,
        cache_dir=args.cache_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
