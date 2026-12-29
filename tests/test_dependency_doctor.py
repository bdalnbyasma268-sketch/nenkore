"""Unit and HTTP integration tests for NenKore Smart Dependency Doctor."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aiohttp

from tonytak_cc.core.dependency_doctor import (
    TOOL_BY_ID,
    build_install_command,
    evaluate_tool_result,
    install_dependency,
    parse_version,
    scan_dependencies,
    version_gte,
)
from tonytak_cc.core.interfaces import AppSettings
from tonytak_cc.web.server import SESSION_HEADER, WebServer


class DependencyDoctorUnitTests(unittest.TestCase):
    def test_parse_version_and_comparison(self) -> None:
        self.assertEqual(parse_version("Python 3.12.4"), (3, 12, 4))
        self.assertEqual(parse_version("Google Chrome 131.0.6778.108"), (131, 0, 6778))
        self.assertEqual(parse_version("git version 2.45.2.windows.1"), (2, 45, 2))
        self.assertEqual(parse_version("ffmpeg version 6.1.1-3ubuntu5"), (6, 1, 1))
        self.assertEqual(parse_version("cloudflared version 2025.2.0"), (2025, 2, 0))
        self.assertIsNone(parse_version("no version here"))

        self.assertTrue(version_gte((3, 12, 0), (3, 10, 0)))
        self.assertTrue(version_gte((3, 10, 0), (3, 10, 0)))
        self.assertFalse(version_gte((3, 9, 18), (3, 10, 0)))
        self.assertFalse(version_gte(None, (3, 10, 0)))

    def test_incompatible_version_requires_explicit_bilingual_consent(self) -> None:
        git_spec = TOOL_BY_ID["git"]
        res = evaluate_tool_result(
            git_spec,
            binary_path="/usr/bin/git",
            raw_version_text="git version 2.25.1",
            os_family="windows",
            package_manager="winget",
        )
        self.assertEqual(res.status, "incompatible")
        self.assertTrue(res.installed)
        self.assertTrue(res.requires_consent)
        self.assertEqual(res.action_kind, "upgrade")
        self.assertEqual(res.current_version, "2.25.1")
        self.assertIn("2.25.1", res.consent_message_ar)
        self.assertIn("2.30.0", res.consent_message_ar)
        self.assertIn("هل توافق", res.consent_message_ar)
        self.assertIn("upgrade", res.install_command)
        self.assertIn("Git.Git", res.install_command)

    def test_missing_required_vs_optional_and_bundled_python(self) -> None:
        chrome_res = evaluate_tool_result(
            TOOL_BY_ID["chrome"],
            binary_path="",
            raw_version_text="",
            os_family="windows",
            package_manager="winget",
        )
        self.assertEqual(chrome_res.status, "missing_required")
        self.assertEqual(chrome_res.action_kind, "install")
        self.assertTrue(chrome_res.can_auto_install)
        self.assertIn("Google.Chrome", chrome_res.install_command)

        ffmpeg_res = evaluate_tool_result(
            TOOL_BY_ID["ffmpeg"],
            binary_path="",
            raw_version_text="",
            os_family="macos",
            package_manager="brew",
        )
        self.assertEqual(ffmpeg_res.status, "missing_optional")
        self.assertEqual(ffmpeg_res.action_kind, "install")
        self.assertIn("ffmpeg", ffmpeg_res.install_command)

        py_bundled = evaluate_tool_result(
            TOOL_BY_ID["python"],
            binary_path="C:\\Program Files\\NenKore\\NenKore.exe",
            raw_version_text="Python 3.12.7 (bundled)",
            bundled=True,
            os_family="windows",
            package_manager="winget",
        )
        self.assertEqual(py_bundled.status, "ok")
        self.assertTrue(py_bundled.bundled)
        self.assertFalse(py_bundled.requires_consent)

    def test_cross_platform_install_commands(self) -> None:
        self.assertIn("Google.Chrome", build_install_command("chrome", os_family="windows", package_manager="winget"))
        win_git_up = build_install_command("git", os_family="windows", package_manager="winget", upgrade=True)
        self.assertIn("upgrade", win_git_up)
        self.assertIn("--cask", build_install_command("chrome", os_family="macos", package_manager="brew"))
        self.assertIn("apt-get", build_install_command("ffmpeg", os_family="linux", package_manager="apt-get"))
        self.assertIn("dnf", build_install_command("git", os_family="linux", package_manager="dnf"))
        self.assertIn("pacman", build_install_command("git", os_family="linux", package_manager="pacman"))

    def test_install_dependency_blocks_without_consent(self) -> None:
        with mock.patch(
            "tonytak_cc.core.dependency_doctor._detect_tool_binary_and_version",
            return_value=("/usr/bin/git", "git version 2.20.0", False),
        ), mock.patch("tonytak_cc.core.dependency_doctor.subprocess.run") as run_mock:
            res = install_dependency("git", consent_approved=False)
            self.assertFalse(res["ok"])
            self.assertTrue(res["consent_required"])
            self.assertEqual(res["tool"]["status"], "incompatible")
            run_mock.assert_not_called()

    def test_install_dependency_rejects_unknown_tool(self) -> None:
        res = install_dependency("rm -rf /", consent_approved=True)
        self.assertFalse(res["ok"])
        self.assertIn("Unknown tool_id", res["error"])

    def test_scan_dependencies_returns_structured_report(self) -> None:
        report = scan_dependencies()
        self.assertTrue(report["ok"])
        self.assertIn(report["os_family"], ("linux", "windows", "macos"))
        self.assertEqual(report["summary"]["total"], len(TOOL_BY_ID))
        ids = {t["tool_id"] for t in report["tools"]}
        self.assertEqual(ids, {"python", "chrome", "agy", "git", "ffmpeg", "cloudflared"})


class DependencyDoctorServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self._td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._td.name)
        settings = AppSettings(
            profiles_dir=root / "profiles",
            config_dir=root / "config",
            data_dir=root / "data",
            chrome_config_dir=root / "chrome",
        )
        self.token = "doctor-test-token"
        self.srv = WebServer(
            settings=settings,
            settings_path=root / "config" / "settings.json",
            session_token=self.token,
            enable_background_poll=False,
            enable_warmup=False,
            enable_persistent_sessions=False,
        )
        self.port = await self.srv.start(port=0)

    async def asyncTearDown(self) -> None:
        await self.srv.shutdown()
        self._td.cleanup()

    async def test_doctor_scan_and_consent_enforcement_endpoints(self) -> None:
        base = f"http://127.0.0.1:{self.port}"
        headers = {SESSION_HEADER: self.token}
        async with aiohttp.ClientSession() as sess:
            async with sess.get(f"{base}/api/doctor/scan", headers=headers) as resp:
                self.assertEqual(resp.status, 200)
                data = await resp.json()
                self.assertTrue(data["ok"])
                self.assertEqual(len(data["tools"]), 6)

            with mock.patch(
                "tonytak_cc.core.dependency_doctor._detect_tool_binary_and_version",
                return_value=("/usr/bin/ffmpeg", "ffmpeg version 4.2.1", False),
            ):
                async with sess.post(
                    f"{base}/api/doctor/install",
                    headers=headers,
                    json={"tool_id": "ffmpeg", "consent_approved": False},
                ) as resp:
                    self.assertEqual(resp.status, 400)
                    body = await resp.json()
                    self.assertTrue(body["consent_required"])
                    self.assertEqual(body["tool"]["status"], "incompatible")
                    self.assertEqual(body["tool"]["current_version"], "4.2.1")


if __name__ == "__main__":
    unittest.main()
