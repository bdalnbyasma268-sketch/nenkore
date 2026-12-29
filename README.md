<div align="center">

<img src="docs/assets/hero-banner.svg" alt="NenKore — Multi-Agent AI Command Studio" width="100%">

<br><br>

<img src="docs/assets/nenkore-icon.png" alt="NenKore App Icon" width="96" height="96">

# **NenKore**
### **مركز قيادة فرق الذكاء الاصطناعي · Open-Core Multi-Agent AI Command Studio**

[![Cross-Platform CI](https://github.com/bdalnbyasma268-sketch/nenkore/actions/workflows/ci.yml/badge.svg)](https://github.com/bdalnbyasma268-sketch/nenkore/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/bdalnbyasma268-sketch/nenkore?color=38bdf8&style=flat-square)](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-8b5cf6?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-10b981?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Platforms](https://img.shields.io/badge/OS-Linux%20%7C%20Windows%20%7C%20macOS-0f172a?style=flat-square)](#تحميل-وتثبيت-الإصدارات--downloads--installation)

**مصمّم ومطوّر بالكامل بواسطة:**

<img src="docs/assets/author-banner.svg" alt="يوسف التوني — Yusef Altony" width="92%">

<h1><strong>يوسف التوني &nbsp;·&nbsp; Yusef Altony</strong></h1>

---

[✨ المميزات](#-المميزات-الرئيسية--key-features) •
[🧰 الأدوات المطلوبة](#-الأدوات-الأساسية-المطلوبة-على-الجهاز--prerequisites) •
[📦 التحميل والتثبيت (Linux / Windows / macOS)](#-تحميل-وتثبيت-الإصدارات--downloads--installation) •
[🖼️ صور البرنامج](#️-صور-من-داخل-البرنامج--screenshots) •
[🏗️ المعمارية](#️-المعمارية--architecture) •
[🛡️ الأمان](#️-الأمان-والخصوصية--security--privacy)

</div>

---

## 🚀 ما هو NenKore؟ · What is NenKore?

**NenKore** هو تطبيق سطح مكتب مفتوح المصدر (**Open-Core · MIT**) بواجهة ويب عصرية داكنة (**Obsidian Studio**) مبني على `Python + aiohttp + WebSockets` لإدارة وتشغيل فرق الذكاء الاصطناعي المحلية متعددة الحسابات من شاشة واحدة فائقة السرعة.

**NenKore** is an open-source, local-first desktop AI command studio built on Python (`aiohttp` + WebSockets) and a modern Obsidian-dark HTML/CSS/JS interface. It unifies multi-profile Chrome AI onboarding, real multi-account quota tracking, sequential/parallel worker orchestration, voice transcription, file attachments, and a local LAN mobile companion — with **zero cloud lock-in and zero hardcoded credentials**.

---

## ✨ المميزات الرئيسية · Key Features

| الميزة · Feature | الوصف · Description |
|---|---|
| ⚡ **محرك محادثة فائق السرعة** | جلسات محلية مُسخّنة مسبقاً (`stream-json`) بدون انتظار التشغيل البارد، مع عرض Markdown كامل وتلوين الأكواد وزر نسخ فوري. |
| 👥 **إدارة فرق ووكلاء متعددة** | تشغيل متسلسل (`1x`) أو متوازي تكيّفي (`Adaptive`) مع ذاكرة مستمرة للوكلاء (`Worker Memory`) وعزل اختياري بـ `Git Worktree`. |
| 🌐 **اكتشاف تلقائي لحسابات Chrome** | قراءة `Local State` في جوجل كروم وربط الحسابات بتوثيق موجّه وعرض حالة كل حساب (`Active`, `Needs Verification`, `Unlinked`). |
| 📊 **كوتا حقيقية واستهلاك توكن فعلي** | عرض النسبة المتبقية الرسمية لحسابات **Gemini** و**Claude** مع حساب إجمالي السعة عبر كل الحسابات وقياس التوكن الفعلي بدون أرقام وهمية. |
| 🧠 **تحكم دقيق بالـ Model و Thinking Level** | تصفية ديناميكية للنماذج المفتوحة لكل حساب فقط مع اختيار مستوى التفكير (`Low`, `Medium`, `High`, `XHigh`) وحفظ ذرّي آمن. |
| 🎙️ **تسجيل صوتي ورفع ملفات** | إملاء صوتي سريع عبر `faster-whisper` (اختياري) ورفع صور وملفات مباشرةً إلى المحادثة. |
| 🩺 **فاحص الأدوات الذكي (Smart Dependency Doctor)** | يفحص تلقائياً الأدوات المثبّتة والناقصة وإصداراتها (`Python`, `Chrome`, `agy`, `Git`, `FFmpeg`, `cloudflared`) ويُظهر **رسالة موافقة صريحة** قبل تثبيت أو ترقية أي إصدار متوافق. |
| 📱 **تحكم محلي من الموبايل (LAN Companion)** | تشغيل اختياري على نفس شبكة الواي فاي مع كود QR وحماية كلمة مرور مشفّرة بـ `scrypt` (النسخة المفتوحة تعمل محلياً بالكامل بدون أي دومين خارجي). |
| 🛡️ **حماية ذكية مدمجة (Trust & Safety)** | محرك تصنيف ثنائي اللغة (عربي/إنجليزي) قابل للتخصيص لحماية الجلسات المحلية مع استثناء ذكي للسياق الدفاعي والتعليمي. |
| 🌍 **دعم كامل للعربية والإنجليزية (RTL/LTR)** | تبديل فوري بين العربية والإنجليزية وبين الوضع الداكن والفاتح مع دعم `dir="auto"` في جميع الرسائل. |

---

## 🧰 الأدوات الأساسية المطلوبة على الجهاز · Prerequisites

قبل تثبيت **NenKore**، تأكد من توفر الأدوات الأساسية التالية على جهازك:

| الأداة · Tool | الحالة | الفائدة · Purpose | رابط / أمر التثبيت |
|---|---|---|---|
| **Python 3.10+** | **إلزامي (Required)** | تشغيل المحرك الخلفي (`aiohttp`, `websockets`, SQLite WAL) | [python.org/downloads](https://www.python.org/downloads/) |
| **Google Chrome / Chromium** | **إلزامي (Required)** | فتح واجهة التطبيق بوضع نافذة سطح مكتب مستقلة (`--app`) + اكتشاف الحسابات | [google.com/chrome](https://www.google.com/chrome/) |
| **Antigravity CLI (`agy`)** | **موصى به (Recommended)** | تشغيل جلسات الذكاء الاصطناعي والوكلاء وجلب الكوتا الرسمية | ثبّت `agy` وأضفه إلى `PATH` |
| **Git** | اختياري (Optional) | ميزة عزل مهام الوكلاء في `Git Worktree` ومراجعة الـ Diff | [git-scm.com](https://git-scm.com/downloads) |
| **FFmpeg** | اختياري (Optional) | تحويل الصوت عند استخدام ميزة الإملاء الصوتي (`faster-whisper`) | `sudo apt install ffmpeg` / `winget install Gyan.FFmpeg` / `brew install ffmpeg` |

<details>
<summary><b>📋 أوامر تجهيز الأدوات الأساسية بسرعة حسب نظام التشغيل (اضغط للفتح)</b></summary>

#### 🐧 Linux (Ubuntu / Debian / Mint / Zorin)
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip curl git ffmpeg
```

#### 🪟 Windows (Windows 10 / 11 PowerShell)
```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Google.Chrome
winget install -e --id Git.Git
```
> ⚠️ عند تثبيت Python على ويندوز، تأكد من تفعيل خيار **Add Python to PATH**.

#### 🍎 macOS (Homebrew)
```bash
brew install python@3.12 git ffmpeg
brew install --cask google-chrome
```

</details>

---

## 📦 تحميل وتثبيت الإصدارات · Downloads & Installation

جميع حزم التثبيت المباشرة (بنقرة ماوس واحدة **Next → Next → Finish**) وحزم الأنظمة الثلاثة متوفرة رسمياً في صفحة **[GitHub Releases](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest)** مع بصمات **`SHA256SUMS.txt`**:

| نظام التشغيل · OS | التثبيت بنقرة واحدة (الأفضل · One-Click GUI) | البديل / سطر الأوامر · CLI / Universal |
|---|---|---|
| **🪟 Windows** *(10 / 11 64-bit)* | **[`NenKore-Setup-v2.7.0-win64.exe`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-Setup-v2.7.0-win64.exe)** *(معالج تثبيت عربي/إنجليزي · Python 3.12 مدمج · Next → Next → Finish)* | `irm https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install.ps1 \| iex` |
| **🐧 Linux** *(Ubuntu, Debian, Mint, Zorin)* | **[`nenkore_2.7.0_amd64.deb`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/nenkore_2.7.0_amd64.deb)** *(دبل-كليك ← Install ← أيقونة تلقائية على سطح المكتب)* | **[`NenKore-2.7.0-x86_64.AppImage`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-2.7.0-x86_64.AppImage)** *(لكل توزيعات لينكس: Fedora / Arch / Manjaro)* |
| **🍎 macOS** *(Apple Silicon & Intel)* | **[`NenKore-2.7.0-macOS.app.zip`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-2.7.0-macOS.app.zip)** / **[`.pkg`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-2.7.0-macOS.pkg)** / **[`.dmg`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-2.7.0-macOS.dmg)** | `curl -fsSL https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install-mac.sh \| bash` |
| **📱 Android** *(5.0 → 15/16+ Universal)* | **[`NenKore-Mobile-v1.0.0.apk`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/NenKore-Mobile-v1.0.0.apk)** *(اتصال مباشر بالكمبيوتر عبر الشبكة المحلية / LAN IP — Open-Core)* | كود المصدر داخل `mobile/android/` |
| **🔐 بصمات التحقق** | **[`SHA256SUMS.txt`](https://github.com/bdalnbyasma268-sketch/nenkore/releases/latest/download/SHA256SUMS.txt)** | تحقق تلقائي مدمج داخل السكربتات |

> 🩺 **فاحص الأدوات الذكي (Smart Dependency Doctor):** بعد التثبيت أو في أي وقت عبر زر **«فحص الأدوات»** داخل البرنامج (أو الأمر `nenkore --doctor --interactive`)، يفحص البرنامج تلقائياً جهازك، ويحدد الأدوات المثبّتة والناقصة، وإذا وجد أداة مثبّتة بإصدار قديم غير متوافق يعرض لك **رسالة موافقة واضحة** قبل ترقيتها إلى أفضل إصدار متوافق.

---

### 🐧 التثبيت على لينكس (Linux)
يقوم السكربت بالتحميل من GitHub Releases، فحص بصمة `SHA-256`، إعداد بيئة Python معزولة، وإنشاء أمر `nenkore` وأيقونة على سطح المكتب:
```bash
curl -fsSL https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install.sh | bash
```
وللتشغيل بعد التثبيت:
```bash
nenkore
```

### 🪟 التثبيت على ويندوز (Windows 10 / 11)
افتح **PowerShell** (بدون الحاجة لصلاحيات أدمن) والصق الأمر التالي لإنشاء اختصار **NenKore** على سطح المكتب وقائمة ابدأ تلقائياً:
```powershell
irm https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install.ps1 | iex
```

### 🍎 التثبيت على ماك (macOS · Apple Silicon & Intel)
افتح **Terminal** والصق الأمر التالي لتثبيت **`~/Applications/NenKore.app`** وأمر `nenkore`:
```bash
curl -fsSL https://raw.githubusercontent.com/bdalnbyasma268-sketch/nenkore/main/install-mac.sh | bash
```

### 💻 التثبيت اليدوي من الكود المصدري (Developer / Source Install)
```bash
git clone https://github.com/bdalnbyasma268-sketch/nenkore.git
cd nenkore
python3 -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -e .
nenkore
```

> 💡 **اختياري لدعم الإملاء الصوتي المحلي:** `pip install -e ".[voice]"`

---

## 🖼️ صور من داخل البرنامج · Screenshots

<div align="center">

### 🏠 الواجهة الرئيسية وقيادة الفرق · Studio Home & Multi-Account Overview
<img src="docs/assets/studio-home.png" alt="NenKore Studio Home" width="96%">

<br><br>

### 🧠 النماذج والكوتا الحقيقية · Models, Thinking Levels & Multi-Account Quotas
<img src="docs/assets/studio-models.png" alt="NenKore Models and Quotas" width="96%">

</div>

---

## 🏗️ المعمارية · Architecture

```mermaid
flowchart LR
    UI["Obsidian Web Desktop UI<br/>(Chrome --app / Browser)"] <-->|REST + WebSocket<br/>127.0.0.1 + Session Token| SRV["aiohttp Local Server<br/>(server.py)"]
    SRV --> POOL["Persistent Session Pool<br/>(session_pool.py)"]
    SRV --> QUEUE["Sequential / Parallel<br/>Worker Queue + Worktrees"]
    SRV --> ACC["Chrome Discovery &<br/>Quota Scanner (accounts.py)"]
    SRV --> TOK["SQLite WAL History &<br/>Measured Token Tracker"]
    SRV --> BUS["Structured Team Event Bus<br/>(chat_bus.py)"]
    SRV --> SAFE["Bilingual SafetyGuard<br/>(safety_guard.py)"]
    SRV --> LAN["Opt-in LAN Companion<br/>(QR + scrypt auth)"]
```

---

## 🛡️ الأمان والخصوصية · Security & Privacy

- **محلي 100% (`Local-First`):** الخادم يرتبط حصرياً بـ `127.0.0.1` مع رمز جلسة عشوائي لكل تشغيل وتحقق صارم من `Origin / Host`.
- **صفر كشف للأسرار:** يتم تنقيح أي توكنات OAuth (`ya29.*`, `1//*`) أو مفاتيح API تلقائياً من السجلات والمحادثات والتقارير.
- **صفر `shell=True`:** جميع الأوامر الفرعية تعمل بمصفوفات معاملات آمنة (`subprocess` argument lists).
- **أذونات ملفات صارمة:** ملفات الإعدادات الحساسة تُحفظ بأذونات `0600` (للمالك فقط).
- **نسخة Open-Core نظيفة:** خالية تماماً من أي دومينات خارجية أو بوابات دفع أو مفاتيح سحابية.

---

## 🧪 تشغيل الاختبارات محلياً · Running Tests

```bash
ruff check .
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

يتم اختبار كل تحديث تلقائياً عبر **GitHub Actions** على **3 أنظمة حقيقية**: `ubuntu-latest` و`windows-latest` و`macos-latest`.

---

## 👤 المطور · Creator

<div align="center">

<img src="docs/assets/author-banner.svg" alt="يوسف التوني — Yusef Altony" width="88%">

# **يوسف التوني · Yusef Altony**

**Creator, Principal Architect & Lead Engineer of NenKore**

</div>

---

## 📄 الرخصة · License

هذا المشروع مرخّص بموجب رخصة **[MIT License](LICENSE)** — Copyright © 2026 **Yusef Altony (يوسف التوني)**.

> *Disclaimer: NenKore is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Google LLC or Anthropic.*
