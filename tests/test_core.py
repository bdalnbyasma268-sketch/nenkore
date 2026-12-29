"""Unit tests for tonytak_cc core modules (config, chrome_discovery, accounts).

All filesystem and subprocess tests run strictly inside temporary directories and
never read or modify live user profiles or Chrome configuration.
"""

from __future__ import annotations

import base64
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tonytak_cc.core.accounts import (
    classify_account_state,
    compute_kpis,
    extract_profile_email,
    load_accounts_report,
    merge_single_account,
    parse_models_output,
    parse_usage_output,
    run_check_accounts,
)
from tonytak_cc.core.chrome_discovery import (
    build_chrome_xdg_wrapper,
    chrome_wrapper_env,
    discover_chrome_profiles,
    link_role_profile,
    open_url_in_chrome,
    unlink_role_profile,
)
from tonytak_cc.core.config import (
    detect_agy_bin,
    detect_chrome_bin,
    detect_group_bin,
    get_xdg_config_dir,
    get_xdg_data_dir,
    load_settings,
    save_settings,
    settings_from_dict,
    settings_to_dict,
)
from tonytak_cc.core.interfaces import (
    AccountRecord,
    AppSettings,
    ChromeProfile,
    QuotaSlot,
    redact_secrets,
)


def _make_fake_jwt(claims: dict[str, str]) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"RS256","typ":"JWT"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(b"fake-signature").decode().rstrip("=")
    return f"{header}.{payload}.{sig}"


def _make_executable(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


class TestConfig(unittest.TestCase):
    def test_xdg_dirs_respect_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            data = Path(tmp) / "data"
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(cfg), "XDG_DATA_HOME": str(data)}):
                self.assertEqual(get_xdg_config_dir(), cfg / "tonytak-control-center")
                self.assertEqual(get_xdg_data_dir(), data / "tonytak-control-center")

    def test_settings_roundtrip_and_atomic_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "nested" / "settings.json"
            original = AppSettings(
                profiles_dir=Path(tmp) / "profiles",
                agy_bin="/usr/bin/agy",
                chrome_config_dir=Path(tmp) / "chrome",
                chrome_bin="/usr/bin/google-chrome",
                group_bin="/usr/local/bin/group",
                config_dir=Path(tmp) / "cfg",
                data_dir=Path(tmp) / "data",
                theme="light",
                poll_interval_ms=4200,
                default_chat_sender="owner",
                default_ai_model="Gemini Carbon",
                default_ai_effort="XHigh",
                role_chrome_map={"architect": "Profile 2", "docs": "Default"},
            )
            saved = save_settings(original, settings_path)
            self.assertEqual(saved, settings_path)
            mode = stat.S_IMODE(saved.stat().st_mode)
            self.assertEqual(mode, 0o600)

            loaded = load_settings(settings_path)
            self.assertEqual(settings_to_dict(loaded), settings_to_dict(original))

    def test_load_settings_missing_and_corrupt_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            self.assertEqual(load_settings(missing).theme, "dark")

            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(load_settings(corrupt).theme, "dark")

            weird = settings_from_dict(
                {
                    "theme": "neon-rainbow",
                    "poll_interval_ms": 10,
                    "default_ai_effort": "UltraMax",
                    "role_chrome_map": {"ok": "Default", "bad\nkey": "Profile 1", "empty": ""},
                }
            )
            self.assertEqual(weird.theme, "dark")
            self.assertEqual(weird.poll_interval_ms, 500)
            self.assertEqual(weird.default_ai_effort, "High")
            self.assertEqual(weird.role_chrome_map, {"ok": "Default"})

    def test_detect_binaries_prefers_explicit_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            agy = _make_executable(Path(tmp) / "agy", "#!/bin/sh\nexit 0\n")
            chrome = _make_executable(Path(tmp) / "chrome", "#!/bin/sh\nexit 0\n")
            group = _make_executable(Path(tmp) / "group", "#!/bin/sh\nexit 0\n")
            self.assertEqual(detect_agy_bin(str(agy)), str(agy))
            self.assertEqual(detect_chrome_bin(str(chrome)), str(chrome))
            self.assertEqual(detect_group_bin(str(group)), str(group))

    def test_redact_secrets_masks_tokens(self) -> None:
        sample = (
            "ya29.a0AfH6SMC_SECRET 1//0gREFRESH_SECRET "
            f"{_make_fake_jwt({'email': 'a@example.com'})} "
            "sk-1234567890abcdefghij access_token=supersecret"
        )
        redacted = redact_secrets(sample)
        self.assertNotIn("ya29.", redacted)
        self.assertNotIn("1//", redacted)
        self.assertNotIn("eyJ", redacted)
        self.assertNotIn("sk-1234567890", redacted)
        self.assertNotIn("supersecret", redacted)


class TestChromeDiscovery(unittest.TestCase):
    def test_discover_chrome_profiles_links_by_map_and_email(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chrome_dir = root / "chrome"
            chrome_dir.mkdir()
            local_state = {
                "profile": {
                    "info_cache": {
                        "Profile 2": {
                            "name": "Media",
                            "user_name": "media@example.com",
                            "gaia_name": "Media User",
                            "ai_subscription_tier": "pro",
                        },
                        "Default": {
                            "name": "Main",
                            "user_name": "main@example.com",
                            "gaia_name": "Main User",
                        },
                        "Profile 10": {
                            "name": "Extra",
                            "user_name": "extra@example.com",
                        },
                        "../evil": {"name": "Bad"},
                    }
                }
            }
            (chrome_dir / "Local State").write_text(json.dumps(local_state), encoding="utf-8")

            profiles_dir = root / "profiles"
            arch_tok = profiles_dir / "architect" / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
            arch_tok.parent.mkdir(parents=True)
            arch_tok.write_text(json.dumps({"email": "media@example.com"}), encoding="utf-8")

            found = discover_chrome_profiles(
                chrome_config_dir=chrome_dir,
                profiles_dir=profiles_dir,
                role_chrome_map={"frontend": "Default"},
            )
            self.assertEqual([p.profile_dir for p in found], ["Default", "Profile 2", "Profile 10"])
            by_dir = {p.profile_dir: p for p in found}
            self.assertEqual(by_dir["Default"].linked_role, "frontend")
            self.assertEqual(by_dir["Default"].state, "active")
            self.assertEqual(by_dir["Profile 2"].linked_role, "architect")
            self.assertEqual(by_dir["Profile 2"].state, "active")
            self.assertEqual(by_dir["Profile 2"].ai_subscription_tier, "pro")
            self.assertEqual(by_dir["Profile 10"].linked_role, "")
            self.assertEqual(by_dir["Profile 10"].state, "unlinked_chrome")

    def test_discover_chrome_profiles_handles_missing_and_corrupt_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chrome_dir = Path(tmp) / "chrome"
            self.assertEqual(discover_chrome_profiles(chrome_config_dir=chrome_dir), [])
            chrome_dir.mkdir()
            (chrome_dir / "Local State").write_text("{broken", encoding="utf-8")
            self.assertEqual(discover_chrome_profiles(chrome_config_dir=chrome_dir), [])

    def test_open_url_in_chrome_validates_scheme_and_uses_list_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_chrome = _make_executable(Path(tmp) / "chrome", "#!/bin/sh\nexit 0\n")
            custom_cfg = Path(tmp) / "custom-chrome"
            custom_cfg.mkdir()

            for bad_url in (
                "javascript:alert(1)",
                "file:///etc/passwd",
                "data:text/html,hi",
                "https://example.com/\nfoo",
                "",
            ):
                res = open_url_in_chrome(bad_url, chrome_bin=str(fake_chrome))
                self.assertFalse(res["ok"], f"Should reject {bad_url!r}")

            bad_prof = open_url_in_chrome("https://example.com", profile_dir="../escape", chrome_bin=str(fake_chrome))
            self.assertFalse(bad_prof["ok"])

            with mock.patch("tonytak_cc.core.chrome_discovery.subprocess.Popen") as popen_mock:
                popen_mock.return_value.pid = 4321
                res = open_url_in_chrome(
                    "https://accounts.google.com/v3/signin/continue?foo=1",
                    profile_dir="Profile 3",
                    chrome_bin=str(fake_chrome),
                    chrome_config_dir=custom_cfg,
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["pid"], 4321)
            called_cmd = popen_mock.call_args.args[0]
            self.assertIsInstance(called_cmd, list)
            self.assertNotIn("shell", popen_mock.call_args.kwargs)
            self.assertIn(f"--user-data-dir={custom_cfg.resolve()}", called_cmd)
            self.assertIn("--profile-directory=Profile 3", called_cmd)

    def test_chrome_wrapper_env_creates_executes_and_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            args_log = Path(tmp) / "chrome_args.json"
            fake_chrome = _make_executable(
                Path(tmp) / "fake_chrome",
                f"#!{sys.executable}\n"
                "import json, sys\n"
                f"open({str(args_log)!r}, 'w').write(json.dumps(sys.argv[1:]))\n",
            )
            custom_cfg = Path(tmp) / "chrome_cfg"
            custom_cfg.mkdir()

            with chrome_wrapper_env("Profile 7", chrome_bin=str(fake_chrome), chrome_config_dir=custom_cfg) as env:
                wrapper_path = Path(env["BROWSER"])
                wrapper_dir = wrapper_path.parent
                self.assertTrue(wrapper_path.is_file())
                self.assertTrue(env["PATH"].startswith(str(wrapper_dir)))
                bad = subprocess.run([str(wrapper_path), "javascript:alert(1)"], check=False)
                self.assertNotEqual(bad.returncode, 0)
                ok = subprocess.run([str(wrapper_path), "https://example.com/auth"], check=False)
                self.assertEqual(ok.returncode, 0)

            self.assertFalse(wrapper_dir.exists())
            deadline = time.monotonic() + 2.0
            while not args_log.is_file() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(args_log.is_file(), "fake_chrome did not write args_log in time")
            captured = json.loads(args_log.read_text(encoding="utf-8"))
            self.assertIn("--profile-directory=Profile 7", captured)
            self.assertIn(f"--user-data-dir={custom_cfg.resolve()}", captured)
            self.assertIn("https://example.com/auth", captured)

            with self.assertRaises(ValueError):
                build_chrome_xdg_wrapper("../bad", chrome_bin=str(fake_chrome))

    def test_link_and_unlink_role_profile_with_containment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / "profiles"
            fake_home = root / "fake_home"
            group_bin = _make_executable(fake_home / ".local" / "bin" / "group", "#!/bin/sh\n")
            (fake_home / ".config").mkdir(parents=True)
            (fake_home / ".config" / "mimeapps.list").write_text("[Default]\n", encoding="utf-8")

            role_dir = link_role_profile("worker_5", profiles, host_home=fake_home)
            self.assertTrue((role_dir / ".config").is_dir())
            self.assertTrue((role_dir / ".local" / "bin").is_dir())
            self.assertEqual((role_dir / ".local" / "bin" / "group").resolve(), group_bin.resolve())
            self.assertTrue((role_dir / ".config" / "mimeapps.list").is_symlink())

            for bad_role in ("../escape", "a/b", "bad role", "archive", ""):
                with self.assertRaises(ValueError):
                    link_role_profile(bad_role, profiles, host_home=fake_home)
                bad_unlink = unlink_role_profile(bad_role, profiles)
                self.assertFalse(bad_unlink["ok"])

            # Symlink escaping profiles_dir must be refused
            outside = root / "outside"
            outside.mkdir()
            (profiles / "escape_link").symlink_to(outside)
            escaped_res = unlink_role_profile("escape_link", profiles, delete_files=True)
            self.assertFalse(escaped_res["ok"])
            self.assertTrue(outside.is_dir())

            # Archive unlink
            arch_res = unlink_role_profile("worker_5", profiles, delete_files=False)
            self.assertTrue(arch_res["ok"])
            self.assertEqual(arch_res["action"], "archived")
            self.assertFalse(role_dir.exists())
            self.assertTrue(Path(arch_res["archive_path"]).is_dir())

            # Delete unlink
            del_dir = link_role_profile("worker_6", profiles, host_home=fake_home)
            del_res = unlink_role_profile("worker_6", profiles, delete_files=True)
            self.assertTrue(del_res["ok"])
            self.assertEqual(del_res["action"], "deleted")
            self.assertFalse(del_dir.exists())


class TestAccounts(unittest.TestCase):
    def test_extract_profile_email_never_returns_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "role"
            tok = pdir / ".gemini" / "antigravity-cli" / "antigravity-oauth-token-unified"
            tok.parent.mkdir(parents=True)

            # JWT email extraction
            jwt = _make_fake_jwt({"email": "JWT.User@Example.COM"})
            tok.write_text(
                json.dumps({"access_token": "ya29.secret_tok", "refresh_token": "1//refresh_tok", "id_token": jwt}),
                encoding="utf-8",
            )
            self.assertEqual(extract_profile_email(pdir), "jwt.user@example.com")

            # Token-only file yields empty string
            tok.write_text(
                json.dumps(
                    {
                        "access_token": "ya29.fake_access_token",
                        "refresh_token": "1//fake_refresh_token",
                        "bad_ref": "file@script.js",
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(extract_profile_email(pdir), "")

            # Fallback to app_storage.json
            tok.unlink()
            app_storage = pdir / ".config" / "Antigravity" / "app_storage.json"
            app_storage.parent.mkdir(parents=True)
            app_storage.write_text(json.dumps({"email": "stored@example.com"}), encoding="utf-8")
            self.assertEqual(extract_profile_email(pdir), "stored@example.com")

    def test_classify_account_state_all_states(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_dir = Path(tmp) / "empty"
            empty_dir.mkdir()
            self.assertEqual(classify_account_state({"status": "not checked"}, profile_dir=empty_dir), "not_signed_in")
            self.assertEqual(classify_account_state({"placeholder": True, "status": "not checked"}), "not_checked")
            self.assertEqual(
                classify_account_state({"error": "Please verify your account to continue"}),
                "needs_verification",
            )
            self.assertEqual(
                classify_account_state({"tier_reason": "Eligibility check failed"}),
                "needs_verification",
            )
            self.assertEqual(
                classify_account_state({"error": "Open https://accounts.google.com/v3/signin/continue?t=1"}),
                "needs_verification",
            )
            self.assertEqual(classify_account_state({"error": "Please sign in first"}), "not_signed_in")
            self.assertEqual(classify_account_state({"error": "unauthenticated"}), "not_signed_in")
            self.assertEqual(classify_account_state({"status": "active", "ok": True}), "active")
            self.assertEqual(classify_account_state({"status": "unlinked_chrome"}), "unlinked_chrome")
            self.assertEqual(classify_account_state({"status": "error", "ok": False, "error": "boom"}), "error")

    def test_load_report_kpis_merge_and_model_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / "profiles"
            extra = profiles / "worker_12"
            extra_tok = extra / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
            extra_tok.parent.mkdir(parents=True)
            extra_tok.write_text(json.dumps({"email": "w12@example.com"}), encoding="utf-8")

            report_file = root / "accounts_report.json"
            report_payload = {
                "updated_at": 1000,
                "updated_at_iso": "2026-12-28 10:00:00",
                "accounts": [
                    {
                        "role": "altoy",
                        "email": "boss@example.com",
                        "status": "active",
                        "tier": "Paid: Pro / Ultra",
                        "models": [
                            {"id": "gemini-neon-high", "label": "Gemini Neon (High)"},
                            {"id": "gemini-hydrogen-low", "label": "Gemini Hydrogen (Low)"},
                        ],
                        "usage": {
                            "gemini_weekly": {"pct": "80%", "reset": "2026-12-31T00:00:00Z"},
                            "has_5h_limit": True,
                        },
                        "models_error": "note ya29.LEAKED_TOKEN",
                    },
                    {
                        "role": "architect",
                        "email": "arch@example.com",
                        "status": "active",
                        "tier": "Free / Google AI Plus",
                        "models": [{"id": "gemini-hydrogen-high", "label": "Gemini Hydrogen (High)"}],
                        "usage": {"gemini_weekly": {"pct": "40%", "reset": ""}},
                    },
                    {
                        "role": "media_qa",
                        "email": "media@example.com",
                        "status": "blocked",
                        "tier": "Not Eligible",
                        "tier_reason": "Verify https://accounts.google.com/v3/signin/continue?s=abc",
                    },
                ],
            }
            report_file.write_text(json.dumps(report_payload), encoding="utf-8")
            chrome_list = [
                ChromeProfile(
                    profile_dir="Default",
                    display_name="Main",
                    email="boss@example.com",
                    linked_role="altoy",
                    state="active",
                ),
                ChromeProfile(
                    profile_dir="Profile 4",
                    display_name="New",
                    email="new@example.com",
                    linked_role="",
                    state="unlinked_chrome",
                ),
            ]
            loaded = load_accounts_report(report_file, profiles_dir=profiles, chrome_profiles=chrome_list)
            self.assertTrue(loaded["ok"])
            self.assertIn("worker_12", loaded["by_role"])
            self.assertEqual(loaded["by_role"]["worker_12"]["email"], "w12@example.com")
            self.assertNotIn("ya29.LEAKED_TOKEN", loaded["by_role"]["altoy"]["models_error"])
            self.assertEqual(loaded["by_role"]["altoy"]["chrome_profile_dir"], "Default")
            self.assertEqual(loaded["by_role"]["media_qa"]["state"], "needs_verification")
            self.assertTrue(loaded["by_role"]["media_qa"]["verification_url"].startswith("https://accounts.google.com/"))
            self.assertEqual(len(loaded["unlinked_chrome"]), 1)

            kpis = loaded["kpis"]
            self.assertEqual(kpis["active"], 2)
            self.assertEqual(kpis["paid"], 1)
            self.assertEqual(kpis["free"], 1)
            self.assertEqual(kpis["needs_verification"], 1)
            self.assertEqual(kpis["unlinked_chrome"], 1)
            self.assertEqual(kpis["avg_weekly_quota"], 60.0)

            arch_rec = next(r for r in loaded["records"] if r.role == "architect")
            opts = {o.name: o for o in arch_rec.model_options()}
            self.assertTrue(opts["Gemini Hydrogen"].available)
            self.assertTrue(opts["Gemini Neon"].locked)

            merged = merge_single_account(
                loaded,
                {
                    "role": "frontend",
                    "email": "fe@example.com",
                    "status": "active",
                    "tier": "Paid: Pro / Ultra",
                    "usage": {"gemini_weekly": {"pct": "90%", "reset": ""}},
                },
            )
            self.assertEqual(merged["kpis"]["active"], 3)
            self.assertEqual(merged["kpis"]["paid"], 2)
            self.assertEqual(merged["kpis"]["avg_weekly_quota"], 70.0)

            # Standalone compute_kpis check
            standalone = compute_kpis(
                [
                    AccountRecord(role="a", state="not_signed_in"),
                    AccountRecord(
                        role="b",
                        state="active",
                        tier="Free",
                        gemini_weekly=QuotaSlot(available=True, percent=50),
                    ),
                ]
            )
            self.assertEqual(standalone["total"], 2)
            self.assertEqual(standalone["not_signed_in"], 1)
            self.assertEqual(standalone["avg_weekly_quota"], 50.0)

    def test_parse_models_and_usage_outputs(self) -> None:
        m = parse_models_output(
            "\x1b[32mFetching available models...\x1b[0m\n"
            "gemini-neon-high\tGemini Neon (High)\n"
            "gemini-hydrogen-low  Gemini Hydrogen (Low)\n"
        )
        self.assertTrue(m["ok"])
        self.assertEqual(len(m["models"]), 2)
        self.assertIn("Gemini Neon", m["families"])

        u = parse_usage_output(
            "Gemini Models Weekly  75%  2026-12-31T00:00:00Z\n"
            "Gemini Models Five Hour  disabled\n"
            "Claude and GPT Weekly  90%  2026-12-30T12:00:00Z\n"
        )
        self.assertTrue(u["ok"])
        self.assertTrue(u["has_5h_limit"])
        self.assertTrue(u["has_claude_section"])
        self.assertEqual(u["gemini_weekly"]["pct"], "75%")
        self.assertEqual(u["gemini_5h"]["pct"], "disabled")

    def test_run_check_accounts_mock_script_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_path = root / "report.json"
            mock_script = root / "mock_check.py"
            mock_script.write_text(
                "import json, sys, time\n"
                "args = sys.argv[1:]\n"
                "if '--role' in args:\n"
                "    role = args[args.index('--role') + 1]\n"
                "    if role == 'sleep':\n"
                "        time.sleep(10)\n"
                "    if role == 'leak':\n"
                "        payload = {'ok': False, 'role': 'leak', 'status': 'error', 'error': 'tok ya29.SECRET99'}\n"
                "        print(json.dumps(payload))\n"
                "        sys.exit(1)\n"
                "    print(json.dumps({'ok': True, 'role': role, 'status': 'active', 'tier': 'Free'}))\n"
                "else:\n"
                "    acc = {'role': 'architect', 'status': 'active', 'error': '1//REF'}\n"
                "    print(json.dumps({'ok': True, 'accounts': [acc]}))\n",
                encoding="utf-8",
            )

            single = run_check_accounts(role="architect", script_path=mock_script, report_path=report_path)
            self.assertTrue(single["ok"])
            self.assertEqual(single["mode"], "single")
            self.assertEqual(single["account"]["state"], "active")

            full = run_check_accounts(script_path=mock_script, report_path=report_path)
            self.assertTrue(full["ok"])
            self.assertEqual(full["mode"], "full")
            self.assertNotIn("1//REF", full["report"]["accounts"][0]["error"])

            leak = run_check_accounts(role="leak", script_path=mock_script)
            self.assertFalse(leak["ok"])
            self.assertNotIn("ya29.SECRET99", leak["error"])
            self.assertNotIn("ya29.SECRET99", leak["account"]["error"])

            timed = run_check_accounts(role="sleep", script_path=mock_script, timeout=0.3)
            self.assertFalse(timed["ok"])
            self.assertTrue(timed["timed_out"])

            ev = threading.Event()
            timer = threading.Timer(0.25, ev.set)
            timer.start()
            try:
                cancelled = run_check_accounts(role="sleep", script_path=mock_script, timeout=5, cancel_event=ev)
            finally:
                timer.cancel()
            self.assertFalse(cancelled["ok"])
            self.assertTrue(cancelled["cancelled"])

    def test_run_check_accounts_standalone_agy_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / "profiles"
            role_dir = profiles / "worker_2"
            tok = role_dir / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
            tok.parent.mkdir(parents=True)
            tok.write_text(json.dumps({"email": "w2@example.com"}), encoding="utf-8")

            report_path = root / "out_report.json"
            mock_agy = _make_executable(
                root / "mock_agy",
                f"#!{sys.executable}\n"
                "import sys\n"
                "sub = sys.argv[-1]\n"
                "if sub == 'usage':\n"
                "    print('Gemini Models Weekly  88%  2026-12-31T00:00:00Z')\n"
                "    print('Gemini Models Five Hour  92%  2026-12-28T23:00:00Z')\n"
                "elif sub == 'models':\n"
                "    print('gemini-neon-high  Gemini Neon (High)')\n"
                "    print('gemini-hydrogen-high  Gemini Hydrogen (High)')\n",
            )

            single = run_check_accounts(
                role="worker_2",
                script_path=root / "nonexistent.py",
                agy_bin=str(mock_agy),
                profiles_dir=profiles,
            )
            self.assertTrue(single["ok"])
            self.assertEqual(single["account"]["email"], "w2@example.com")
            self.assertEqual(single["account"]["tier"], "Paid: Pro / Ultra")
            self.assertEqual(single["account"]["state"], "active")

            full = run_check_accounts(
                script_path=None,
                report_path=report_path,
                agy_bin=str(mock_agy),
                profiles_dir=profiles,
            )
            self.assertTrue(full["ok"])
            self.assertTrue(report_path.is_file())
            self.assertEqual(stat.S_IMODE(report_path.stat().st_mode), 0o600)
            self.assertEqual(len(full["report"]["accounts"]), 1)

    def test_parse_usage_json_and_fast_progress_refresh(self) -> None:
        raw_json = json.dumps(
            {
                "status": "SUCCESS",
                "command": {
                    "name": "usage",
                    "data": {
                        "groups": [
                            {
                                "name": "Gemini Models",
                                "buckets": [
                                    {
                                        "id": "gemini-weekly",
                                        "name": "Weekly Limit Remaining",
                                        "window": "weekly",
                                        "remaining_fraction": 0.967,
                                        "reset_time": "2026-12-28T22:50:02Z",
                                    },
                                    {
                                        "id": "gemini-5h",
                                        "name": "Five Hour Limit Remaining",
                                        "window": "5h",
                                        "remaining_fraction": 0.033,
                                        "reset_time": "2026-12-29T00:07:37Z",
                                    },
                                ],
                            },
                            {
                                "name": "Claude and GPT models",
                                "buckets": [
                                    {
                                        "id": "3p-weekly",
                                        "name": "Weekly Limit Remaining",
                                        "window": "weekly",
                                        "remaining_fraction": 0,
                                        "reset_time": "2026-12-30T03:54:22Z",
                                    },
                                    {
                                        "id": "3p-5h",
                                        "name": "Five Hour Limit Remaining",
                                        "window": "5h",
                                        "disabled": True,
                                        "remaining_fraction": 1,
                                    },
                                ],
                            },
                        ]
                    },
                },
            }
        )
        parsed = parse_usage_output(raw_json)
        self.assertTrue(parsed["ok"])
        self.assertTrue(parsed["has_5h_limit"])
        self.assertTrue(parsed["has_claude_section"])
        self.assertEqual(parsed["gemini_weekly"]["pct"], "97%")
        self.assertEqual(parsed["gemini_weekly"]["remaining_exact"], 96.7)
        self.assertEqual(parsed["gemini_weekly"]["used_pct"], 3.3)
        self.assertEqual(parsed["gemini_5h"]["pct"], "3%")
        self.assertEqual(parsed["gemini_5h"]["used_pct"], 96.7)
        self.assertEqual(parsed["claude_weekly"]["pct"], "0%")
        self.assertTrue(parsed["claude_5h"]["disabled"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles = root / "profiles"
            role_dir = profiles / "worker_3"
            tok = role_dir / ".gemini" / "antigravity-cli" / "antigravity-oauth-token-unified"
            tok.parent.mkdir(parents=True)
            tok.write_text(json.dumps({"email": "w3@example.com"}), encoding="utf-8")
            (role_dir / ".gemini" / "antigravity-unified-session").write_text("ok", encoding="utf-8")

            report_path = root / "accounts_report.json"
            report_path.write_text(
                json.dumps(
                    {
                        "updated_at": 100,
                        "accounts": [
                            {
                                "role": "worker_3",
                                "models": [{"id": "gemini-hydrogen-high", "label": "Gemini Hydrogen (High)"}],
                                "model_families": ["Gemini Hydrogen"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            calls_log = root / "calls.log"
            mock_agy = _make_executable(
                root / "mock_agy_json",
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                f"with open({str(calls_log)!r}, 'a') as fh: fh.write(' '.join(sys.argv[1:]) + '\\n')\n"
                "home = os.environ.get('HOME', '')\n"
                "assert os.path.exists(os.path.join(home, '.gemini', 'antigravity-unified-session'))\n"
                "if 'usage' in sys.argv:\n"
                f"    print({raw_json!r})\n",
            )
            events: list[tuple[int, int, str]] = []
            res = run_check_accounts(
                report_path=report_path,
                agy_bin=str(mock_agy),
                profiles_dir=profiles,
                prefer_standalone_fast=True,
                include_models="auto",
                on_progress=lambda d, t, r, _a: events.append((d, t, r)),
            )
            self.assertTrue(res["ok"])
            self.assertEqual(events, [(1, 1, "worker_3")])
            # Because worker_3 already had cached models, include_models="auto" skipped slow `agy models`
            invocations = calls_log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(invocations), 1)
            self.assertIn("--json", invocations[0])
            reloaded = load_accounts_report(report_path, profiles_dir=profiles)
            self.assertEqual(reloaded["by_role"]["worker_3"]["usage"]["gemini_5h"]["pct"], "3%")


if __name__ == "__main__":
    unittest.main()
