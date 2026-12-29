"""Cross-platform Smart Dependency Doctor for NenKore.

Inspects installed host tools across Windows, Linux, and macOS, compares actual
versions against NenKore compatibility requirements, and requires explicit user
consent before installing or upgrading any missing or incompatible tool.

Security invariants:
- NEVER uses shell=True.
- NEVER runs arbitrary user-supplied commands; commands are built strictly from
  the built-in trusted tool catalog and OS package manager.
- NEVER installs or upgrades without explicit `consent_approved=True`.
- Redacts any secret-looking patterns from command output.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tonytak_cc.core.config import detect_agy_bin, detect_chrome_bin
from tonytak_cc.core.interfaces import redact_secrets

_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_OS_FAMILIES = ("windows", "macos", "linux")


def get_os_family(sys_platform: str | None = None) -> str:
    """Normalize sys.platform into 'windows', 'macos', or 'linux'."""
    plat = (sys_platform or sys.platform).lower()
    if plat.startswith("win"):
        return "windows"
    if plat == "darwin" or plat.startswith("mac"):
        return "macos"
    return "linux"


def parse_version(text: str) -> tuple[int, int, int] | None:
    """Extract a comparable (major, minor, patch) tuple from version text."""
    if not text:
        return None
    match = _VERSION_RE.search(str(text))
    if not match:
        return None
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def format_version(ver: tuple[int, int, int] | None) -> str:
    if ver is None:
        return ""
    return f"{ver[0]}.{ver[1]}.{ver[2]}"


def version_gte(current: tuple[int, int, int] | None, minimum: tuple[int, int, int]) -> bool:
    """Return True when current is present and >= minimum."""
    if current is None:
        return False
    return current >= minimum


def detect_package_manager(os_family: str | None = None) -> str:
    """Detect the primary supported system package manager for the current OS."""
    family = os_family or get_os_family()
    if family == "windows":
        for name in ("winget", "choco", "scoop"):
            if shutil.which(name):
                return name
        return "none"
    if family == "macos":
        if shutil.which("brew") or Path("/opt/homebrew/bin/brew").is_file() or Path("/usr/local/bin/brew").is_file():
            return "brew"
        return "none"
    for name in ("apt-get", "dnf", "pacman", "zypper"):
        if shutil.which(name):
            return name
    return "none"


def _run_version_probe(cmd: list[str], timeout: float = 4.0) -> str:
    """Execute a safe read-only version probe and return combined stdout/stderr."""
    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "timeout": timeout,
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(cmd, **kwargs)
        return f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _probe_windows_file_version(binary_path: str) -> str:
    """Read FileVersion of a Windows .exe (needed for GUI binaries like chrome.exe)."""
    if os.name != "nt" or not binary_path:
        return ""
    escaped = binary_path.replace("'", "''")
    ps_script = f"(Get-Item -LiteralPath '{escaped}').VersionInfo.ProductVersion"
    return _run_version_probe(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        timeout=5.0,
    )


@dataclass(frozen=True)
class ToolSpec:
    """Declarative compatibility specification for a host dependency."""

    tool_id: str
    name: str
    name_ar: str
    required: bool
    min_version: tuple[int, int, int]
    recommended_version: str
    purpose_en: str
    purpose_ar: str
    download_url: str
    category: str = "core"


TOOL_CATALOG: tuple[ToolSpec, ...] = (
    ToolSpec(
        tool_id="python",
        name="Python Runtime",
        name_ar="بيئة Python",
        required=True,
        min_version=(3, 10, 0),
        recommended_version="3.12",
        purpose_en="Runs the NenKore local aiohttp/WebSocket engine (bundled automatically in native installers).",
        purpose_ar="تشغيل المحرك الخلفي لـ NenKore (مُدمج تلقائياً في نسخ التثبيت المستقلة).",
        download_url="https://www.python.org/downloads/",
        category="core",
    ),
    ToolSpec(
        tool_id="chrome",
        name="Google Chrome / Chromium",
        name_ar="متصفح Google Chrome",
        required=True,
        min_version=(110, 0, 0),
        recommended_version="Latest Stable (130+)",
        purpose_en="Opens NenKore as a frameless desktop app window and enables Google profile discovery.",
        purpose_ar="فتح NenKore كنافذة سطح مكتب مستقلة واكتشاف حسابات كروم تلقائياً.",
        download_url="https://www.google.com/chrome/",
        category="core",
    ),
    ToolSpec(
        tool_id="agy",
        name="Antigravity CLI (agy)",
        name_ar="أداة Antigravity CLI (agy)",
        required=True,
        min_version=(0, 1, 0),
        recommended_version="Latest",
        purpose_en="Powers local AI sessions, multi-agent workers, and official account quota checks.",
        purpose_ar="تشغيل جلسات الذكاء الاصطناعي والوكلاء وجلب الكوتا الرسمية للحسابات.",
        download_url="https://antigravity.google/",
        category="ai",
    ),
    ToolSpec(
        tool_id="git",
        name="Git",
        name_ar="أداة Git",
        required=False,
        min_version=(2, 30, 0),
        recommended_version="2.45+",
        purpose_en="Enables isolated Git Worktrees and visual Diff review for parallel coding agents.",
        purpose_ar="عزل مهام الوكلاء في Git Worktrees ومراجعة التعديلات (Diff) بأمان.",
        download_url="https://git-scm.com/downloads",
        category="dev",
    ),
    ToolSpec(
        tool_id="ffmpeg",
        name="FFmpeg",
        name_ar="أداة FFmpeg",
        required=False,
        min_version=(5, 0, 0),
        recommended_version="6.1+",
        purpose_en="Converts recorded voice clips for local Arabic/English speech-to-text dictation.",
        purpose_ar="معالجة التسجيلات الصوتية لميزة الإملاء الصوتي باللغتين العربية والإنجليزية.",
        download_url="https://ffmpeg.org/download.html",
        category="media",
    ),
    ToolSpec(
        tool_id="cloudflared",
        name="Cloudflare Tunnel (cloudflared)",
        name_ar="أداة Cloudflare Tunnel",
        required=False,
        min_version=(2024, 1, 0),
        recommended_version="2025+",
        purpose_en="Optional encrypted tunnel for accessing NenKore Remote Control outside your local Wi-Fi.",
        purpose_ar="نفق مشفّر اختياري للتحكم عن بُعد من خارج شبكة الواي فاي المحلية.",
        download_url="https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/",
        category="remote",
    ),
)

TOOL_BY_ID: dict[str, ToolSpec] = {spec.tool_id: spec for spec in TOOL_CATALOG}


@dataclass
class ToolCheckResult:
    """Inspection result for one dependency including exact consent payload."""

    tool_id: str
    name: str
    name_ar: str
    category: str
    required: bool
    status: str  # ok | incompatible | missing_required | missing_optional
    installed: bool
    bundled: bool
    binary_path: str
    current_version: str
    min_version: str
    recommended_version: str
    purpose_en: str
    purpose_ar: str
    download_url: str
    package_manager: str
    can_auto_install: bool
    action_kind: str  # none | install | upgrade | manual
    install_command: list[str] = field(default_factory=list)
    command_preview: str = ""
    requires_consent: bool = False
    consent_title_ar: str = ""
    consent_message_ar: str = ""
    consent_title_en: str = ""
    consent_message_en: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_id": self.tool_id,
            "name": self.name,
            "name_ar": self.name_ar,
            "category": self.category,
            "required": self.required,
            "status": self.status,
            "installed": self.installed,
            "bundled": self.bundled,
            "binary_path": self.binary_path,
            "current_version": self.current_version,
            "min_version": self.min_version,
            "recommended_version": self.recommended_version,
            "purpose_en": self.purpose_en,
            "purpose_ar": self.purpose_ar,
            "download_url": self.download_url,
            "package_manager": self.package_manager,
            "can_auto_install": self.can_auto_install,
            "action_kind": self.action_kind,
            "install_command": list(self.install_command),
            "command_preview": self.command_preview,
            "requires_consent": self.requires_consent,
            "consent_title_ar": self.consent_title_ar,
            "consent_message_ar": self.consent_message_ar,
            "consent_title_en": self.consent_title_en,
            "consent_message_en": self.consent_message_en,
        }


def build_install_command(
    tool_id: str,
    *,
    os_family: str | None = None,
    package_manager: str | None = None,
    upgrade: bool = False,
) -> list[str]:
    """Return a safe argv list to install or upgrade a known tool, or [] if manual."""
    family = os_family or get_os_family()
    pm = package_manager or detect_package_manager(family)

    if family == "windows":
        if pm == "winget":
            winget_ids = {
                "python": "Python.Python.3.12",
                "chrome": "Google.Chrome",
                "git": "Git.Git",
                "ffmpeg": "Gyan.FFmpeg",
                "cloudflared": "Cloudflare.cloudflared",
            }
            pkg_id = winget_ids.get(tool_id)
            if not pkg_id:
                return []
            verb = "upgrade" if upgrade else "install"
            return [
                "winget",
                verb,
                "-e",
                "--id",
                pkg_id,
                "--accept-package-agreements",
                "--accept-source-agreements",
            ]
        if pm == "choco":
            choco_ids = {
                "python": "python312",
                "chrome": "googlechrome",
                "git": "git",
                "ffmpeg": "ffmpeg",
                "cloudflared": "cloudflared",
            }
            pkg = choco_ids.get(tool_id)
            if not pkg:
                return []
            verb = "upgrade" if upgrade else "install"
            return ["choco", verb, "-y", pkg]
        if pm == "scoop":
            scoop_ids = {
                "python": "python",
                "git": "git",
                "ffmpeg": "ffmpeg",
                "cloudflared": "cloudflared",
            }
            pkg = scoop_ids.get(tool_id)
            if not pkg:
                return []
            verb = "update" if upgrade else "install"
            return ["scoop", verb, pkg]
        return []

    if family == "macos":
        if pm == "brew":
            brew_bin = shutil.which("brew") or (
                "/opt/homebrew/bin/brew" if Path("/opt/homebrew/bin/brew").is_file() else "/usr/local/bin/brew"
            )
            verb = "upgrade" if upgrade else "install"
            if tool_id == "chrome":
                return [brew_bin, verb, "--cask", "google-chrome"]
            brew_pkgs = {
                "python": "python@3.12",
                "git": "git",
                "ffmpeg": "ffmpeg",
                "cloudflared": "cloudflared",
            }
            pkg = brew_pkgs.get(tool_id)
            return [brew_bin, verb, pkg] if pkg else []
        return []

    # Linux
    prefix: list[str] = []
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    if not is_root:
        if shutil.which("pkexec"):
            prefix = ["pkexec"]
        elif shutil.which("sudo"):
            prefix = ["sudo", "-n"]

    if pm == "apt-get":
        apt_pkgs = {
            "python": ["python3", "python3-venv"],
            "chrome": ["chromium-browser"],
            "git": ["git"],
            "ffmpeg": ["ffmpeg"],
        }
        pkgs = apt_pkgs.get(tool_id)
        if not pkgs:
            return []
        flags = ["install", "-y", "--only-upgrade"] if upgrade else ["install", "-y"]
        return [*prefix, "apt-get", *flags, *pkgs]

    if pm == "dnf":
        dnf_pkgs = {
            "python": ["python3"],
            "chrome": ["chromium"],
            "git": ["git"],
            "ffmpeg": ["ffmpeg"],
        }
        pkgs = dnf_pkgs.get(tool_id)
        if not pkgs:
            return []
        verb = "upgrade" if upgrade else "install"
        return [*prefix, "dnf", verb, "-y", *pkgs]

    if pm == "pacman":
        pac_pkgs = {
            "python": ["python"],
            "chrome": ["chromium"],
            "git": ["git"],
            "ffmpeg": ["ffmpeg"],
            "cloudflared": ["cloudflared"],
        }
        pkgs = pac_pkgs.get(tool_id)
        if not pkgs:
            return []
        return [*prefix, "pacman", "-S", "--noconfirm", "--needed", *pkgs]

    if pm == "zypper":
        zyp_pkgs = {
            "python": ["python312"],
            "chrome": ["chromium"],
            "git": ["git"],
            "ffmpeg": ["ffmpeg"],
        }
        pkgs = zyp_pkgs.get(tool_id)
        if not pkgs:
            return []
        verb = "update" if upgrade else "install"
        return [*prefix, "zypper", "--non-interactive", verb, *pkgs]

    return []


def _detect_tool_binary_and_version(
    tool_id: str,
    *,
    preferred_chrome: str = "",
    preferred_agy: str = "",
) -> tuple[str, str, bool]:
    """Return (binary_path, raw_version_text, is_bundled) for tool_id."""
    if tool_id == "python":
        frozen = bool(getattr(sys, "frozen", False))
        if frozen:
            return (sys.executable, f"Python {platform.python_version()} (bundled)", True)
        py_bin = sys.executable or shutil.which("python3") or shutil.which("python") or ""
        return (py_bin, f"Python {platform.python_version()}", False)

    if tool_id == "chrome":
        bin_path = detect_chrome_bin(preferred_chrome)
        if not bin_path:
            return ("", "", False)
        if get_os_family() == "windows":
            ver_out = _probe_windows_file_version(bin_path)
            if not parse_version(ver_out):
                ver_out = _run_version_probe([bin_path, "--version"])
            return (bin_path, ver_out, False)
        return (bin_path, _run_version_probe([bin_path, "--version"]), False)

    if tool_id == "agy":
        bin_path = detect_agy_bin(preferred_agy)
        if not bin_path:
            return ("", "", False)
        out = _run_version_probe([bin_path, "--version"])
        return (bin_path, out or "0.1.0", False)

    if tool_id == "git":
        bin_path = shutil.which("git") or ""
        return (bin_path, _run_version_probe([bin_path, "--version"]) if bin_path else "", False)

    if tool_id == "ffmpeg":
        bin_path = shutil.which("ffmpeg") or ""
        return (bin_path, _run_version_probe([bin_path, "-version"]) if bin_path else "", False)

    if tool_id == "cloudflared":
        bin_path = shutil.which("cloudflared") or ""
        return (bin_path, _run_version_probe([bin_path, "--version"]) if bin_path else "", False)

    return ("", "", False)


def evaluate_tool_result(
    spec: ToolSpec,
    *,
    binary_path: str,
    raw_version_text: str,
    bundled: bool = False,
    os_family: str | None = None,
    package_manager: str | None = None,
) -> ToolCheckResult:
    """Pure classification logic for a single tool (easy to unit-test deterministically)."""
    family = os_family or get_os_family()
    pm = package_manager if package_manager is not None else detect_package_manager(family)
    min_str = format_version(spec.min_version)
    installed = bool(binary_path)
    parsed = parse_version(raw_version_text) if installed else None
    cur_str = format_version(parsed) if parsed else ("installed" if installed else "")

    if bundled:
        status = "ok"
    elif not installed:
        status = "missing_required" if spec.required else "missing_optional"
    elif parsed is not None and not version_gte(parsed, spec.min_version):
        status = "incompatible"
    else:
        status = "ok"

    is_upgrade = status == "incompatible"
    install_cmd = (
        []
        if status == "ok"
        else build_install_command(spec.tool_id, os_family=family, package_manager=pm, upgrade=is_upgrade)
    )
    can_auto = bool(install_cmd)
    cmd_preview = " ".join(install_cmd)

    if status == "ok":
        action_kind = "none"
    elif can_auto:
        action_kind = "upgrade" if is_upgrade else "install"
    else:
        action_kind = "manual"

    requires_consent = status != "ok"
    consent_title_ar = ""
    consent_message_ar = ""
    consent_title_en = ""
    consent_message_en = ""

    if status == "incompatible":
        consent_title_ar = f"موافقة على ترقية {spec.name_ar} لإصدار متوافق"
        consent_message_ar = (
            f"الأداة «{spec.name_ar}» مثبّتة حالياً بالإصدار {cur_str}، وهو غير متوافق مع NenKore "
            f"(الحد الأدنى المطلوب: {min_str}+، والأفضل: {spec.recommended_version}). "
            f"هل توافق على تثبيت الإصدار المتوافق ({spec.recommended_version}) على جهازك الآن؟"
        )
        consent_title_en = f"Approve compatible {spec.name} upgrade"
        consent_message_en = (
            f"{spec.name} {cur_str} is installed, which is incompatible with NenKore "
            f"(requires {min_str}+, recommended {spec.recommended_version}). "
            f"Do you approve installing the compatible version ({spec.recommended_version}) on this device?"
        )
    elif status in ("missing_required", "missing_optional"):
        req_ar = "أساسية" if spec.required else "اختيارية"
        req_en = "required" if spec.required else "optional"
        consent_title_ar = f"موافقة على تثبيت {spec.name_ar} ({spec.recommended_version})"
        consent_message_ar = (
            f"الأداة «{spec.name_ar}» ({req_ar}) غير مثبّتة على جهازك حالياً. "
            f"هل توافق على تثبيت أفضل إصدار متوافق ({spec.recommended_version}) الآن؟"
        )
        consent_title_en = f"Approve installing {spec.name} ({spec.recommended_version})"
        consent_message_en = (
            f"{spec.name} ({req_en}) is not currently installed on this device. "
            f"Do you approve installing the best compatible version ({spec.recommended_version}) now?"
        )

    return ToolCheckResult(
        tool_id=spec.tool_id,
        name=spec.name,
        name_ar=spec.name_ar,
        category=spec.category,
        required=spec.required,
        status=status,
        installed=installed,
        bundled=bundled,
        binary_path=binary_path,
        current_version=cur_str,
        min_version=min_str,
        recommended_version=spec.recommended_version,
        purpose_en=spec.purpose_en,
        purpose_ar=spec.purpose_ar,
        download_url=spec.download_url,
        package_manager=pm,
        can_auto_install=can_auto,
        action_kind=action_kind,
        install_command=install_cmd,
        command_preview=cmd_preview,
        requires_consent=requires_consent,
        consent_title_ar=consent_title_ar,
        consent_message_ar=consent_message_ar,
        consent_title_en=consent_title_en,
        consent_message_en=consent_message_en,
    )


def scan_dependencies(
    *,
    preferred_chrome: str = "",
    preferred_agy: str = "",
) -> dict[str, Any]:
    """Scan all host dependencies and return a structured bilingual readiness report."""
    os_family = get_os_family()
    pm = detect_package_manager(os_family)
    results: list[ToolCheckResult] = []
    for spec in TOOL_CATALOG:
        bin_path, raw_ver, is_bundled = _detect_tool_binary_and_version(
            spec.tool_id,
            preferred_chrome=preferred_chrome,
            preferred_agy=preferred_agy,
        )
        results.append(
            evaluate_tool_result(
                spec,
                binary_path=bin_path,
                raw_version_text=raw_ver,
                bundled=is_bundled,
                os_family=os_family,
                package_manager=pm,
            )
        )

    missing_required = [r for r in results if r.status == "missing_required"]
    incompatible = [r for r in results if r.status == "incompatible"]
    missing_optional = [r for r in results if r.status == "missing_optional"]
    ok_tools = [r for r in results if r.status == "ok"]

    needs_attention = bool(missing_required or incompatible)
    overall = "ready" if not needs_attention else ("action_required" if missing_required else "upgrade_recommended")

    return {
        "ok": True,
        "os_family": os_family,
        "platform": platform.platform(),
        "arch": platform.machine(),
        "package_manager": pm,
        "bundled_runtime": bool(getattr(sys, "frozen", False)),
        "overall_status": overall,
        "needs_attention": needs_attention,
        "summary": {
            "total": len(results),
            "ok": len(ok_tools),
            "incompatible": len(incompatible),
            "missing_required": len(missing_required),
            "missing_optional": len(missing_optional),
        },
        "tools": [r.to_dict() for r in results],
    }


def install_dependency(
    tool_id: str,
    *,
    consent_approved: bool = False,
    preferred_chrome: str = "",
    preferred_agy: str = "",
    timeout: float = 300.0,
) -> dict[str, Any]:
    """Install or upgrade one allowlisted tool strictly after explicit user consent."""
    clean_id = (tool_id or "").strip().lower()
    spec = TOOL_BY_ID.get(clean_id)
    if spec is None:
        return {"ok": False, "error": f"Unknown tool_id: {clean_id!r}"}

    os_family = get_os_family()
    pm = detect_package_manager(os_family)
    bin_path, raw_ver, is_bundled = _detect_tool_binary_and_version(
        spec.tool_id,
        preferred_chrome=preferred_chrome,
        preferred_agy=preferred_agy,
    )
    check = evaluate_tool_result(
        spec,
        binary_path=bin_path,
        raw_version_text=raw_ver,
        bundled=is_bundled,
        os_family=os_family,
        package_manager=pm,
    )

    if check.status == "ok":
        return {
            "ok": True,
            "already_compatible": True,
            "tool": check.to_dict(),
            "message": f"{spec.name} ({check.current_version}) is already installed and compatible.",
        }

    if not consent_approved:
        return {
            "ok": False,
            "consent_required": True,
            "error": "Explicit user consent is required before installing or upgrading host tools.",
            "tool": check.to_dict(),
        }

    if not check.can_auto_install or not check.install_command:
        return {
            "ok": False,
            "manual_required": True,
            "error": (
                f"Automatic installation for {spec.name} is unavailable on {os_family} "
                f"(package manager: {pm}). Please install from {spec.download_url}"
            ),
            "download_url": spec.download_url,
            "tool": check.to_dict(),
        }

    try:
        kwargs: dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "timeout": timeout,
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(check.install_command, **kwargs)
        combined = redact_secrets(f"{proc.stdout or ''}\n{proc.stderr or ''}".strip())
        # Re-scan to verify post-install version
        after_bin, after_ver, after_bundled = _detect_tool_binary_and_version(
            spec.tool_id,
            preferred_chrome=preferred_chrome,
            preferred_agy=preferred_agy,
        )
        after = evaluate_tool_result(
            spec,
            binary_path=after_bin,
            raw_version_text=after_ver,
            bundled=after_bundled,
            os_family=os_family,
            package_manager=pm,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "command_preview": check.command_preview,
            "output": combined[-4000:],
            "tool": after.to_dict(),
            "error": "" if proc.returncode == 0 else f"Installer exited with code {proc.returncode}.",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": f"Installation timed out after {int(timeout)}s.",
            "tool": check.to_dict(),
        }
    except OSError as exc:
        return {
            "ok": False,
            "error": redact_secrets(str(exc)),
            "tool": check.to_dict(),
        }


def run_cli_doctor(*, as_json: bool = False, interactive: bool = False) -> int:
    """CLI entrypoint for `nenkore --doctor`."""
    import json

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    report = scan_dependencies()
    if as_json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if not report["needs_attention"] else 2

    print(f"=== NenKore Smart Dependency Doctor ({report['os_family']} · {report['arch']}) ===")
    print(f"Package Manager: {report['package_manager']} | Bundled Runtime: {report['bundled_runtime']}")
    print("")
    icons = {
        "ok": "[OK]",
        "incompatible": "[INCOMPATIBLE]",
        "missing_required": "[MISSING-REQUIRED]",
        "missing_optional": "[OPTIONAL]",
    }
    for t in report["tools"]:
        ver_str = t["current_version"] or "not installed"
        print(
            f"  {icons.get(t['status'], '[?]'):18s} {t['name']} "
            f"(current: {ver_str}, required: {t['min_version']}+, best: {t['recommended_version']})"
        )
        if t["status"] != "ok":
            print(f"      -> {t['consent_message_en']}")
            if t["command_preview"]:
                print(f"      -> Command: {t['command_preview']}")
            else:
                print(f"      -> Download: {t['download_url']}")

    if interactive:
        for t in report["tools"]:
            if t["status"] in ("missing_required", "incompatible") and t["can_auto_install"]:
                print("")
                print(t["consent_message_ar"])
                print(t["consent_message_en"])
                ans = input(f"Approve running `{t['command_preview']}`? [y/N]: ").strip().lower()
                if ans in ("y", "yes", "نعم"):
                    res = install_dependency(t["tool_id"], consent_approved=True)
                    print("  Result:", "SUCCESS" if res.get("ok") else res.get("error"))

    return 0 if not report["needs_attention"] else 2
