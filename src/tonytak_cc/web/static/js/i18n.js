/* tonytak Control Center — Complete Bilingual i18n Engine (English LTR / Arabic RTL)
 * Translates ALL views, cards, settings panels, aux tabs, topbar pills, modals,
 * placeholders, and dynamic patterns while strictly preserving user chat prose,
 * code blocks, file paths, emails, and model identifiers.
 * Exports: window.TCC.i18n = { t, translateText, getLang, setLang, toggleLang, applyDom }
 */
(function () {
  "use strict";

  const TCC = (window.TCC = window.TCC || {});

  const DICT = {
    en: {
      "nav.home": "Home",
      "nav.chat": "Chat",
      "nav.team": "Team Feed",
      "nav.models": "Models & Usage",
      "nav.accounts": "Accounts",
      "nav.login": "Chrome Sign-In",
      "nav.remote": "Remote Control",
      "nav.doctor": "System Doctor",
      "nav.profile": "Profile",
      "nav.settings": "Settings",
      "sidebar.new_chat": "New Conversation",
      "sidebar.search": "Search everything…",
      "sidebar.squads": "Squads",
      "sidebar.history": "History",
      "aux.agents": "Agents",
      "aux.tasks": "Tasks",
      "aux.quota": "Quota",
      "aux.files": "Files",
      "aux.team": "Team",
      "chat.workspace": "Workspace",
      "chat.choose_folder": "Choose Folder",
      "chat.export_md": "Export MD",
      "chat.export_html": "Export HTML",
      "chat.auto_account": "Auto (Best Quota)",
      "chat.attach": "Attach image or file",
      "chat.voice": "Voice input",
      "chat.edit": "Edit",
      "chat.regenerate": "Regenerate",
      "chat.branch": "Branch",
      "chat.copy": "Copy",
      "search.title": "Global Search",
      "search.placeholder": "Search conversations, messages, team feed & memories…",
      "search.empty": "Type a keyword to search across all chats, team messages, and worker memories.",
      "search.no_results": "No matching results found.",
      "workspace.title": "Select Project Workspace",
      "workspace.use_dir": "Use This Folder",
      "diff.title": "Git Worktree Diff",
      "diff.merge": "Merge to Branch",
      "diff.discard": "Discard Worktree",
      "settings.models": "Models & Usage",
      "settings.accounts": "Accounts & Onboarding",
      "settings.permissions": "Permissions & Paths",
      "settings.automations": "Automations & Playbooks",
      "settings.mcp": "MCP Servers & Rules",
      "settings.appearance": "Appearance & Language",
      "lang.button": "عربي",
    },
    ar: {
      "nav.home": "الرئيسية",
      "nav.chat": "المحادثة",
      "nav.team": "غرفة الفريق",
      "nav.models": "النماذج والكوتا",
      "nav.accounts": "الحسابات",
      "nav.login": "دخول كروم",
      "nav.remote": "التحكم عن بُعد",
      "nav.doctor": "فحص الأدوات",
      "nav.profile": "الملف الشخصي",
      "nav.settings": "الإعدادات",
      "sidebar.new_chat": "محادثة جديدة",
      "sidebar.search": "ابحث في كل شيء…",
      "sidebar.squads": "الفرق",
      "sidebar.history": "السجل",
      "aux.agents": "الوكلاء",
      "aux.tasks": "المهام",
      "aux.quota": "الكوتا",
      "aux.files": "الملفات",
      "aux.team": "الفريق",
      "chat.workspace": "مجلد المشروع",
      "chat.choose_folder": "اختيار مجلد",
      "chat.export_md": "تصدير MD",
      "chat.export_html": "تصدير HTML",
      "chat.auto_account": "تلقائي (أعلى كوتا)",
      "chat.attach": "إرفاق صورة أو ملف",
      "chat.voice": "إدخال صوتي",
      "chat.edit": "تعديل",
      "chat.regenerate": "إعادة التوليد",
      "chat.branch": "تفريع",
      "chat.copy": "نسخ",
      "search.title": "البحث الشامل",
      "search.placeholder": "ابحث في المحادثات، الرسائل، الفريق، وذاكرة الوكلاء…",
      "search.empty": "اكتب كلمة للبحث داخل جميع المحادثات والرسائل وذاكرة الوكلاء.",
      "search.no_results": "لا توجد نتائج مطابقة.",
      "workspace.title": "اختيار مجلد المشروع",
      "workspace.use_dir": "استخدام هذا المجلد",
      "diff.title": "مراجعة تعديلات Git Worktree",
      "diff.merge": "دمج في الفرع الرئيسي",
      "diff.discard": "تجاهل وحذف الفرع",
      "settings.models": "النماذج والاستهلاك",
      "settings.accounts": "الحسابات والربط",
      "settings.permissions": "الصلاحيات والمسارات",
      "settings.automations": "الأتمتة والقوالب",
      "settings.mcp": "سيرفرات MCP والقواعد",
      "settings.appearance": "المظهر واللغة",
      "lang.button": "EN",
    },
  };

  /* Comprehensive exact phrase map (English UI string -> natural Arabic) */
  const PHRASES_AR = {
    /* Topbar, Routes & Common */
    "Welcome": "مرحباً بك",
    "NenKore · Multi-Agent AI Command Studio": "نينكور · مركز قيادة الذكاء الاصطناعي والفرق",
    "NenKore · Open-Source Multi-Agent Workspace": "نينكور · مساحة عمل ذكاء اصطناعي متعددة الوكلاء",
    "NenKore": "NenKore",
    "System Doctor": "فحص الأدوات",
    "Smart dependency & version compatibility checker": "فاحص الأدوات الذكي والتوافق التلقائي للإصدارات",
    "Account info, Plans (Free / Plus / Pro), Coupons & Linked PCs": "بيانات الحساب، الباقات (مجاني / بلس / برو)، الكوبونات والأجهزة",
    "New Conversation": "محادثة جديدة",
    "Conversations": "المحادثات",
    "Agentic desktop workspace": "مساحة عمل ذكية لسطح المكتب",
    "Team Feed": "غرفة الفريق",
    "Structured SQLite WAL team bus": "ناقل رسائل الفريق المنظم (SQLite WAL)",
    "Models & Usage": "النماذج والاستهلاك",
    "Official % quotas, measured tokens & model matrix": "الكوتا الرسمية واستهلاك التوكن الحقيقي ومصفوفة النماذج",
    "Accounts & Onboarding": "الحسابات والربط",
    "Google verification, Chrome discovery & role linking": "تحقق جوجل، اكتشاف ملفات كروم، وربط الأدوار",
    "Google Chrome Sign-In": "تسجيل الدخول عبر جوجل كروم",
    "Connect & verify Google accounts via local Chrome profiles": "ربط وتوثيق حسابات جوجل عبر ملفات كروم المحلية",
    "Remote Control": "التحكم عن بُعد",
    "Phone PWA, Cloudflare tunnel, Live Screen & Admin Portal": "واجهة الموبايل، رابط Cloudflare، الشاشة المباشرة ولوحة الأدمن",
    "Profile": "الملف الشخصي",
    "Account info, Subscription Plan, Coupons & Linked PCs": "بيانات الحساب، الباقة، الكوبونات والأجهزة المربوطة",
    "Start or manage phone Remote Control (QR + tunnel)": "تشغيل أو إدارة التحكم عن بُعد من الموبايل (QR + رابط)",
    "Shortcut for /remote-control": "اختصار لأمر /remote-control",
    "Open your Account Profile & Plan": "فتح صفحة الملف الشخصي والباقة",
    "Settings": "الإعدادات",
    "Workspace paths, MCP bridge & appearance": "مسارات العمل، جسر MCP، والمظهر واللغة",
    "Squads": "الفرق",
    "SQUADS": "الفرق",
    "History": "السجل",
    "No conversations yet": "لا توجد محادثات بعد",
    "No conversations yet.": "لا توجد محادثات بعد",
    "Search everything…": "ابحث في كل شيء…",
    "Search conversations…": "ابحث في المحادثات…",
    "Squad 1": "الفريق 1",
    "Squad 2": "الفريق 2",
    "Squad 3": "الفريق 3",
    "Supreme": "القائد",
    "idle": "خامل",
    "Xhigh": "فائق",
    "Rescan": "إعادة الفحص",
    "Link & Sign In with Chrome": "ربط وتسجيل الدخول بكروم",
    "Remove / Delete": "إزالة / حذف",
    "Monitor multi-account auth state, verify Google sessions in Chrome, discover local Chrome profiles, and add or safely remove squad roles.":
      "راقب حالة الحسابات ووثّق جلسات جوجل في كروم واكتشف ملفات كروم المحلية وأضف أو أزل أدوار الفريق بأمان.",
    "Live provider remaining/used quotas across all accounts, real measured tokens from all Antigravity profile logs, and per-role model assignments":
      "الكوتا الحية المتبقية والمستخدمة لكل الحسابات، واستهلاك التوكن الحقيقي من السجلات، وتعيين النماذج لكل دور.",
    "Live provider remaining/used quotas across all accounts, real measured tokens from all Antigravity profile logs, and per-role model assignments.":
      "الكوتا الحية المتبقية والمستخدمة لكل الحسابات، واستهلاك التوكن الحقيقي من السجلات، وتعيين النماذج لكل دور.",
    "[ready] Redacted live onboarding & refresh console. OAuth tokens and secrets are stripped automatically.":
      "[جاهز] سجل تسجيل الدخول والتحديث المباشر (تُزال جميع التوكنات والأسرار تلقائياً).",
    "All Squads": "كل الفرق",
    "Squad 1 · Arch & Docs": "الفريق 1 · الهندسة والتوثيق",
    "Squad 2 · Engineering": "الفريق 2 · البرمجة والبناء",
    "Squad 3 · Media & QA": "الفريق 3 · الوسائط والجودة",
    "Squad 1: Architecture & Docs": "الفريق 1: الهندسة والتوثيق",
    "Squad 2: Engineering & Build": "الفريق 2: البرمجة والبناء",
    "Squad 3: Media & QA": "الفريق 3: الوسائط والجودة",
    "Supreme Commander": "القائد الأعلى",
    "No conversations yet": "لا توجد محادثات بعد",
    "Today": "اليوم",
    "Yesterday": "أمس",
    "Earlier": "سابقاً",
    "Pinned": "المثبتة",
    "Idle": "خامل",
    "Engine": "المحرك",
    "Engine Idle": "المحرك خامل",
    "Warming…": "جارٍ التسخين…",
    "⚡ Fast Ready": "⚡ المحرك جاهز",
    "Quota": "الكوتا",
    "Quota —": "الكوتا —",
    "CPU —": "المعالج —",
    "Reload": "تحديث",
    "Refresh": "تحديث",
    "Refresh All": "تحديث الكل",
    "Refresh Live Quotas": "تحديث الكوتا الحية",
    "Cancel": "إلغاء",
    "Close": "إغلاق",
    "Save": "حفظ",
    "Save All": "حفظ الكل",
    "Save Settings": "حفظ الإعدادات",
    "Save Changes": "حفظ التغييرات",
    "Revert": "تراجع",
    "Delete": "حذف",
    "Remove": "إزالة",
    "Rename": "إعادة تسمية",
    "Edit": "تعديل",
    "Copy": "نسخ",
    "Reply": "رد",
    "Send": "إرسال",
    "Clear": "مسح",
    "Dismiss": "إخفاء",
    "Browse": "استعراض",
    "Go": "انتقال",
    "Active": "نشط",
    "On": "مفعّل",
    "Off": "متوقف",
    "Yes": "نعم",
    "No": "لا",
    "All": "الكل",
    "None": "لا يوجد",
    "Loading…": "جارٍ التحميل…",
    "Searching…": "جارٍ البحث…",
    "Reload Status": "إعادة تحميل الحالة",

    /* Home / Landing Page */
    "Command Your AI Squads at Desktop Speed": "تحكّم بفرق الذكاء الاصطناعي بسرعة سطح المكتب",
    "Run pre-warmed local AI sessions with zero cold starts, connect Google Chrome profiles with guided verification, and monitor honest multi-account Gemini & Claude quotas in one unified control center.":
      "شغّل جلسات ذكاء اصطناعي محلية جاهزة بدون تأخير، واربط حسابات جوجل كروم بتوثيق موجّه، وتابع الكوتا الحقيقية واستهلاك التوكن لكل حسابات Gemini و Claude من مركز تحكم واحد.",
    "Idle — Click to Warm Up": "خامل — اضغط لتسخين المحرك",
    "Warm Up Engine": "تسخين المحرك",
    "Sign In with Google Chrome": "تسجيل الدخول بجوجل كروم",
    "Start Fast Chat": "بدء محادثة سريعة",
    "Add / Manage Accounts": "إضافة / إدارة الحسابات",
    "Google Chrome Account Sign-In": "تسجيل الدخول عبر جوجل كروم",
    "Auto-discovers Chrome profiles & routes OAuth + verification cleanly": "يكتشف ملفات كروم تلقائياً ويوجه تسجيل الدخول والتحقق بسلاسة",
    "Fast Persistent AI Chat": "محادثة ذكية سريعة ومستمرة",
    "Pre-warmed local stream-json engine eliminating cold starts": "محرك محلي مُسخّن مسبقاً لردود فورية بدون انتظار التشغيل البارد",
    "Add & Remove Squad Accounts Anytime": "إضافة وحذف حسابات الفريق في أي وقت",
    "Manage roles, models, thinking levels & team event bus in Settings": "إدارة الأدوار والنماذج ومستويات التفكير وغرفة الفريق من الإعدادات",
    "Multi-Account Quota & Measured Tokens": "الكوتا متعددة الحسابات والتوكن الحقيقي",
    "Honest official % remaining across all accounts + real CLI token counts": "نسبة الكوتا المتبقية الرسمية لكل الحسابات + قياس التوكن الحقيقي",
    "Connected Squad Accounts": "حسابات الفريق المتصلة",
    "Manage All": "إدارة الكل",
    "No squad accounts linked yet. Sign in with a local Google Chrome profile to activate fast multi-agent chat.":
      "لم يتم ربط حسابات فريق بعد. سجّل الدخول بحساب كروم لتفعيل المحادثة متعددة الوكلاء.",
    "Show this welcome landing page when launching the app": "إظهار الصفحة الترحيبية عند تشغيل البرنامج",
    "Not Checked": "لم يُفحص بعد",
    "No Gmail bound": "لا يوجد بريد Gmail مربوط",
    "Not Signed In": "غير مسجل الدخول",
    "Connected (Active)": "متصل (نشط)",
    "Needs Verification": "يحتاج تحقق",
    "Unlinked Chrome Account": "حساب كروم غير مربوط",
    "Error": "خطأ",

    /* Chat Canvas & Composer */
    "What should we build next?": "ماذا نريد أن نبني الآن؟",
    "Run live CLI turns with streaming tool steps, watch parallel subagent cards tick in real time, and mix Arabic & English prose seamlessly.":
      "ابدأ محادثة حية مع بث مباشر للأدوات والوكلاء المتوازيين، مع دعم كامل وسلس للغة العربية والإنجليزية معاً.",
    "Antigravity-style multi-agent reading canvas": "مساحة محادثة متعددة الوكلاء بتصميم Antigravity",
    "Inspect active squad status": "فحص حالة الفريق النشط",
    "Summarize accounts, quota headroom & active workers": "ملخص الحسابات المتصلة والكوتا المتبقية والوكلاء النشطين",
    "Delegate a task to @architect": "توجيه مهمة إلى @architect",
    "Draft a clean contract & milestone checklist": "إعداد عقد معماري وخطة مراحل منظمة للمشروع",
    "Run engineering QA review": "تشغيل مراجعة الجودة الهندسية QA",
    "Check linting, tests, security & edge cases": "فحص جودة الكود والاختبارات والأمان والحالات الحدية",
    "Workspace: default": "مجلد المشروع: الافتراضي",
    "Ask anything, @mention a squad role, or type / for commands…": "اسأل أي شيء، أو اكتب @ للإشارة لوكيل، أو / للأوامر…",
    "Continue": "متابعة السياق",
    "⚡ Fast": "⚡ سريع",
    "Full MCP": "MCP كامل",
    "Auto": "تلقائي",
    "⚡ Auto (Best Quota)": "⚡ تلقائي (أعلى كوتا)",
    "Smart Router — highest quota & auto-failover": "الموجّه الذكي — أعلى كوتا وتبديل تلقائي عند الامتلاء",
    "Model": "النموذج",
    "Default model": "النموذج الافتراضي",
    "Low": "منخفض",
    "Medium": "متوسط",
    "High": "عالي",
    "XHigh": "فائق",
    "Fastest responses, concise reasoning": "أسرع ردود وتفكير مختصر",
    "Balanced speed and reasoning depth": "توازن بين السرعة وعمق التفكير",
    "Deep multi-step planning and verification": "تخطيط عميق متعدد الخطوات وتحقق دقيق",
    "Maximum reasoning depth for hard tasks": "أقصى عمق تفكير للمهام الصعبة",
    "Honest CLI telemetry · smart quota auto-failover": "قياس حقيقي للاستهلاك · تبديل تلقائي ذكي عند امتلاء الكوتا",
    "Commands": "الأوامر",
    "Mention Role": "الإشارة إلى دور",
    "You": "أنت",
    "Assistant": "المساعد",
    "Regenerate": "إعادة التوليد",
    "Branch": "تفريع",
    "Stop": "إيقاف",
    "Inspect": "فحص",
    "Thinking…": "يفكّر…",
    "Generation stopped.": "تم إيقاف التوليد.",
    "tokens n/a": "توكن غير متاح",
    "Latest": "الأحدث",
    " send · ": " إرسال · ",
    " paste image · ": " لصق صورة · ",
    " role · ": " دور · ",
    " cmd": " أمر",
    "Broadcast to every squad & role": "إرسال لكل الفرق والأدوار",
    "Squad 1 Lead — Architecture & Docs": "قائد الفريق 1 — الهندسة والتوثيق",
    "Squad 1 — Documentation & Specs": "الفريق 1 — التوثيق والمواصفات",
    "Squad 1 — Member": "الفريق 1 — عضو",
    "Squad 2 Lead — Engineering & Build": "قائد الفريق 2 — البرمجة والبناء",
    "Squad 2 — Member": "الفريق 2 — عضو",
    "Squad 3 Lead — Media & QA": "قائد الفريق 3 — الوسائط والجودة",
    "Squad 3 — Member": "الفريق 3 — عضو",
    "Supreme Commander / Admin": "القائد الأعلى / المدير",
    "Control Center Backend": "سيرفر مركز التحكم",
    "Start a fresh conversation draft": "بدء محادثة جديدة فارغة",
    "Open Team & Squad channels": "فتح قنوات الفريق والأدوار",
    "Open Models & Thinking Levels": "فتح صفحة النماذج ومستويات التفكير",
    "Open Accounts & Quotas": "فتح صفحة الحسابات والكوتا",
    "Toggle Quota & Tokens aux panel": "إظهار/إخفاء لوحة الكوتا والتوكن",
    "Refresh account quotas now": "تحديث كوتا الحسابات الآن",
    "Clear canvas into a new draft": "مسح المحادثة الحالية وبدء جديدة",
    "Show composer shortcuts & commands": "عرض اختصارات وأوامر المحادثة",

    /* Team Feed */
    "Channels": "القنوات",
    "All-Team": "كل الفريق",
    "Chat": "دردشة",
    "Task": "مهمة",
    "Handoff": "تسليم مهمة",
    "Bug": "خطأ برمجي",
    "Status": "حالة",
    "From": "من",
    "To": "إلى",
    "Type": "النوع",
    "Search team messages…": "ابحث في رسائل الفريق…",
    "Post a message, task, handoff, or bug report to the team…": "اكتب رسالة أو مهمة أو تسليم أو بلاغ خطأ للفريق…",
    "No messages match this channel or filter yet.": "لا توجد رسائل مطابقة لهذه القناة أو الفلتر حتى الآن.",

    /* Models & Usage + Analytics */
    "Not synced yet": "لم تتم المزامنة بعد",
    "All Time": "كل الأوقات",
    "Combined Gemini Weekly": "إجمالي كوتا Gemini الأسبوعية",
    "Official % Quota": "النسبة الرسمية",
    "5h Window & Claude Weekly": "نافذة 5 ساعات وكوتا Claude الأسبوعية",
    "Unavailable": "غير متاح",
    "No activity": "لا يوجد نشاط",
    "Measured": "قياس حقيقي",
    "All Accounts (Logs)": "كل الحسابات (سجلات)",
    "Summed directly from all accounts' real Antigravity transcript logs + CLI turns (deduplicated).":
      "مجموع الاستهلاك الحقيقي من سجلات كل الحسابات بدون تكرار.",
    "Gemini Weekly Left": "المتبقي من Gemini الأسبوعي",
    "Gemini 5h Left": "المتبقي من نافذة 5 ساعات",
    "Claude/GPT Left": "المتبقي من Claude/GPT",
    "Connected Ratio": "نسبة الحسابات المتصلة",
    "Rolling 5-hour cap": "الحد المتجدد كل 5 ساعات",
    "Cross-family weekly": "الحد الأسبوعي المشترك",
    "Per-Account Gemini Weekly % Remaining": "نسبة كوتا Gemini الأسبوعية المتبقية لكل حساب",
    "Hover any bar for email, tier, 5h/Claude quotas, and reset countdown.":
      "مرّر الماوس على أي شريط لعرض البريد والخطة وكوتا 5 ساعات ووقت التجديد.",
    "Real Tokens Consumed": "التوكن الحقيقي المستهلك",
    "Total tokens processed (new input + cache read + output) across all local accounts.":
      "إجمالي التوكن المعالج (الإدخال الجديد + الكاش + الإخراج) عبر جميع الحسابات.",
    "By Account": "حسب الحساب",
    "By Model": "حسب النموذج",
    "Per-Account Official Quota & Real Token Usage": "الكوتا الرسمية والاستهلاك الحقيقي لكل حساب",
    "Role / Gmail": "الدور / البريد",
    "Tier": "الخطة",
    "Gemini Weekly": "Gemini الأسبوعي",
    "Gemini 5h": "Gemini (5 ساعات)",
    "Claude / GPT Weekly": "Claude / GPT الأسبوعي",
    "State": "الحالة",
    "Per-Account Model & Thinking Level Matrix": "مصفوفة النموذج ومستوى التفكير لكل حساب",
    "Writes atomically to models.conf with flock protection. Unlocked models match each account's live tier.":
      "يحفظ الإعدادات بأمان في models.conf مع قفل flock؛ النماذج المفتوحة تطابق خطة كل حساب.",
    "All saved": "الكل محفوظ",
    "Filter role or email…": "ابحث بالدور أو البريد…",
    "Role / Squad": "الدور / الفريق",
    "Thinking Level": "مستوى التفكير",
    "Action": "إجراء",
    "Unlocked on this account": "متاح في هذا الحساب",
    "Locked — Requires Pro/Ultra": "مغلق — يتطلب Pro/Ultra",
    "⚠ Locked on this tier — Requires Pro/Ultra": "⚠ مغلق في هذه الخطة — يتطلب Pro/Ultra",
    "No accounts discovered yet. Link an account in Accounts & Onboarding.":
      "لم يتم اكتشاف حسابات بعد. اربط حساباً من صفحة الحسابات.",
    "Loading analytics…": "جارٍ تحميل التحليلات…",
    "Loading daily real usage timeline…": "جارٍ تحميل مخطط الاستهلاك اليومي الحقيقي…",
    "No daily analytics available yet.": "لا توجد بيانات تحليلية يومية حتى الآن.",

    /* Accounts & Onboarding */
    "+ Add Account": "+ إضافة حساب",
    "Chrome Sign-In Page": "صفحة دخول كروم",
    "Total": "الإجمالي",
    "Paid Pro/Ultra": "مدفوع Pro/Ultra",
    "Free / Plus": "مجاني / Plus",
    "Verify": "تحقق",
    "Unlinked": "غير مربوط",
    "Models": "النماذج",
    "Add Account": "إضافة حساب",
    "Add Profile Only": "إضافة ملف فقط",
    "Create a new role profile in your isolated profiles directory, assign a squad, and optionally connect a local Google Chrome profile.":
      "إنشاء ملف دور جديد معزول وتحديد فريقه وربطه اختيارياً بحساب جوجل كروم محلي.",
    "Role Name": "اسم الدور",
    "Squad": "الفريق",
    "Local Chrome Profile": "ملف جوجل كروم المحلي",
    "(None — create profile without Chrome link)": "(بدون ربط — إنشاء ملف بدون حساب كروم)",
    "Discovered from Google Chrome Local State. Click Link to prefill the onboarding wizard.":
      "تم اكتشافها من ملف Local State لكروم. اضغط ربط لملء المعالج تلقائياً.",
    "All discovered Chrome accounts are already linked (or Chrome Local State has no extra profiles).":
      "جميع حسابات كروم المكتشفة مربوطة بالفعل (أو لا توجد ملفات إضافية).",
    "No Chrome profiles found. Click Rescan or check Chrome config path in Settings.":
      "لم يتم العثور على ملفات كروم. اضغط إعادة الفحص أو تحقق من المسار في الإعدادات.",
    "Add / Link Account Wizard": "معالج إضافة وربط الحسابات",
    "Bind a Chrome profile to a squad role and launch guided sign-in.": "ربط ملف كروم بدور فريق وتشغيل تسجيل الدخول الموجّه.",
    "Role Slug": "معرّف الدور",
    "Discovered Chrome Profile": "ملف كروم المكتشف",
    "Safe Remove / Unlink Role": "إزالة / فصل الدور بأمان",
    "Cleans models.conf & Chrome role links; archives or removes only inside profiles_dir (never host Chrome).":
      "ينظف models.conf وروابط الدور فقط داخل مجلد الملفات (لا يمسح حسابات كروم الأصلية أبداً).",
    "Live Redacted Onboarding Console": "سجل تسجيل الدخول والتحديث المباشر (مُنقّح)",
    "Streams sign-in, Chrome verification, and refresh logs.": "يعرض سجلات تسجيل الدخول والتحقق وتحديث الحسابات لحظياً.",
    "No removable roles": "لا توجد أدوار قابلة للإزالة",

    /* Chrome Sign-In View */
    "Pick a local Chrome profile, assign its squad role, and complete Google OAuth or phone verification cleanly.":
      "اختر ملف كروم محلي وحدد دوره وفريقه وأكمل تسجيل دخول جوجل أو تحقق الهاتف بسهولة.",
    "Manage Accounts": "إدارة الحسابات",
    "Select Chrome Profile": "اختيار ملف كروم",
    "Choose local profile": "اختر ملفاً محلياً",
    "Assign Role & Squad": "تعيين الدور والفريق",
    "Pick role & squad": "اختر الدور والفريق",
    "Sign In in Chrome": "تسجيل الدخول في كروم",
    "Launch Chrome flow": "فتح نافذة كروم",
    "Verified & Ready": "موثّق وجاهز",
    "Ready for squads": "جاهز للعمل بالفريق",
    "Chrome Profiles": "ملفات كروم",
    "Rescan Chrome Profiles": "إعادة فحص ملفات كروم",
    "No Local Chrome Profiles Discovered": "لم يتم اكتشاف ملفات كروم محلية",
    "Could not read profiles from Chrome Local State. Launch Google Chrome once, click Rescan, or set your Chrome config path in Settings.":
      "تعذّرت قراءة الملفات من Chrome Local State. افتح كروم مرة ثم اضغط إعادة الفحص أو اضبط المسار في الإعدادات.",
    "No Matching Chrome Profiles": "لا توجد ملفات كروم مطابقة",
    "Path Settings": "إعدادات المسارات",
    "Clear Filter": "مسح الفلتر",
    "Account Assignment & Launch": "تعيين الحساب والتشغيل",
    "Bind the selected Chrome profile to any preset or custom squad role.": "اربط ملف كروم المختار بأي دور جاهز أو مخصص.",
    "Pick a preset role above or type any new role name (e.g. worker_12, reviewer).":
      "اختر دوراً جاهزاً بالأعلى أو اكتب اسم دور جديد (مثل worker_12).",
    "Ready to Sign In": "جاهز لتسجيل الدخول",
    "No Chrome profile selected": "لم يتم اختيار ملف كروم",
    "Click any Chrome profile card on the left to bind and sign in.": "اضغط على أي بطاقة ملف كروم للربط وتسجيل الدخول.",
    "Connect Chrome Profile": "ربط ملف كروم",
    "Cancel Sign-In": "إلغاء تسجيل الدخول",
    "Google Verification Required": "مطلوب تحقق جوجل",
    "Google requested confirmation on your browser/phone. Open verification in Chrome, approve the security prompt, then click Retry Sign-In.":
      "طلب جوجل تأكيد الهوية على المتصفح أو الهاتف. افتح رابط التحقق في كروم ووافق عليه ثم اضغط إعادة المحاولة.",
    "Connected Accounts Quick Remove": "إزالة سريعة للحسابات المتصلة",
    "Safely disconnect a linked squad account from Control Center. Local Chrome profiles and host account altoy are protected.":
      "فصل حساب فريق بأمان من مركز التحكم. ملفات كروم الأصلية وحساب القائد محميان.",
    "No removable squad accounts linked": "لا توجد حسابات فريق قابلة للإزالة",
    "Live Sign-In Activity": "نشاط تسجيل الدخول المباشر",

    /* Settings All 6 Tabs */
    "Permissions & Paths": "الصلاحيات والمسارات",
    "Portable XDG storage, executable discovery, and AI execution policies.":
      "تخزين XDG محمول، اكتشاف تلقائي للبرامج، وسياسات تنفيذ الوكلاء.",
    "Auto-Detect Binaries": "اكتشاف البرامج تلقائياً",
    "Execution & Defaults": "التنفيذ والإعدادات الافتراضية",
    "Execution Policy": "سياسة التنفيذ والصلاحيات",
    "Default approval policy for AI Commander turns, tools, and multi-account worker dispatch.":
      "سياسة الموافقة الافتراضية لأوامر القائد والأدوات وتشغيل وكلاء الحسابات.",
    "Full Auto — All models, team workers & tools unlocked (Recommended)": "تلقائي كامل — كل النماذج والوكلاء والأدوات مفتوحة (موصى به)",
    "Confirm before sensitive actions": "طلب تأكيد قبل الإجراءات الحساسة",
    "Plan only (read-only analysis)": "تخطيط فقط (قراءة بدون تعديل)",
    "Read-only": "للقراءة فقط",
    "Parallel Workers (Concurrency)": "الوكلاء المتوازيون (التزامن)",
    "Default is 1x sequential (CPU-safe). Increase on powerful PCs to run multiple distinct team accounts simultaneously; Commander can also override on demand.":
      "الافتراضي وكيل واحد في المرة (آمن للجهاز). ارفعه على الأجهزة القوية لتشغيل عدة حسابات معاً، والقائد يقدر يرفعه عند طلبك.",
    "Adaptive CPU/RAM Guard": "حارس موارد الجهاز التكيفي (CPU/RAM)",
    "Automatically throttle parallel worker slots down when host CPU or RAM pressure rises above 70–85%.":
      "يخفض عدد الوكلاء المتوازيين تلقائياً عندما يتجاوز ضغط المعالج أو الرام 70–85%.",
    "Off — Use fixed concurrency slots": "متوقف — استخدام عدد ثابت للوكلاء",
    "On — Auto-throttle parallel workers under heavy load": "مفعّل — خفض تلقائي عند ارتفاع الضغط",
    "Smart Quota Auto-Failover": "التبديل التلقائي الذكي عند امتلاء الكوتا",
    "If an account hits a quota or 429 rate-limit error, automatically switch to the next highest-quota active account.":
      "إذا نفدت كوتا حساب أو ظهر خطأ 429، يتحول الشغل تلقائياً لأعلى حساب تالٍ متاح.",
    "On — Auto-failover to next available account (Recommended)": "مفعّل — التبديل التلقائي لأفضل حساب متاح (موصى به)",
    "Off — Stay on selected account": "متوقف — البقاء على الحساب المحدد",
    "Linux Desktop Notifications": "إشعارات سطح المكتب (Linux)",
    "Trigger `notify-send` alerts when long-running workers finish, fail, or auto-failover.":
      "عرض إشعارات سطح المكتب عند انتهاء الوكلاء أو حدوث خطأ أو تبديل تلقائي.",
    "On — Send desktop alerts": "مفعّل — إرسال إشعارات سطح المكتب",
    "Off — Quiet mode": "متوقف — الوضع الصامت",
    "Completion Sound Chime": "صوت تنبيه عند الاكتمال",
    "Play a gentle built-in Web Audio chime when background workers complete.":
      "تشغيل نغمة هادئة مدمجة عند انتهاء مهام الوكلاء في الخلفية.",
    "Off (Silent)": "متوقف (صامت)",
    "On — Play gentle chime": "مفعّل — تشغيل نغمة هادئة",
    "Default AI Model": "النموذج الافتراضي",
    "Base model pre-selected for new conversations.": "النموذج الأساسي المختار تلقائياً للمحادثات الجديدة.",
    "Default Thinking Level": "مستوى التفكير الافتراضي",
    "Reasoning depth for new conversations.": "عمق التحليل والتفكير للمحادثات الجديدة.",
    "Default Team Sender": "اسم المرسل الافتراضي للفريق",
    "Identity used when posting to Team Feed.": "الاسم المستخدم عند الإرسال في غرفة الفريق.",
    "Poll Interval (ms)": "فترة المزامنة (مللي ثانية)",
    "Fallback sync interval when WebSocket reconnects.": "فترة التحديث الاحتياطية عند إعادة اتصال WebSocket.",
    "Directories & Binaries": "المجلدات والملفات التنفيذية",
    "Profiles Directory": "مجلد حسابات الفريق",
    "Contains role folders, models.conf, accounts_report.json.": "يحتوي مجلدات الأدوار وملفات models.conf وتقارير الحسابات.",
    "agy CLI Binary": "مسار برنامج agy CLI",
    "Leave blank to auto-detect on PATH or ~/.local/bin/agy.": "اتركه فارغاً للاكتشاف التلقائي من النظام.",
    "Chrome Config Directory": "مجلد إعدادات جوجل كروم",
    "Scanned read-only for Local State profiles.": "يُفحص للقراءة فقط لاكتشاف حسابات كروم.",
    "Chrome / Chromium Binary": "مسار متصفح Chrome / Chromium",
    "Used for interactive verification & onboarding.": "يُستخدم للتحقق التفاعلي وتسجيل الدخول.",
    "Team group Binary": "مسار أداة group للفريق",
    "Optional CLI helper synced with Team Feed.": "أداة اختيارية متزامنة مع غرفة الفريق.",
    "Read-Only XDG Locations": "مسارات التخزين المحلية (للقراءة فقط)",
    "XDG Config Directory": "مجلد الإعدادات (Config)",
    "Stores settings.json with 0600 permissions.": "يحفظ settings.json بصلاحيات أمان 0600.",
    "XDG Data Directory": "مجلد البيانات (Data)",
    "Stores team_bus.db and studio_history.db.": "يحفظ قواعد بيانات المحادثات والفريق والوكلاء.",
    "History & Token Database": "قاعدة بيانات السجل والتوكن",
    "Local SQLite WAL store for conversations and measured tokens.": "قاعدة SQLite محلية للمحادثات وقياسات التوكن.",
    "Portable Configuration Backup": "النسخ الاحتياطي ونقل الإعدادات",
    "Export / Import Settings Bundle": "تصدير / استيراد ملف الإعدادات",
    "Exports preferences, models.conf, and scheduled automations as JSON. Never includes OAuth tokens or credentials.":
      "يصدّر التفضيلات والنماذج والمهام المجدولة كملف JSON آمن بدون أي توكنات أو كلمات سر.",
    "Export JSON": "تصدير JSON",
    "Import JSON": "استيراد JSON",

    /* Automations & Playbooks Tab */
    "Automations & Playbooks": "الأتمتة والقوالب",
    "Automations & Squad Playbooks": "الأتمتة وقوالب تشغيل الفريق",
    "Launch multi-agent DAG workflows with Git worktree isolation or schedule recurring tasks.":
      "شغّل سيناريوهات فريق متعددة الوكلاء بعزل Git Worktree أو جدوِل مهاماً تلقائية.",
    "One-Click Multi-Agent Playbooks (DAG)": "قوالب تشغيل الفريق بضغطة واحدة (DAG)",
    "Feature / audit topic (e.g. Payments API + security audit)…": "موضوع الميزة أو الفحص (مثلاً: واجهة الدفع + فحص أمان)…",
    "Optional project folder path…": "مسار مجلد المشروع (اختياري)…",
    "🌿 Isolate parallel workers in separate Git worktrees for safe Diff & Merge":
      "🌿 عزل الوكلاء المتوازيين في فروع Git Worktree مستقلة للمراجعة والدمج بأمان",
    "Parallel DAG": "سلسلة متوازية",
    "Sequential": "متسلسل",
    "▶ Run Playbook": "▶ تشغيل القالب",
    "Name (e.g. Morning Quota Sync)": "اسم المهمة (مثلاً: فحص الكوتا صباحاً)",
    "Refresh Live Quotas": "تحديث الكوتا الحية",
    "Run Playbook": "تشغيل قالب فريق",
    "Run Single Worker Job": "تشغيل مهمة وكيل واحد",
    "Every N minutes": "كل N دقيقة",
    "Daily at HH:MM": "يومياً في ساعة محددة",
    "+ Create Automation": "+ إنشاء مهمة مجدولة",
    "No scheduled automations yet. Create one above.": "لا توجد مهام مجدولة بعد. أنشئ واحدة من الأعلى.",
    "Run Now": "تشغيل الآن",
    "Pause": "إيقاف مؤقت",
    "Enable": "تفعيل",
    "Disable": "تعطيل",
    "Paused": "متوقفة مؤقتاً",

    /* MCP Servers & Rules Tab */
    "MCP Servers & Rules": "سيرفرات MCP والقواعد",
    "Inspect team-orchestrator bridge status, redacted MCP server entries, and workspace rule documents.":
      "تحكّم في سيرفرات MCP وجسر team-orchestrator وعدّل ملفات قواعد الفريق مباشرة.",
    "team-orchestrator Bridge Status": "حالة جسر team-orchestrator",
    "Present": "موجود",
    "Missing": "غير موجود",
    "Live Worker Lock": "قفل الوكيل المباشر",
    "No active worker lock": "لا يوجد قفل وكيل نشط حالياً",
    "+ Add MCP Server": "+ إضافة سيرفر MCP",
    "Save MCP Server": "حفظ سيرفر MCP",
    "Enabled": "مفعّل",
    "Disabled": "معطّل",
    "Bridge Active": "الجسر نشط",
    "MCP Server": "سيرفر MCP",
    "No MCP servers discovered yet. Click '+ Add MCP Server' above.": "لم يتم العثور على سيرفرات MCP بعد. اضغط '+ إضافة سيرفر MCP'.",
    "Company & Agent Rules (Interactive Editor)": "قواعد الشركة والوكلاء (محرر تفاعلي)",
    "No COMPANY_RULES.md, AGENTS.md, or GEMINI.md files found yet.": "لم يتم العثور على ملفات قواعد بعد.",
    "Edit Rule": "تعديل القاعدة",
    "Preview": "معاينة",

    /* Appearance Tab */
    "Appearance & Language": "المظهر واللغة",
    "Appearance": "المظهر واللغة",
    "Customize theme, reading column width, and message typography. Changes apply live and persist.":
      "تخصيص الألوان واللغة وعرض المحادثة وحجم الخط؛ تُطبّق التغييرات فوراً وتُحفظ تلقائياً.",
    "Color Theme": "الألوان والمظهر",
    "Dark Obsidian": "الوضع الداكن (Obsidian)",
    "Light Paper": "الوضع الفاتح (Light)",
    "Typography & Layout": "اللغة والخط والتخطيط",
    "Interface Language (RTL / LTR)": "لغة الواجهة والاتجاه (RTL / LTR)",
    "Switch the entire application layout between English (LTR) and Arabic (RTL).":
      "تبديل واجهة البرنامج بالكامل بين العربية (من اليمين لليسار) والإنجليزية (من اليسار لليمين).",
    "Theme Mode": "وضع السمة",
    "Quick toggle between dark and light workspaces.": "تبديل سريع بين الوضع الداكن والفاتح.",
    "Dark": "داكن",
    "Light": "فاتح",
    "Reading Width": "عرض عمود المحادثة",
    "Maximum width of the centered conversation column.": "أقصى عرض لعمود المحادثة في المنتصف.",
    "Compact 720px": "مدمج 720px",
    "Balanced 820px": "متوازن 820px",
    "Wide 980px": "واسع 980px",
    "Font Size": "حجم الخط",
    "Base readability scale for chat prose and transcripts.": "حجم الخط الأساسي لنصوص المحادثات.",
    "Small": "صغير",
    "Medium": "متوسط",
    "Large": "كبير",
    "Show Welcome Landing Page on Startup": "إظهار الصفحة الرئيسية الترحيبية عند التشغيل",
    "Open the Welcome Landing Page with quick actions and fast engine status when launching tonytak Studio. Disable to jump directly into Chat.":
      "فتح الصفحة الترحيبية بأزرار الوصول السريع وحالة المحرك عند التشغيل. أوقفه للدخول إلى المحادثة مباشرة.",

    /* Right Auxiliary Pane (all 5 tabs) */
    "Adaptive": "تكيفي",
    "Playbooks": "القوالب",
    "+ Queue": "+ إضافة للطابور",
    "Resume memory": "استئناف الذاكرة",
    "🌿 Isolate Git Worktree": "🌿 عزل في Git Worktree",
    "Topic for playbook (e.g. Auth module)…": "موضوع القالب (مثلاً: نظام الدخول)…",
    "Queue task (runs 1-by-1 sequentially)…": "أضف مهمة (تعمل واحداً تلو الآخر)…",
    "Stop (Save Memory)": "إيقاف (مع حفظ الذاكرة)",
    "Resume / Retry": "استئناف / إعادة المحاولة",
    "Diff / Merge": "معاينة / دمج",
    "Running Now (1-at-a-Time)": "قيد التشغيل الآن (وكيل واحد)",
    "Queue idle (1x sequential default). Raise slots above or ask the AI Commander to run multiple workers in parallel on a strong PC.":
      "الطابور فارغ (الوضع الافتراضي 1x متسلسل). ارفع عدد الوكلاء بالأعلى أو اطلب من القائد تشغيل عدة وكلاء بالتوازي على جهاز قوي.",
    "No background tasks yet. Account refreshes, sign-in sessions, worker runs, and AI turns appear here.":
      "لا توجد مهام في الخلفية حالياً. ستظهر هنا تحديثات الحسابات وجلسات الدخول والوكلاء.",
    "Background Tasks": "المهام في الخلفية",
    "Quota & Tokens": "الكوتا والتوكن",
    "Combined Gemini Weekly Left": "المتبقي من Gemini الأسبوعي",
    "All-Account Real Tokens": "التوكن الحقيقي لكل الحسابات",
    "Total Processed": "الإجمالي المعالج",
    "Uncached (New)": "غير مخبّأ (جديد)",
    "Cache Read": "قراءة كاش",
    "Output": "الإخراج",
    "Open Models & Usage": "فتح النماذج والكوتا",
    "No accounts loaded yet.": "لم يتم تحميل حسابات بعد.",
    "Files & Artifacts": "الملفات والمخرجات",
    "No file:// links or artifacts in this conversation yet.": "لا توجد روابط ملفات في هذه المحادثة حتى الآن.",
    "Open Full Team Feed": "فتح غرفة الفريق الكاملة",
    "No team bus events yet. Post a quick message below or open the full Team Feed.":
      "لا توجد رسائل فريق بعد. اكتب رداً سريعاً بالأسفل أو افتح غرفة الفريق.",
    "Quick reply to @all…": "رد سريع إلى @all…",
    "Jump to chat": "انتقال للمحادثة",
    "1x Seq": "1x متسلسل",
    "2x Par": "2x متوازي",
    "3x Par": "3x متوازي",
    "4x Par": "4x متوازي",
    "6x Par": "6x متوازي",
    "8x Par": "8x متوازي",
    "12x Max": "12x أقصى",
    "1x — Sequential (1 worker at a time, CPU-safe default)": "1x — متسلسل (وكيل واحد في المرة، آمن للجهاز)",
    "2x — Parallel (up to 2 distinct accounts simultaneously)": "2x — متوازي (حتى حسابين مختلفين معاً)",
    "3x — Parallel (up to 3 distinct accounts simultaneously)": "3x — متوازي (حتى 3 حسابات مختلفة معاً)",
    "4x — Parallel (up to 4 distinct accounts simultaneously)": "4x — متوازي (حتى 4 حسابات مختلفة معاً)",
    "6x — Parallel (high-end PC, up to 6 distinct accounts)": "6x — متوازي (جهاز قوي، حتى 6 حسابات معاً)",
    "8x — Parallel (workstation, up to 8 distinct accounts)": "8x — متوازي (محطة عمل، حتى 8 حسابات معاً)",
    "12x — Max Parallel (all distinct worker accounts)": "12x — أقصى توازي (كل حسابات الوكلاء المختلفة معاً)",
    "⬆ .. (Parent Directory)": "⬆ .. (المجلد الأعلى)",
    "No subdirectories here.": "لا توجد مجلدات فرعية هنا.",
    "Loading directories…": "جارٍ تحميل المجلدات…",
    "Loading Git Worktree diff…": "جارٍ تحميل فروقات Git Worktree…",
    "Truncated preview": "معاينة مختصرة",
    "Git Repo": "مستودع Git",
    "Folder": "مجلد",
    "Messages": "الرسائل",
    "Worker Memories": "ذاكرة الوكلاء",
  };

  /* Dynamic parameterized UI text patterns */
  const PATTERNS_AR = [
    [/^CPU (\d+)% · RAM (\d+)%( · Guard)?$/, (_, c, m, g) => `المعالج ${c}% · الرام ${m}%${g ? " · حماية" : ""}`],
    [/^Quota (\d+)%( · (.+) tok)?( · offline)?$/, (_, p, _g, tok, off) => `الكوتا ${p}%${tok ? ` · ${tok} توكن` : ""}${off ? " · غير متصل" : ""}`],
    [/^Official Gemini Weekly:\s*(\d+(?:\.\d+)?)%$/, (_, p) => `كوتا Gemini الأسبوعية الرسمية: ${p}%`],
    [/^(\d+)\s*\/\s*(\d+) accounts active$/, (_, a, b) => `${a} / ${b} حساب نشط`],
    [/^(\d+)\s*\/\s*(\d+) active$/, (_, a, b) => `${a}/${b} نشط`],
    [/^(\d+)\s*\/\s*(\d+) accounts connected · Antigravity desktop canvas$/, (_, a, b) => `${a}/${b} حساب متصل · مساحة عمل Antigravity`],
    [/^(\d+) of (\d+) roles$/, (_, a, b) => `${a} من ${b} أدوار`],
    [/^(\d+) \/ (\d+) capacity pts$/, (_, a, b) => `${a} / ${b} نقطة سعة`],
    [/^(\d+) \/ (\d+) pts$/, (_, a, b) => `${a} / ${b} نقطة`],
    [/^(\d+) Paid Pro\/Ultra$/, (_, n) => `${n} مدفوع Pro/Ultra`],
    [/^(\d+) Free \/ Plus$/, (_, n) => `${n} مجاني / Plus`],
    [/^(\d+) active$/, (_, n) => `${n} نشط`],
    [/^active (\d+)$/, (_, n) => `نشط ${n}`],
    [/^(\d+) accounts?$/, (_, n) => `${n} حساب`],
    [/^Real Token Consumption \((.+)\)$/, (_, w) => `الاستهلاك الحقيقي للتوكن (${w === "All Time" ? "كل الأوقات" : w})`],
    [/^Tokens \((.+)\)$/, (_, w) => `التوكن (${w === "All Time" ? "كل الأوقات" : w})`],
    [/^Live provider remaining\/used percentages paired with measured (.+) tokens from each account's local Antigravity logs\.$/,
      (_, w) => `نسب الكوتا الحية لكل حساب مقترنة بالتوكن الحقيقي المقاس (${w === "All Time" ? "كل الأوقات" : w}) من السجلات المحلية.`],
    [/^Unlinked Local Chrome Accounts \((\d+)\)$/, (_, n) => `حسابات كروم المحلية غير المربوطة (${n})`],
    [/^(\d+) found$/, (_, n) => `تم العثور على ${n}`],
    [/^Refresh Selected \((\d+)\)$/, (_, n) => `تحديث المحدد (${n})`],
    [/^Sequential Queue \((\d+)\/(\d+) · (\d+) next\)$/, (_, a, b, c) => `طابور متسلسل (${a}/${b} · ${c} تالٍ)`],
    [/^Parallel Queue \((\d+)\/(\d+) · (\d+) next\)$/, (_, a, b, c) => `طابور متوازي (${a}/${b} · ${c} تالٍ)`],
    [/^Running Now \((\d+) \/ (\d+) parallel slots\)$/, (_, a, b) => `قيد التشغيل الآن (${a} / ${b} بالتوازي)`],
    [/^Up Next \((\d+)\)$/, (_, n) => `التالي في الطابور (${n})`],
    [/^Recent Worker Runs \((\d+)\)$/, (_, n) => `تشغيلات الوكلاء الأخيرة (${n})`],
    [/^Saved Worker Memories \((\d+)\)$/, (_, n) => `ذاكرة الوكلاء المحفوظة (${n})`],
    [/^Queue task \(up to (\d+) parallel roles\)…$/, (_, n) => `أضف مهمة (حتى ${n} وكلاء بالتوازي)…`],
    [/^Queue idle \((\d+)x parallel enabled\)\. Distinct worker accounts can run simultaneously with auto-retry and persistent memory\.$/,
      (_, n) => `الطابور فارغ (التوازي ${n}x مفعّل). يمكن تشغيل عدة حسابات مختلفة معاً مع إعادة المحاولة التلقائية وحفظ الذاكرة.`],
    [/^Guard (\d+)x$/, (_, n) => `حماية ${n}x`],
    [/^Idle · (\d+)x$/, (_, n) => `خامل · ${n}x`],
    [/^(\d+)\/(\d+) running(?: · (\d+) queued)?$/, (_, a, b, q) => `${a}/${b} يعمل${q ? ` · ${q} بالانتظار` : ""}`],
    [/^(\S+) running(?: · (\d+) queued)?$/, (_, r, q) => `${r} يعمل${q ? ` · ${q} بالانتظار` : ""}`],
    [/^(\d+) queued$/, (_, n) => `${n} في الانتظار`],
    [/^Busy:\s*(.+)$/, (_, r) => `مشغول: ${r}`],
    [/^Real Tokens \((.+)\)$/, (_, w) => `التوكن الحقيقي (${w === "All Time" ? "كل الأوقات" : w})`],
    [/^Token Breakdown \((.+)\)$/, (_, w) => `تفصيل التوكن (${w === "All Time" ? "كل الأوقات" : w})`],
    [/^Daily Usage Analytics \((\d+)d\)$/, (_, d) => `تحليلات الاستهلاك اليومي (${d} يوم)`],
    [/^(.+) measured tokens across the last (\d+) days$/, (_, t, d) => `${t} توكن حقيقي خلال آخر ${d} يوم`],
    [/^(\d+) convs · ([\d,]+) measured steps(?: · (\d+) n\/a)?$/, (_, c, s, na) => `${c} محادثة · ${s} خطوة مقاسة${na ? ` · ${na} غير متاح` : ""}`],
    [/^New In:\s*(.+)$/, (_, v) => `جديد: ${v}`],
    [/^Cached:\s*(.+)$/, (_, v) => `كاش: ${v}`],
    [/^Out:\s*(.+)$/, (_, v) => `إخراج: ${v}`],
    [/^(\d+(?:\.\d+)?)% left$/, (_, p) => `متبقي ${p}%`],
    [/^\((\d+(?:\.\d+)?)% used\)$/, (_, p) => `(مستخدم ${p}%)`],
    [/^(\d+(?:\.\d+)?)% used$/, (_, p) => `مستخدم ${p}%`],
    [/^resets (.+)$/, (_, r) => `يتجدد خلال ${r}`],
    [/^Claude Weekly:\s*(.+) · Min Gemini:\s*(.+)$/, (_, c, m) => `كوتا Claude الأسبوعية: ${c} · أقل Gemini: ${m}`],
    [/^No measured token activity in (.+)\. Switch to All Time or run a turn\.$/, (_, w) => `لا يوجد استهلاك مقاس في ${w}. انتقل إلى كل الأوقات أو ابدأ محادثة.`],
    [/^Configured MCP Servers \((\d+) active · (\d+) disabled\)$/, (_, a, d) => `سيرفرات MCP المضبوطة (${a} نشط · ${d} معطّل)`],
    [/^Scheduled Automations \((\d+)\)$/, (_, n) => `المهام المجدولة (${n})`],
    [/^Supreme Commander \((\d+)\)$/, (_, n) => `القائد الأعلى (${n})`],
    [/^Squad 1: Architecture & Docs \((\d+)\)$/, (_, n) => `الفريق 1: الهندسة والتوثيق (${n})`],
    [/^Squad 2: Engineering & Build \((\d+)\)$/, (_, n) => `الفريق 2: البرمجة والبناء (${n})`],
    [/^Squad 3: Media & QA \((\d+)\)$/, (_, n) => `الفريق 3: الوسائط والجودة (${n})`],
    [/^Unlinked Chrome Profiles \((\d+)\)$/, (_, n) => `حسابات كروم غير المربوطة (${n})`],
    [/^Workspace:\s*(.+)$/, (_, w) => `المشروع: ${w === "default" ? "الافتراضي" : w}`],
    [/^Try (\d+)\/(\d+)$/, (_, a, b) => `محاولة ${a}/${b}`],
    [/^(\d+) runs?$/, (_, n) => `${n} تشغيل`],
    [/^Depends on (\d+)$/, (_, n) => `ينتظر ${n} مهمة`],
    [/^Failover <- @(.+)$/, (_, r) => `تبديل تلقائي من @${r}`],
    [/^(\d+) changed file\(s\)$/, (_, n) => `${n} ملفات معدّلة`],
    [/^Every (\d+)m$/, (_, m) => `كل ${m} دقيقة`],
    [/^Daily @ (.+)$/, (_, h) => `يومياً الساعة ${h}`],
    [/^Runs:\s*(\d+) · Last status:\s*(\S+)(.*)$/, (_, r, s, rest) => `التشغيلات: ${r} · آخر حالة: ${s}${rest}`],
    [/^(\d+) msg$/, (_, n) => `${n} رسالة`],
    [/^(.+) tok$/, (_, n) => `${n} توكن`],
    [/^Conversations \((\d+)\)$/, (_, n) => `المحادثات (${n})`],
    [/^Messages \((\d+)\)$/, (_, n) => `الرسائل (${n})`],
    [/^Team Feed \((\d+)\)$/, (_, n) => `غرفة الفريق (${n})`],
    [/^Worker Memories \((\d+)\)$/, (_, n) => `ذاكرة الوكلاء (${n})`],
    [/^Synced (.+) ago$/, (_, t) => `متزامن منذ ${t}`],
    [/^Live · synced (.+) ago$/, (_, t) => `مباشر · منذ ${t}`],
    [/^Stale · (.+) ago$/, (_, t) => `قديم · منذ ${t}`],
  ];

  const SKIP_SELECTOR = [
    ".md-prose",
    ".turn-user-text",
    ".turn-assistant-body",
    ".aux-log-tail",
    ".diff-viewer-pre",
    ".rules-viewer",
    ".rules-editor-textarea",
    ".onboarding-console",
    ".mcp-file-path",
    ".matrix-email",
    ".subagent-email",
    "pre",
    "code",
    "script",
    "style",
  ].join(",");

  let _lang = "en";
  let _applying = false;
  let _observer = null;
  let _rafScheduled = false;
  const _origText = new WeakMap();
  const _origAttrs = new WeakMap();

  try {
    const saved = window.localStorage.getItem("tcc_lang");
    if (saved === "ar" || saved === "en") _lang = saved;
  } catch (_) {
    /* ignore */
  }

  function getLang() {
    return _lang;
  }

  function t(key, fallback) {
    const table = DICT[_lang] || DICT.en;
    if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
    if (Object.prototype.hasOwnProperty.call(DICT.en, key)) return DICT.en[key];
    return fallback !== undefined ? fallback : key;
  }

  function translateText(raw) {
    if (_lang !== "ar" || typeof raw !== "string" || !raw) return raw;
    const trimmed = raw.trim();
    if (!trimmed) return raw;
    if (Object.prototype.hasOwnProperty.call(PHRASES_AR, raw)) return PHRASES_AR[raw];
    if (Object.prototype.hasOwnProperty.call(PHRASES_AR, trimmed)) {
      const lead = raw.slice(0, raw.indexOf(trimmed));
      const trail = raw.slice(raw.indexOf(trimmed) + trimmed.length);
      return lead + PHRASES_AR[trimmed] + trail;
    }
    for (let i = 0; i < PATTERNS_AR.length; i++) {
      const [re, repl] = PATTERNS_AR[i];
      if (re.test(trimmed)) {
        const replaced = trimmed.replace(re, repl);
        const lead = raw.slice(0, raw.indexOf(trimmed));
        const trail = raw.slice(raw.indexOf(trimmed) + trimmed.length);
        return lead + replaced + trail;
      }
    }
    return raw;
  }

  function shouldSkipElement(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.hasAttribute && el.hasAttribute("data-no-i18n")) return true;
    try {
      return Boolean(el.closest && el.closest(SKIP_SELECTOR));
    } catch (_) {
      return false;
    }
  }

  function translateElementAttrs(el) {
    if (!el || el.nodeType !== 1 || shouldSkipElement(el)) return;
    let saved = _origAttrs.get(el);
    if (!saved) {
      saved = {};
      _origAttrs.set(el, saved);
    }
    ["placeholder", "title", "aria-label"].forEach((attr) => {
      if (!el.hasAttribute(attr)) return;
      if (attr === "placeholder" && el.hasAttribute("data-i18n-placeholder")) return;
      const cur = el.getAttribute(attr) || "";
      if (!Object.prototype.hasOwnProperty.call(saved, attr)) {
        saved[attr] = cur;
      }
      if (_lang === "ar") {
        const tr = translateText(saved[attr]);
        if (tr !== cur) el.setAttribute(attr, tr);
      } else {
        if (saved[attr] !== cur) el.setAttribute(attr, saved[attr]);
      }
    });
  }

  function translateTree(root) {
    const scope = root || document.body;
    if (!scope) return;
    _applying = true;
    try {
      // 1. Explicit [data-i18n] hooks
      if (scope.querySelectorAll) {
        scope.querySelectorAll("[data-i18n]").forEach((el) => {
          const key = el.getAttribute("data-i18n");
          if (key) {
            const val = t(key, el.textContent);
            if (el.textContent !== val) el.textContent = val;
          }
        });
        scope.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
          const key = el.getAttribute("data-i18n-placeholder");
          if (key) {
            const val = t(key, el.getAttribute("placeholder") || "");
            if (el.getAttribute("placeholder") !== val) el.setAttribute("placeholder", val);
          }
        });
      }

      // 2. Attributes (placeholder, title, aria-label)
      if (scope.nodeType === 1) translateElementAttrs(scope);
      if (scope.querySelectorAll) {
        scope.querySelectorAll("[placeholder],[title],[aria-label]").forEach(translateElementAttrs);
      }

      // 3. Text nodes across all dynamic views (excluding user prose/code/paths/emails)
      const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT, null);
      let node = walker.nextNode();
      while (node) {
        const parent = node.parentElement;
        if (parent && !parent.hasAttribute("data-i18n") && !shouldSkipElement(parent)) {
          const curVal = node.nodeValue || "";
          if (curVal.trim()) {
            let orig = _origText.get(node);
            if (orig === undefined) {
              orig = curVal;
              _origText.set(node, orig);
            }
            if (_lang === "ar") {
              // If JS dynamically replaced nodeValue with a new English string, update orig
              const translatedOrig = translateText(orig);
              if (curVal !== translatedOrig && curVal !== orig) {
                orig = curVal;
                _origText.set(node, orig);
              }
              const nextVal = translateText(orig);
              if (nextVal !== curVal) node.nodeValue = nextVal;
            } else {
              if (orig !== curVal) node.nodeValue = orig;
            }
          }
        }
        node = walker.nextNode();
      }

      const langBtn = document.getElementById("btn-lang-toggle");
      if (langBtn) {
        const span = langBtn.querySelector("span") || langBtn;
        span.textContent = t("lang.button", _lang === "ar" ? "EN" : "عربي");
      }
    } finally {
      _applying = false;
    }
  }

  function scheduleTranslate() {
    if (_lang !== "ar" || _rafScheduled) return;
    _rafScheduled = true;
    window.requestAnimationFrame(() => {
      _rafScheduled = false;
      if (_lang === "ar") translateTree(document.body);
    });
  }

  function ensureObserver() {
    if (_observer || typeof MutationObserver === "undefined" || !document.body) return;
    _observer = new MutationObserver(() => {
      if (_applying || _lang !== "ar") return;
      scheduleTranslate();
    });
    _observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
    });
  }

  function applyDom(root) {
    ensureObserver();
    translateTree(root || document.body);
  }

  function setLang(lang, opts) {
    const next = lang === "ar" ? "ar" : "en";
    const options = opts || {};
    _lang = next;
    document.documentElement.lang = next;
    document.documentElement.dir = next === "ar" ? "rtl" : "ltr";
    try {
      window.localStorage.setItem("tcc_lang", next);
    } catch (_) {
      /* ignore */
    }
    if (TCC.store && typeof TCC.store.set === "function") {
      TCC.store.set({ uiLang: next });
    }
    applyDom(document.body);
    if (options.persist && TCC.api && typeof TCC.api.saveSettings === "function") {
      TCC.api.saveSettings({ ui_lang: next }).catch(() => {});
    }
    try {
      window.dispatchEvent(new CustomEvent("tcc:langchange", { detail: { lang: next } }));
    } catch (_) {
      /* ignore */
    }
    if (next === "ar") scheduleTranslate();
    return next;
  }

  function toggleLang() {
    return setLang(_lang === "ar" ? "en" : "ar", { persist: true });
  }

  document.documentElement.lang = _lang;
  document.documentElement.dir = _lang === "ar" ? "rtl" : "ltr";
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => applyDom(document.body));
  } else {
    applyDom(document.body);
  }

  TCC.i18n = {
    t,
    translateText,
    getLang,
    setLang,
    toggleLang,
    applyDom,
  };
})();
