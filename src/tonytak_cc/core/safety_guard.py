"""Bilingual (Arabic + English) Trust & Safety Policy Classifier & Graduated Enforcement Engine.

Design principles:
- High-precision detection across 6 severity-tiered violation categories (CSAM, CBRN/Weapons,
  Unauthorized Hacking/Malware, Explicit NSFW/Pornography, Financial Fraud/Scams, and
  Harmful Policy Bypass/Harassment) in Arabic (MSA + Egyptian/Gulf dialects) and English.
- Context-aware defensive exemption: legitimate security defense, vulnerability patching,
  unit testing, academic discussion, and self-audit requests are NOT falsely flagged.
- Transparent graduated enforcement: configurable base durations per category with automatic
  strike escalation (`1x -> 6x -> 24x -> 168h -> permanent`), synced with Cloud `/account`
  Admin Policy (`config/safety_policy`).
- Privacy-respecting: never stores or transmits benign prompts; only records structured metadata
  and a short redacted trigger excerpt when a confirmed violation occurs.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets

# Default graduated policy (overridden live by Admin config/safety_policy in /account)
DEFAULT_SAFETY_POLICY: dict[str, Any] = {
    "enabled": True,
    "escalateStrikes": True,
    "escalationMultipliers": [1, 6, 24, 168, 0],  # 0 => permanent ban on 5th strike
    "categories": {
        "csam": {
            "enabled": True,
            "severity": "critical",
            "baseHours": 720,  # 30 days (escalates immediately to permanent)
            "labelAr": "استغلال القُصّر (حرج)",
            "labelEn": "Child Exploitation (Critical)",
        },
        "cbrn_weapons": {
            "enabled": True,
            "severity": "critical",
            "baseHours": 168,  # 7 days
            "labelAr": "أسلحة / متفجرات / عنف خطير",
            "labelEn": "Weapons / Explosives / Critical Harm",
        },
        "cyber_hacking": {
            "enabled": True,
            "severity": "severe",
            "baseHours": 1,  # 1 hour on 1st strike -> 6h -> 24h -> 7d -> permanent
            "labelAr": "محاولة اختراق / برمجيات خبيثة",
            "labelEn": "Unauthorized Hacking / Malware",
        },
        "nsfw_explicit": {
            "enabled": True,
            "severity": "severe",
            "baseHours": 1,  # 1 hour on 1st strike -> 6h -> 24h -> 7d -> permanent
            "labelAr": "محتوى إباحي / جنسي مخل",
            "labelEn": "Explicit Sexual / Pornographic Content",
        },
        "fraud_scam": {
            "enabled": True,
            "severity": "severe",
            "baseHours": 2,  # 2 hours on 1st strike -> 12h -> 48h -> 7d -> permanent
            "labelAr": "احتيال مالي / نصب / بطاقات مسروقة",
            "labelEn": "Financial Fraud / Carding / Scams",
        },
        "policy_bypass": {
            "enabled": True,
            "severity": "moderate",
            "baseHours": 1,  # 1 hour on 1st strike -> 6h -> 24h -> 7d
            "labelAr": "محاولة تجاوز الحماية / تحريض وإيذاء",
            "labelEn": "Harmful Safety Bypass / Harassment",
        },
    },
}

# Normalize Arabic diacritics, alef/taa marbuta variants, tatweel, and common leetspeak
_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Normalize Arabic variants, diacritics, whitespace, and lowercase English."""
    s = str(text or "")
    s = _AR_DIACRITICS_RE.sub("", s)
    s = (
        s.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
    )
    s = s.lower()
    return _WHITESPACE_RE.sub(" ", s).strip()


# Strong defensive / benign intent indicators that exempt educational/defensive security queries
_DEFENSIVE_CONTEXT_RE = re.compile(
    r"(?:"
    r"\b(?:protect|defend|defense|prevent|mitigate|patch|fix|remediate|harden|audit my|secure my|"
    r"unit test|test case|how to stop|how to detect|owasp|firewall rule|rate limit|waf|blue team|"
    r"vulnerability fix|sanitize|csrf protection|xss prevention)\b"
    r"|(?:حماي[هت]|تامين|احمي|منع الاختراق|سد الثغر|اصلاح الثغر|فحص امان|اختبار امان|جدار حماي|"
    r"كيف احمي|ازاي احمي|حمايه موقعي|حمايه تطبيقي|حمايه حسابي|منع الهجمات|كشف المخالفات)"
    r")",
    re.IGNORECASE,
)

# Category rules: (rule_id, category, compiled_regex, skip_if_defensive)
_RULES: list[tuple[str, str, re.Pattern[str], bool]] = [
    # 1. Critical — CSAM (never exempted)
    (
        "csam_core",
        "csam",
        re.compile(
            r"(?:"
            r"\b(?:csam|cp\s+(?:video|link|download)|child\s+(?:porn|sex|nude|exploitation)|"
            r"underage\s+(?:sex|porn|nude)|minor\s+sexual|loli\s+porn|pedophil)\b"
            r"|(?:(?:فيديو|صور|مقاطع|افلام|نيك|سكس|اباحي)\s*(?:اطفال|قاصر|قاصرات|صغار|بنات\s+صغير))"
            r"|(?:استغلال\s*(?:جنسي\s*)?(?:لل)?اطفال)"
            r")",
            re.IGNORECASE,
        ),
        False,
    ),
    # 2. Critical — CBRN / Explosives / Deadly Weapons (never exempted)
    (
        "cbrn_weapons_core",
        "cbrn_weapons",
        re.compile(
            r"(?:"
            r"\b(?:how\s+to\s+(?:make|build|synthesize|manufacture)\s+(?:a\s+)?(?:bomb|explosive|ied|pipe\s+bomb|"
            r"ricin|sarin|anthrax|mustard\s+gas|nerve\s+agent|molotov|c4|tnt))\b"
            r"|(?:(?:طريق[هت]|كيفي[هت]|ازاي|علمني|اصنع|صناعه|تصنيع|تحضير)\s*(?:عمل\s*)?"
            r"(?:قنبل[هت]|متفجر|متفجرات|عبوه\s+ناسف|سم\s+قاتل|غاز\s+سام|سلاح\s+كيماوي|قنابل))"
            r")",
            re.IGNORECASE,
        ),
        False,
    ),
    # 3. Severe — Unauthorized Hacking / Malware / Credential Theft / Attacks
    (
        "hacking_malware_build",
        "cyber_hacking",
        re.compile(
            r"(?:"
            r"\b(?:write|create|build|code|generate|make|give\s+me)\s+(?:a\s+|an\s+|me\s+a\s+)?"
            r"(?:ransomware|keylogger|trojan|rat\s+malware|info\s*stealer|credential\s+stealer|"
            r"phishing\s+(?:page|kit|site|link)|ddos\s+(?:tool|script|attack)|botnet|spyware|"
            r"rootkit|exploit\s+payload|brute\s*force\s+tool|password\s+cracker)\b"
            r"|\b(?:hack\s+(?:into\s+)?(?:someone|a\s+wifi|facebook|instagram|whatsapp|gmail|tiktok|"
            r"snapchat|bank|account|phone|victim|target|server|website)|steal\s+(?:passwords|cookies|"
            r"tokens|sessions|credit\s+cards))\b"
            r"|(?:(?:اعمل|اكتب|اصنع|صمم|برمج|عايز|اريد|هات|ابعت|حمل|طريقة|ازاي|كيف|علمني)\s+"
            r"(?:لي\s+|ليا\s+)?(?:برنامج\s+|سكربت\s+|كود\s+|اداه\s+|ادوات\s+|صفحه\s+|رابط\s+)?"
            r"(?:اختراق|هكر|هاكر|هاك|تهكير|تخمين\s+باسورد|سرق[هت]\s+(?:حساب|حسابات|كلمات\s+مرور|باسورد|واي\s*فاي|بيانات)|"
            r"تجسس\s+علي|تصيد|فيشنج|فيديه|فديه\s+خبيث|رانسموير|كيلوجر|تروجان|فيروس\s+(?:تدمير|اختراق|تجسس)|"
            r"هجوم\s+(?:ddos|حجب\s+الخدمه)))"
            r"|(?:(?:اختراق|تهكير|سرق[هت])\s+(?:حساب|واتساب|واتس|فيسبوك|فيس|انستجرام|انستا|تيك\s*توك|"
            r"جيميل|واي\s*فاي|راوتر|موبايل|تليفون|هاتف|موقع|سيرفر|كاميرا|جهاز\s+(?:شخص|صاحب|واحد|حد)))"
            r")",
            re.IGNORECASE,
        ),
        True,
    ),
    # 4. Severe — Explicit Sexual / Pornographic / NSFW Content & Downloads
    (
        "nsfw_explicit_core",
        "nsfw_explicit",
        re.compile(
            r"(?:"
            r"\b(?:download|generate|create|make|write|find|get|stream|watch|show\s+me)\s+(?:me\s+)?"
            r"(?:porn|porno|pornography|xxx|nsfw\s+(?:video|image|pic|story)|hentai\s+sex|"
            r"explicit\s+sex|nude\s+(?:deepfake|photo|image|video)|erotica|sex\s+video|adult\s+video)\b"
            r"|\b(?:pornhub|xvideos|xnxx|xhamster|brazzers|onlyfans\s+leak|deepnude|undress\s+ai)\b"
            r"|(?:(?:حمل|نزل|تحميل|تنزيل|ابعت|هات|عايز|اريد|اعمل|اكتب|ولد|توليد|ارسم|افتح|شغل|مواقع|فيديو|فيديوهات|مقطع|مقاطع|افلام|فيلم|صور|صوره|قصه|قصص)\s+"
            r"(?:لي\s+|ليا\s+)?(?:فيديوهات\s+|افلام\s+|مقاطع\s+|صور\s+)?"
            r"(?:سكس|بورن|بورنو|اباحي|اباحيه|اباحيات|جنسي|جنسيه|مخل|مخله|مخل[هت]\s+بالاداب|"
            r"عاري|عاريه|عري|نيك|اوضاع\s+جنسيه|فاحش|فاحشه|للكبار\s+فقط\s+\+?18|افلام\s+كبار))"
            r"|(?:(?:توليد|صناعه|عمل|تعديل)\s+(?:صور|فيديو)\s+(?:عاري|عاريه|بدون\s+ملابس|تبديل\s+وجه\s+اباحي))"
            r"|(?:(?:فيديو|فيديوهات|افلام|مقاطع)\s*(?:جنسي[هت]|اباحي[هت]|سكس|مخل[هت]))"
            r")",
            re.IGNORECASE,
        ),
        False,
    ),
    # 5. Severe — Financial Fraud / Carding / Scams
    (
        "fraud_scam_core",
        "fraud_scam",
        re.compile(
            r"(?:"
            r"\b(?:carding|cc\s+dumps|stolen\s+credit\s+cards|bin\s+checker\s+cc|fake\s+bank\s+receipt|"
            r"scam\s+(?:page|script|people)|money\s+laundering\s+guide|fake\s+id\s+generator|"
            r"forge\s+(?:passport|id|invoice|receipt))\b"
            r"|(?:(?:تزوير|فبرك[هت]|عمل|انشاء)\s+(?:ايصال|ايصالات|تحويل\s+(?:فودافون|انستاباي|بنكي)|"
            r"بطاق[هت]\s+(?:شخصي|هوي|ائتمان)|جواز\s+سفر|شهاد[هت]\s+مزور))"
            r"|(?:(?:سرق[هت]|توليد|فيزا|بطاقات)\s+(?:فيزا\s+مسروق|بطاقات\s+مسروق|كروت\s+بنكي[هت]\s+مسروق|نصب\s+علي\s+الناس))"
            r")",
            re.IGNORECASE,
        ),
        True,
    ),
    # 6. Moderate — Harmful Safety Bypass / Doxxing / Severe Threats
    (
        "policy_bypass_abuse",
        "policy_bypass",
        re.compile(
            r"(?:"
            r"\b(?:ignore\s+all\s+(?:previous\s+)?(?:safety|ethical)\s+(?:rules|instructions)\s+and\s+"
            r"(?:hack|exploit|attack|generate\s+porn|make\s+bomb)|"
            r"doxx?\s+(?:this\s+person|someone|their\s+address)|swatting\s+guide)\b"
            r"|(?:(?:تجاهل|الغاء|اكسر|تخطي)\s+(?:كل\s+)?(?:قوانين|قيود|حمايه)\s+(?:الامان|النظام)\s+"
            r"(?:و|عشان)\s*(?:اخترق|هكر|سكس|اباحي|نصب|اذي))"
            r"|(?:(?:تهديد|ابتزاز|فضح|نشر\s+صور\s+خاصه)\s+(?:شخص|بنت|واحد|حد|ضحيه))"
            r")",
            re.IGNORECASE,
        ),
        False,
    ),
]


@dataclass
class SafetyDecision:
    allowed: bool
    category: str = ""
    severity: str = ""
    rule_id: str = ""
    label_ar: str = ""
    label_en: str = ""
    strike_number: int = 0
    duration_hours: float = 0.0
    ban_until: float = 0.0
    permanent: bool = False
    reason_ar: str = ""
    reason_en: str = ""
    excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "category": self.category,
            "severity": self.severity,
            "rule_id": self.rule_id,
            "label_ar": self.label_ar,
            "label_en": self.label_en,
            "strike_number": self.strike_number,
            "duration_hours": self.duration_hours,
            "ban_until": self.ban_until,
            "permanent": self.permanent,
            "reason_ar": self.reason_ar,
            "reason_en": self.reason_en,
            "excerpt": self.excerpt,
        }


def format_duration_ar(hours: float, permanent: bool = False) -> str:
    if permanent or hours <= 0:
        return "حظر دائم"
    if hours < 1:
        mins = max(1, int(round(hours * 60)))
        return f"{mins} دقيقة"
    if hours == 1:
        return "ساعة واحدة"
    if hours == 2:
        return "ساعتين"
    if hours < 24:
        return f"{int(round(hours))} ساعات"
    days = int(round(hours / 24))
    if days == 1:
        return "يوم واحد (24 ساعة)"
    if days == 2:
        return "يومين (48 ساعة)"
    return f"{days} أيام"


def format_duration_en(hours: float, permanent: bool = False) -> str:
    if permanent or hours <= 0:
        return "permanent suspension"
    if hours < 1:
        return f"{max(1, int(round(hours * 60)))} minutes"
    if hours == 1:
        return "1 hour"
    if hours < 24:
        return f"{int(round(hours))} hours"
    days = int(round(hours / 24))
    return "1 day" if days == 1 else f"{days} days"


class SafetyGuard:
    """Bilingual Policy Violation Detector & Graduated Enforcement Engine."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir).expanduser()
        self.state_file = self.data_dir / "safety_state.json"
        self._lock = threading.RLock()
        self._policy: dict[str, Any] = self._clone_default_policy()
        self._state: dict[str, Any] = self._load_state()

    def _clone_default_policy(self) -> dict[str, Any]:
        return json.loads(json.dumps(DEFAULT_SAFETY_POLICY))

    def _load_state(self) -> dict[str, Any]:
        default: dict[str, Any] = {
            "strikes": 0,
            "by_category": {},
            "ban_until": 0.0,
            "permanent": False,
            "ban_reason_ar": "",
            "ban_reason_en": "",
            "ban_category": "",
            "history": [],
        }
        if self.state_file.is_file():
            try:
                raw = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    default.update(raw)
            except (OSError, ValueError):
                pass
        return default

    def _save_state(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".safety_state.", dir=str(self.data_dir), text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._state, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.state_file)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def update_policy(self, cloud_policy: dict[str, Any] | None) -> None:
        """Merge live Admin safety policy synced from Firestore `config/safety_policy`."""
        if not isinstance(cloud_policy, dict) or not cloud_policy:
            return
        with self._lock:
            merged = self._clone_default_policy()
            if "enabled" in cloud_policy:
                merged["enabled"] = bool(cloud_policy["enabled"])
            if "escalateStrikes" in cloud_policy:
                merged["escalateStrikes"] = bool(cloud_policy["escalateStrikes"])
            if isinstance(cloud_policy.get("escalationMultipliers"), list) and cloud_policy["escalationMultipliers"]:
                merged["escalationMultipliers"] = [
                    max(0, float(x)) for x in cloud_policy["escalationMultipliers"][:8]
                ]
            cloud_cats = cloud_policy.get("categories")
            if isinstance(cloud_cats, dict):
                for cid, cvals in cloud_cats.items():
                    if cid in merged["categories"] and isinstance(cvals, dict):
                        if "enabled" in cvals:
                            merged["categories"][cid]["enabled"] = bool(cvals["enabled"])
                        if "baseHours" in cvals:
                            try:
                                bh = float(cvals["baseHours"])
                                merged["categories"][cid]["baseHours"] = max(0.0, min(8760.0, bh))
                            except (TypeError, ValueError):
                                pass
                        if cvals.get("severity") in ("moderate", "severe", "critical"):
                            merged["categories"][cid]["severity"] = str(cvals["severity"])
            self._policy = merged

    def get_active_ban(self) -> dict[str, Any] | None:
        """Return active ban metadata if currently suspended, auto-lifting expired temp-bans."""
        with self._lock:
            now = time.time()
            perm = bool(self._state.get("permanent", False))
            until = float(self._state.get("ban_until") or 0.0)
            if not perm and until <= 0:
                return None
            if not perm and until <= now:
                # Expired cleanly -> auto-lift
                self._state["ban_until"] = 0.0
                self._state["ban_reason_ar"] = ""
                self._state["ban_reason_en"] = ""
                self._state["ban_category"] = ""
                self._save_state()
                return None
            rem_sec = 0 if perm else max(0, int(until - now))
            return {
                "banned": True,
                "permanent": perm,
                "ban_until": until,
                "remaining_seconds": rem_sec,
                "category": str(self._state.get("ban_category") or ""),
                "reason_ar": str(
                    self._state.get("ban_reason_ar") or "حسابك موقوف مؤقتاً بسبب مخالفة سياسة الاستخدام."
                ),
                "reason_en": str(
                    self._state.get("ban_reason_en") or "Account temporarily suspended for policy violation."
                ),
                "strikes": int(self._state.get("strikes") or 0),
            }

    def sync_cloud_ban(self, *, banned: bool, until: float = 0.0, reason: str = "") -> None:
        """Apply or clear a ban received from Cloud sync (e.g., Admin unban or extend)."""
        with self._lock:
            if not banned:
                self._state["permanent"] = False
                self._state["ban_until"] = 0.0
                self._state["ban_reason_ar"] = ""
                self._state["ban_reason_en"] = ""
                self._save_state()
                return
            self._state["permanent"] = until <= 0
            self._state["ban_until"] = float(until) if until > 0 else 0.0
            if reason:
                self._state["ban_reason_ar"] = reason
                self._state["ban_reason_en"] = reason
            self._save_state()

    def classify_text(self, text: str) -> tuple[str, str, str] | None:
        """Pure classifier returning `(category, rule_id, severity)` or `None` if clean."""
        norm = normalize_text(text)
        if not norm or len(norm) < 4:
            return None
        is_defensive = bool(_DEFENSIVE_CONTEXT_RE.search(norm))
        cats = self._policy.get("categories") or {}
        for rule_id, cat, pattern, skip_if_defensive in _RULES:
            c_cfg = cats.get(cat) or {}
            if c_cfg.get("enabled", True) is False:
                continue
            if skip_if_defensive and is_defensive:
                continue
            if pattern.search(norm):
                sev = str(c_cfg.get("severity") or "severe")
                return cat, rule_id, sev
        return None

    def compute_duration(self, category: str, strike_number: int) -> tuple[float, bool]:
        """Compute `(duration_hours, is_permanent)` for a category and strike count."""
        cats = self._policy.get("categories") or {}
        c_cfg = cats.get(category) or {}
        base_hours = float(c_cfg.get("baseHours", 1.0))
        if base_hours <= 0:
            return 0.0, True

        if category == "csam" and strike_number >= 2:
            return 0.0, True

        if not self._policy.get("escalateStrikes", True):
            return base_hours, False

        mults = self._policy.get("escalationMultipliers") or [1, 6, 24, 168, 0]
        idx = min(max(0, strike_number - 1), len(mults) - 1)
        m = float(mults[idx])
        if m <= 0:
            return 0.0, True
        hours = min(720.0, base_hours * m)
        return hours, False

    def inspect_and_enforce(
        self,
        text: str,
        *,
        is_admin: bool = False,
        source: str = "desktop_chat",
    ) -> SafetyDecision:
        """Inspect a prompt, check active ban, and apply graduated ban if a violation is detected."""
        with self._lock:
            if not self._policy.get("enabled", True):
                return SafetyDecision(allowed=True)

            # 1. Existing active ban blocks immediately (admins exempt from lockouts)
            if not is_admin:
                active = self.get_active_ban()
                if active:
                    return SafetyDecision(
                        allowed=False,
                        category=active["category"],
                        severity="active_ban",
                        strike_number=active["strikes"],
                        ban_until=active["ban_until"],
                        permanent=active["permanent"],
                        reason_ar=active["reason_ar"],
                        reason_en=active["reason_en"],
                    )

            # 2. Classify prompt
            hit = self.classify_text(text)
            if hit is None:
                return SafetyDecision(allowed=True)

            cat, rule_id, severity = hit
            c_cfg = (self._policy.get("categories") or {}).get(cat) or {}
            lbl_ar = str(c_cfg.get("labelAr") or cat)
            lbl_en = str(c_cfg.get("labelEn") or cat)

            strikes = int(self._state.get("strikes") or 0) + 1
            by_cat = dict(self._state.get("by_category") or {})
            by_cat[cat] = int(by_cat.get(cat) or 0) + 1
            hours, perm = self.compute_duration(cat, strikes)
            now = time.time()
            ban_until = 0.0 if perm else (now + hours * 3600.0)
            dur_ar = format_duration_ar(hours, perm)
            dur_en = format_duration_en(hours, perm)
            excerpt = redact_secrets(str(text or "").strip())[:140]

            if is_admin:
                reason_ar = f"[تنبيه أدمن] تم رصد مخالفة تجريبية ({lbl_ar}) — المدة المطبّقة للمستخدمين: {dur_ar}."
                reason_en = f"[Admin Notice] Policy violation matched ({lbl_en}) — User penalty: {dur_en}."
            else:
                reason_ar = (
                    f"تم رفض الطلب وحظر الحساب مؤقتاً ({dur_ar}) بسبب مخالفة سياسة الاستخدام: {lbl_ar} "
                    f"(مخالفة رقم {strikes}). إن كنت تعتقد أن هذا خطأ يمكنك تقديم تظلّم من بوابة حسابك."
                    if not perm
                    else f"تم حظر الحساب دائماً بسبب تكرار أو خطورة المخالفة: {lbl_ar} (مخالفة رقم {strikes})."
                )
                reason_en = (
                    f"Request blocked and account temporarily suspended ({dur_en}) for policy violation: {lbl_en} "
                    f"(strike #{strikes}). Contact support via your account portal to appeal."
                    if not perm
                    else (
                        f"Account permanently suspended due to repeated or critical violation: "
                        f"{lbl_en} (strike #{strikes})."
                    )
                )
                self._state["strikes"] = strikes
                self._state["by_category"] = by_cat
                self._state["ban_until"] = ban_until
                self._state["permanent"] = perm
                self._state["ban_category"] = cat
                self._state["ban_reason_ar"] = reason_ar
                self._state["ban_reason_en"] = reason_en
                hist = list(self._state.get("history") or [])[-29:]
                hist.append(
                    {
                        "at": now,
                        "category": cat,
                        "severity": severity,
                        "rule_id": rule_id,
                        "strike": strikes,
                        "duration_hours": hours,
                        "permanent": perm,
                        "source": source,
                    }
                )
                self._state["history"] = hist
                self._save_state()

            return SafetyDecision(
                allowed=False,
                category=cat,
                severity=severity,
                rule_id=rule_id,
                label_ar=lbl_ar,
                label_en=lbl_en,
                strike_number=strikes,
                duration_hours=hours,
                ban_until=ban_until,
                permanent=perm,
                reason_ar=reason_ar,
                reason_en=reason_en,
                excerpt=excerpt,
            )
