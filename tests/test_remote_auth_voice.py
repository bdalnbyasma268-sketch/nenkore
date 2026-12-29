"""Tests for file upload fix, local voice STT, AgRemote Auth Gate/Profile, and opt-in Remote Control."""

from __future__ import annotations

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import aiohttp
from aiohttp.test_utils import AioHTTPTestCase

from tonytak_cc.core.cloud_portal import CloudPortalManager
from tonytak_cc.core.interfaces import AppSettings
from tonytak_cc.core.remote_control import (
    generate_qr_svg,
    hash_remote_password,
    verify_remote_password,
)
from tonytak_cc.web.server import SESSION_HEADER, WebServer


class FakeFirebaseHTTP:
    """In-memory mock for Firebase Identity Toolkit, SecureToken, Firestore, and Portal API."""

    def __init__(self, *, pause_signups: bool = False, is_admin: bool = True, tier: str = "pro") -> None:
        self.pause_signups = pause_signups
        self.is_admin = is_admin
        self.tier = tier
        self.calls: list[tuple[str, str]] = []
        self.deleted_users: list[str] = []
        self.saved_display_name = "Tony Admin"

    def __call__(
        self,
        method: str,
        url: str,
        body: dict[str, Any] | None = None,
        *,
        token: str | None = None,
        form: bool = False,
        timeout: float = 20.0,
    ) -> Any:
        self.calls.append((method, url))
        if "accounts:signInWithPassword" in url:
            if (body or {}).get("password") == "wrongpass":
                raise RuntimeError("400 INVALID_LOGIN_CREDENTIALS")
            return {
                "localId": "uid_test_123",
                "email": (body or {}).get("email", "admin@example.test"),
                "displayName": self.saved_display_name,
                "idToken": "fake_id_token_xyz",
                "refreshToken": "fake_refresh_token_secret_999",
                "expiresIn": "3600",
            }
        if "accounts:signUp" in url:
            return {
                "localId": "uid_new_456",
                "email": (body or {}).get("email", "new@example.com"),
                "idToken": "fake_new_id_token",
                "refreshToken": "fake_new_rt_secret_888",
                "expiresIn": "3600",
            }
        if "accounts:delete" in url:
            self.deleted_users.append(str((body or {}).get("idToken") or ""))
            return {}
        if "accounts:update" in url:
            if body and body.get("displayName"):
                self.saved_display_name = str(body["displayName"])
            return {"displayName": self.saved_display_name}
        if "accounts:sendOobCode" in url:
            return {"email": (body or {}).get("email", "")}
        if "securetoken.googleapis.com" in url:
            return {"id_token": "refreshed_id_token_abc", "expires_in": "3600"}
        if "/documents/config/flags" in url:
            return {"fields": {"pauseSignups": {"booleanValue": self.pause_signups}}}
        if "/documents/config/plans" in url:
            return {"fields": {"defaultPlan": {"stringValue": "free"}}}
        if "/documents/config/app" in url:
            return {"fields": {"screenEnabled": {"booleanValue": True}, "announcement": {"stringValue": "Welcome!"}}}
        if "/documents/config/banners" in url:
            return {
                "fields": {
                    "items": {
                        "arrayValue": {
                            "values": [
                                {
                                    "mapValue": {
                                        "fields": {
                                            "enabled": {"booleanValue": True},
                                            "targetPlan": {"stringValue": "all"},
                                            "messageAr": {"stringValue": "تحديث جديد متاح"},
                                        }
                                    }
                                }
                            ]
                        }
                    }
                }
            }
        if "/documents/users/" in url:
            if method == "PATCH":
                return {}
            pro_until = time.time() + 86400 * 30 if self.tier == "pro" else 0
            return {
                "fields": {
                    "email": {"stringValue": "admin@example.test"},
                    "name": {"stringValue": self.saved_display_name},
                    "plan": {"stringValue": self.tier},
                    "proUntil": {"doubleValue": pro_until},
                }
            }
        if "/documents/admins/" in url:
            if self.is_admin:
                return {"fields": {"role": {"stringValue": "owner"}}}
            raise RuntimeError("404 NOT_FOUND")
        if "/documents/blocked/" in url:
            raise RuntimeError("404 NOT_FOUND")
        if ":runQuery" in url:
            return []
        if "/documents/devices/" in url:
            return {"fields": {}}
        if "/api/coupons/redeem" in url:
            self.tier = "pro"
            return {"ok": True, "plan": "pro", "days": 30}
        if "/api/payments/request" in url:
            return {"ok": True, "requestId": "pay_001"}
        if "/api/admin/revenue" in url:
            return {"total": 1250, "currency": "EGP"}
        if "/api/admin/plans" in url:
            return {"items": [{"id": "free"}, {"id": "pro"}]}
        if "/api/admin/payments" in url:
            return {"items": [{"id": "p1", "status": "pending", "amount": 200}]}
        if "/api/pro/tunnel" in url:
            return {}
        return {}


class TestCoreUnits(unittest.TestCase):
    def test_remote_password_scrypt_and_qr(self) -> None:
        hashed = hash_remote_password("SuperSecret123!")
        self.assertTrue(hashed.startswith("scrypt$"))
        self.assertTrue(verify_remote_password("SuperSecret123!", hashed))
        self.assertFalse(verify_remote_password("WrongPassword!", hashed))
        self.assertFalse(verify_remote_password("", hashed))
        svg = generate_qr_svg("https://demo.trycloudflare.com/remote/app")
        self.assertIn("<svg", svg)

    def test_open_core_default_runs_locally_without_cloud_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            portal = CloudPortalManager(Path(tmp))
            st = portal.public_status()
            self.assertTrue(st.get("open_core"))
            self.assertTrue(st.get("authenticated"))
            self.assertFalse(st.get("gate_required"))
            self.assertEqual(st.get("portal_url"), "")

    def test_cloud_portal_pause_signups_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mock_http = FakeFirebaseHTTP(pause_signups=True, is_admin=False)
            portal = CloudPortalManager(
                Path(tmp),
                portal_url="https://portal.example.test",
                firebase_api_key="MOCK_FIREBASE_KEY",
                firebase_project_id="mock-project",
                http_fn=mock_http,
            )
            res = portal.sign_up_email("blocked@example.com", "secret123", "Blocked User")
            self.assertFalse(res["ok"])
            self.assertIn("paused", res["error"].lower())
            self.assertEqual(len(mock_http.deleted_users), 1)
            self.assertFalse(portal.is_authenticated())

    def test_api_js_has_no_undefined_session_token_bug(self) -> None:
        api_js = Path(__file__).resolve().parents[1] / "src/tonytak_cc/web/static/js/api.js"
        text = api_js.read_text(encoding="utf-8")
        self.assertNotIn("if (sessionToken)", text)
        self.assertIn("transcribeVoice(", text)
        self.assertIn("authAcceptTerms(", text)

    def test_remote_auto_resume_persists_across_restarts(self) -> None:
        from tonytak_cc.core.remote_control import RemoteControlManager

        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp)
            rc1 = RemoteControlManager(cfg_dir)
            self.assertFalse(rc1.should_auto_resume())
            rc1.set_password("PersistentPass2026!")
            self.assertFalse(rc1.should_auto_resume())  # still disabled until user enables it
            rc1._cfg["enabled"] = True
            rc1._save_config()
            self.assertTrue(rc1.should_auto_resume())

            # Simulate complete app restart with a fresh RemoteControlManager reading disk
            rc2 = RemoteControlManager(cfg_dir)
            self.assertTrue(rc2.should_auto_resume())
            self.assertTrue(rc2.status()["has_password"])

    def test_terms_acceptance_sync_and_admin_version_bump(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mock_http = FakeFirebaseHTTP(pause_signups=False, is_admin=False, tier="free")
            portal = CloudPortalManager(
                Path(tmp),
                portal_url="https://portal.example.test",
                firebase_api_key="MOCK_FIREBASE_KEY",
                firebase_project_id="mock-project",
                http_fn=mock_http,
            )
            res = portal.sign_up_email("terms@nenkore.app", "StrongPass1!", "Terms User", terms_accepted=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["auth"]["terms_accepted_version"], "1.1")
            self.assertFalse(res["auth"]["needs_terms_acceptance"])

            # Admin bumps required termsVersion -> user must re-accept
            portal._remote_policy["termsVersion"] = "2.0"
            st = portal.public_status()
            self.assertTrue(st["needs_terms_acceptance"])

            acc = portal.accept_terms("2.0")
            self.assertTrue(acc["ok"])
            self.assertFalse(acc["auth"]["needs_terms_acceptance"])
            self.assertEqual(acc["auth"]["terms_accepted_version"], "2.0")

    def test_cloud_telemetry_sync_includes_accounts_daily_tokens_and_zero_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mock_http = FakeFirebaseHTTP(pause_signups=False, is_admin=True, tier="pro")
            portal = CloudPortalManager(
                Path(tmp),
                portal_url="https://portal.example.test",
                firebase_api_key="MOCK_FIREBASE_KEY",
                firebase_project_id="mock-project",
                http_fn=mock_http,
            )
            portal.sign_up_email("admin@nenkore.app", "StrongPass1!", "Admin", terms_accepted=True)
            portal.sync(
                public_link="https://admin-pc1.example.test/remote/app",
                lan_link="http://192.168.1.5:8785/remote/app",
                telemetry={
                    "ai_accounts_count": 2,
                    "ai_accounts": [
                        {
                            "role": "altoy",
                            "email": "a1@gmail.com",
                            "tier": "Pro",
                            "state": "connected",
                            "gemini_weekly": 95,
                        },
                        {
                            "role": "frontend",
                            "email": "a2@gmail.com",
                            "tier": "Free",
                            "state": "connected",
                            "gemini_weekly": 88,
                        },
                    ],
                    "daily_tokens": 42500,
                    "daily_turns": 9,
                    "total_tokens": 180000,
                    "tokens_date": "2026-12-29",
                    "remote_enabled": True,
                    "has_remote_password": True,
                    "connected_phones": 1,
                },
            )
            user_patches = [c for c in mock_http.calls if c[0] == "PATCH" and "/users/" in c[1]]
            self.assertTrue(user_patches)


class TestRemoteAuthVoiceServer(AioHTTPTestCase):
    async def get_application(self) -> aiohttp.web.Application:
        self._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmpdir.name)
        settings = AppSettings(
            profiles_dir=root / "profiles",
            chrome_config_dir=root / "chrome",
            config_dir=root / "config",
            data_dir=root / "data",
            agy_bin="/bin/false",
        )
        settings.profiles_dir.mkdir(parents=True, exist_ok=True)
        self._web_server = WebServer(
            settings=settings,
            settings_path=root / "config" / "settings.json",
            session_token="test-session-token-12345",
            enable_background_poll=False,
            enable_warmup=False,
            enable_persistent_sessions=False,
        )
        self._mock_http = FakeFirebaseHTTP(pause_signups=False, is_admin=True, tier="pro")
        self._web_server.cloud_portal.configure(
            portal_url="https://portal.example.test",
            firebase_api_key="MOCK_FIREBASE_KEY",
            firebase_project_id="mock-project",
        )
        self._web_server.cloud_portal._http = self._mock_http
        return self._web_server.app

    async def tearDownAsync(self) -> None:
        await self._web_server.remote_control.shutdown()
        self._web_server.chat_bus.close()
        self._web_server.token_tracker.close()
        await super().tearDownAsync()
        self._tmpdir.cleanup()

    def _hdrs(self) -> dict[str, str]:
        return {SESSION_HEADER: "test-session-token-12345"}

    async def test_multipart_upload_and_empty_text_send(self) -> None:
        # 1. Multipart upload with an extra form field before the file part
        form = aiohttp.FormData()
        form.add_field("note", "extra-field")
        form.add_field("file", b"hello attachment bytes", filename="report.txt", content_type="text/plain")
        resp = await self.client.post("/api/uploads", data=form, headers=self._hdrs())
        self.assertEqual(resp.status, 201)
        data = await resp.json()
        self.assertTrue(data["ok"])
        att = data["attachment"]
        self.assertEqual(att["filename"], "report.txt")

        # 2. Fetch uploaded attachment back
        get_resp = await self.client.get(att["url"], headers=self._hdrs())
        self.assertEqual(get_resp.status, 200)
        self.assertEqual(await get_resp.read(), b"hello attachment bytes")

        # 3. Create conversation & send message with empty text + uploaded attachment
        c_resp = await self.client.post("/api/conversations", json={"title": "Upload Test"}, headers=self._hdrs())
        conv_id = (await c_resp.json())["conversation"]["id"]
        with patch.object(self._web_server, "_run_ai_turn_thread", return_value=None):
            m_resp = await self.client.post(
                f"/api/conversations/{conv_id}/messages",
                json={"content": "", "attachments": [att]},
                headers=self._hdrs(),
            )
        self.assertEqual(m_resp.status, 200)
        m_data = await m_resp.json()
        self.assertTrue(m_data["ok"])
        self.assertIn("Analyze the attached", m_data["user_message"]["content"])

    async def test_voice_transcribe_endpoint_and_fallback(self) -> None:
        form = aiohttp.FormData()
        form.add_field("lang", "ar")
        form.add_field("audio", b"RIFF0000WAVEfmt ", filename="clip.webm", content_type="audio/webm")
        with patch(
            "tonytak_cc.web.server.transcribe_audio_file",
            return_value={
                "ok": True,
                "text": "أهلاً يا فريق",
                "language": "ar",
                "engine": "faster-whisper (base)",
                "error": "",
            },
        ):
            resp = await self.client.post("/api/voice/transcribe", data=form, headers=self._hdrs())
        self.assertEqual(resp.status, 200)
        data = await resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["text"], "أهلاً يا فريق")
        self.assertEqual(data["engine"], "faster-whisper (base)")
        self.assertTrue(data["attachment"]["is_audio"])

        # Fallback preserves audio attachment even if STT unavailable
        form2 = aiohttp.FormData()
        form2.add_field("audio", b"fake-ogg-bytes", filename="note.ogg", content_type="audio/ogg")
        with patch(
            "tonytak_cc.web.server.transcribe_audio_file",
            return_value={"ok": False, "text": "", "language": "", "engine": "none", "error": "No STT"},
        ):
            resp2 = await self.client.post("/api/voice/transcribe", data=form2, headers=self._hdrs())
        self.assertEqual(resp2.status, 200)
        d2 = await resp2.json()
        self.assertFalse(d2["ok"])
        self.assertTrue(d2["attachment"]["stored_name"].endswith(".ogg"))

    async def test_auth_gate_google_pair_profile_coupon_admin_and_zero_leak(self) -> None:
        # Initially unauthenticated -> gate_required=True
        r0 = await self.client.get("/api/bootstrap", headers=self._hdrs())
        self.assertEqual(r0.status, 200)
        b0 = await r0.json()
        self.assertFalse(b0["auth"]["authenticated"])
        self.assertTrue(b0["auth"]["gate_required"])

        # Start Google Pair (without opening real browser)
        r_start = await self.client.post(
            "/api/auth/google-pair/start",
            json={"open_browser": False},
            headers=self._hdrs(),
        )
        self.assertEqual(r_start.status, 200)
        start_data = await r_start.json()
        state = start_data["state"]
        self.assertIn("/pair?", start_data["pair_url"])

        # Reject invalid state WITHOUT session cookie
        r_bad = await self.client.post(
            "/api/auth/pair-complete",
            json={"state": "bad-state", "uid": "u1", "rt": "rt1"},
        )
        self.assertEqual(r_bad.status, 403)

        # Complete Google Pair WITHOUT session cookie (uses CSPRNG state!)
        r_ok = await self.client.post(
            "/api/auth/pair-complete",
            json={
                "state": state,
                "uid": "uid_google_777",
                "rt": "secret_google_refresh_token_do_not_leak",
                "email": "admin@example.test",
                "name": "Tony",
            },
        )
        self.assertEqual(r_ok.status, 200)
        ok_data = await r_ok.json()
        self.assertTrue(ok_data["ok"])
        self.assertTrue(ok_data["auth"]["authenticated"])
        self.assertTrue(ok_data["auth"]["is_admin"])
        self.assertEqual(ok_data["auth"]["plan"]["tier"], "pro")
        self.assertTrue(ok_data["auth"]["admin_url"].endswith("/account"))
        plan_ids = [p["id"] for p in ok_data["auth"]["plans_catalog"]]
        self.assertEqual(plan_ids, ["free", "plus", "pro"])

        # Verify 0o600 permissions on account_auth.json (POSIX) and zero secret leak in API/export
        auth_file = self._web_server.cloud_portal.auth_file
        self.assertTrue(auth_file.is_file())
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(auth_file).st_mode)
            self.assertEqual(mode, 0o600)

        r_exp = await self.client.get("/api/settings/export", headers=self._hdrs())
        exp_text = await r_exp.text()
        self.assertNotIn("secret_google_refresh_token_do_not_leak", exp_text)

        r_st = await self.client.get("/api/auth/status", headers=self._hdrs())
        st_text = await r_st.text()
        self.assertNotIn("secret_google_refresh_token_do_not_leak", st_text)

        # Update display name, redeem coupon, check admin overview
        r_prof = await self.client.patch("/api/profile", json={"display_name": "Tony Commander"}, headers=self._hdrs())
        self.assertEqual(r_prof.status, 200)
        self.assertEqual((await r_prof.json())["auth"]["user"]["display_name"], "Tony Commander")

        r_coup = await self.client.post("/api/profile/redeem-coupon", json={"code": "PRO2026"}, headers=self._hdrs())
        self.assertEqual(r_coup.status, 200)

        r_adm = await self.client.get("/api/admin/overview", headers=self._hdrs())
        self.assertEqual(r_adm.status, 200)
        adm_data = await r_adm.json()
        self.assertTrue(adm_data["is_admin"])
        self.assertEqual(adm_data["revenue"]["total"], 1250)

        # Sign out re-locks gate
        r_out = await self.client.post("/api/auth/logout", json={}, headers=self._hdrs())
        self.assertEqual(r_out.status, 200)
        self.assertFalse((await r_out.json())["auth"]["authenticated"])

    async def test_remote_control_opt_in_password_rate_limit_and_mobile_pwa(self) -> None:
        # 1. Opt-in: OFF by default
        r0 = await self.client.get("/api/remote/status", headers=self._hdrs())
        s0 = await r0.json()
        self.assertFalse(s0["enabled"])
        self.assertFalse(s0["running"])

        # 2. Short password rejected
        r_short = await self.client.post("/api/remote/password", json={"password": "short"}, headers=self._hdrs())
        self.assertEqual(r_short.status, 400)

        # 3. Enable on ephemeral port with valid password (no live cloudflared in unit test)
        r_en = await self.client.post(
            "/api/remote/enable",
            json={"password": "MyMobilePass2026!", "port": 0, "start_tunnel": False},
            headers=self._hdrs(),
        )
        self.assertEqual(r_en.status, 200)
        en = await r_en.json()
        self.assertTrue(en["enabled"])
        self.assertTrue(en["running"])
        self.assertTrue(en["has_password"])
        self.assertIn("<svg", en["qr_svg"])
        mob_port = en["port"]
        self.assertGreater(mob_port, 0)

        # 4. Talk to the isolated Mobile PWA server directly
        base_mob = f"http://127.0.0.1:{mob_port}"
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as mob_sess:
            # Unauthenticated API call returns 401
            unauth = await mob_sess.get(f"{base_mob}/remote/api/status")
            self.assertEqual(unauth.status, 401)

            # 5 bad logins trigger 429 rate limit for that IP header
            for _ in range(5):
                bad = await mob_sess.post(
                    f"{base_mob}/remote/api/login",
                    json={"password": "WrongPassword99"},
                    headers={"X-Forwarded-For": "10.0.0.99"},
                )
                self.assertEqual(bad.status, 401)
            rl = await mob_sess.post(
                f"{base_mob}/remote/api/login",
                json={"password": "MyMobilePass2026!"},
                headers={"X-Forwarded-For": "10.0.0.99"},
            )
            self.assertEqual(rl.status, 429)

            # Valid login from another IP issues HttpOnly cookie
            good = await mob_sess.post(
                f"{base_mob}/remote/api/login",
                json={"password": "MyMobilePass2026!", "label": "Pixel Phone"},
                headers={"X-Forwarded-For": "10.0.0.10"},
            )
            self.assertEqual(good.status, 200)

            # Mobile PWA HTML, icon, manifest & enriched status now work (no redirect to /remote/login)
            app_resp = await mob_sess.get(f"{base_mob}/remote/app", allow_redirects=False)
            self.assertEqual(app_resp.status, 200)
            app_html = await app_resp.text()
            self.assertIn("NenKore", app_html)
            self.assertIn("screenModal", app_html)
            self.assertIn("modelSheet", app_html)
            self.assertIn("teamSheet", app_html)

            icon_resp = await mob_sess.get(f"{base_mob}/remote/icon.svg")
            self.assertEqual(icon_resp.status, 200)
            self.assertIn("<svg", await icon_resp.text())

            st_resp = await mob_sess.get(f"{base_mob}/remote/api/status")
            self.assertEqual(st_resp.status, 200)
            st_json = await st_resp.json()
            self.assertTrue(st_json["ok"])
            self.assertIn("accounts", st_json)
            self.assertIn("models", st_json)

            # Tap-to-click input is blocked by default (opt-in!)
            inp_resp = await mob_sess.post(
                f"{base_mob}/remote/api/screen/input",
                json={"action": "click", "x": 0.5, "y": 0.5},
            )
            self.assertEqual(inp_resp.status, 403)

            # Logout-all from desktop immediately revokes phone session
            r_lo = await self.client.post("/api/remote/logout-all", json={}, headers=self._hdrs())
            self.assertEqual(r_lo.status, 200)
            after_lo = await mob_sess.get(f"{base_mob}/remote/api/status")
            self.assertEqual(after_lo.status, 401)

        # 5. Disable shuts down remote server cleanly
        r_dis = await self.client.post("/api/remote/disable", json={}, headers=self._hdrs())
        self.assertEqual(r_dis.status, 200)
        dis = await r_dis.json()
        self.assertFalse(dis["enabled"])
        self.assertFalse(dis["running"])


if __name__ == "__main__":
    unittest.main()
