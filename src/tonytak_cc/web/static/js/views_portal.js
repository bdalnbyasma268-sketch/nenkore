/* tonytak Control Center — Mandatory Auth Gate, Profile Page & Remote Control Portal
 * Strict XSS safety: DOM APIs + textContent + safe data-URI SVG images only (zero untrusted innerHTML).
 * Exports: window.TCC.portal = { init, syncAuthGate, renderProfile, renderRemote, handleWsEvent }
 */
(function () {
  "use strict";

  const TCC = (window.TCC = window.TCC || {});

  const state = {
    gateEl: null,
    profileEl: null,
    remoteEl: null,
    authMode: "signin", // "signin" | "signup" | "reset"
    billingCycle: "monthly", // "monthly" | "yearly"
    pairPollTimer: null,
    adminOverview: null,
    adminLoadedFor: "",
    lastPairUrl: "",
  };

  function store() {
    return TCC.store;
  }
  function api() {
    return TCC.api || {};
  }
  function dom() {
    return TCC.dom || {};
  }
  function isAr() {
    return Boolean(TCC.i18n && TCC.i18n.getLang() === "ar");
  }
  function L(en, ar) {
    return isAr() ? ar : en;
  }
  function toast(msg, kind) {
    if (dom().toast) dom().toast(msg, kind || "info");
  }
  function clearEl(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }
  function mk(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === undefined || v === null || v === false) return;
        if (k === "class" || k === "className") node.className = String(v);
        else if (k === "text") node.textContent = String(v);
        else if (k === "value") node.value = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else {
          node.setAttribute(k, v === true ? "" : String(v));
        }
      });
    }
    const list = Array.isArray(children) ? children : children != null ? [children] : [];
    list.forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function copyStr(text, okMsg) {
    if (!text) return;
    const md = TCC.md;
    if (md && typeof md.copyText === "function") {
      md.copyText(text)
        .then(() => toast(okMsg || L("Copied to clipboard", "تم النسخ للحافظة"), "success"))
        .catch(() => toast(L("Copy blocked", "تعذر النسخ"), "warning"));
    } else if (navigator.clipboard) {
      navigator.clipboard
        .writeText(text)
        .then(() => toast(okMsg || L("Copied to clipboard", "تم النسخ للحافظة"), "success"))
        .catch(() => {});
    }
  }

  function formatDate(ts) {
    const n = Number(ts || 0);
    if (!n) return "—";
    const d = new Date(n < 1e12 ? n * 1000 : n);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(isAr() ? "ar-EG" : "en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  }

  function initialsOf(name, email) {
    const base = String(name || email || "U").trim();
    return base ? base.charAt(0).toUpperCase() : "U";
  }

  function googleIconSvg() {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", "18");
    svg.setAttribute("height", "18");
    svg.setAttribute("viewBox", "0 0 48 48");
    svg.setAttribute("aria-hidden", "true");
    [
      ["#FFC107", "M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"],
      ["#FF3D00", "m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"],
      ["#4CAF50", "M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"],
      ["#1976D2", "M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"],
    ].forEach(([fill, d]) => {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("fill", fill);
      p.setAttribute("d", d);
      svg.appendChild(p);
    });
    return svg;
  }

  function stopPairPolling() {
    if (state.pairPollTimer) {
      clearInterval(state.pairPollTimer);
      state.pairPollTimer = null;
    }
  }

  /* ============================================================================
     1. Topbar Profile Chip + Mandatory Auth Gate Sync
     ============================================================================ */

  function updateTopbarProfileChip() {
    const auth = (store() && store().get("auth")) || {};
    const user = auth.user || null;
    const plan = auth.plan || {};

    const chip = document.getElementById("topbar-profile-chip");
    if (chip) {
      clearEl(chip);
      if (!auth.authenticated || !user) {
        chip.appendChild(mk("span", { class: "topbar-avatar-mini", text: "?" }));
        chip.appendChild(mk("span", { text: L("Sign In", "تسجيل الدخول") }));
      } else {
        const av = mk("span", { class: "topbar-avatar-mini" });
        if (user.photo) {
          av.appendChild(mk("img", { src: user.photo, alt: "" }));
        } else {
          av.textContent = initialsOf(user.display_name, user.email);
        }
        const label = user.display_name || (user.email ? user.email.split("@")[0] : L("Profile", "الملف"));
        chip.appendChild(av);
        chip.appendChild(mk("span", { text: label.length > 16 ? label.slice(0, 15) + "…" : label }));
      }
    }

    const dock = document.getElementById("btn-sidebar-profile");
    if (dock) {
      clearEl(dock);
      const av = mk("span", { class: "sidebar-profile-avatar" });
      if (auth.authenticated && user && user.photo) {
        av.appendChild(mk("img", { src: user.photo, alt: "" }));
      } else {
        av.textContent = auth.authenticated && user ? initialsOf(user.display_name, user.email) : "?";
      }
      const nameTxt =
        auth.authenticated && user
          ? user.display_name || (user.email ? user.email.split("@")[0] : L("Profile", "الملف الشخصي"))
          : L("Sign In", "تسجيل الدخول");
      const subTxt =
        auth.authenticated && user ? user.email || L("Account & Plan", "الحساب والباقة") : L("Not signed in", "غير مسجل");
      const tier = String(plan.tier || "free").toLowerCase();
      const isPaid = Boolean(auth.authenticated && (tier === "pro" || tier === "plus"));
      const tierLabel = tier === "pro" ? "Pro" : tier === "plus" ? "Plus" : "Free";
      const tierBadge = auth.authenticated
        ? mk("span", {
            class: "sidebar-profile-plan" + (isPaid ? " is-pro" : ""),
            text: tierLabel,
          })
        : null;

      dock.appendChild(av);
      dock.appendChild(
        mk("span", { class: "sidebar-profile-meta" }, [
          mk("span", { class: "sidebar-profile-name-row" }, [
            mk("span", { class: "sidebar-profile-name", dir: "auto", text: nameTxt }),
            tierBadge,
          ]),
          mk("span", { class: "sidebar-profile-sub", dir: "ltr", text: subTxt }),
        ])
      );
    }
  }

  function openTermsModal(tabKind) {
    const existing = document.getElementById("nk-terms-modal");
    if (existing) existing.remove();
    const auth = (store() && store().get("auth")) || {};
    const portalUrl = auth.portal_url || "https://github.com/bdalnbyasma268-sketch/nenkore";
    const reqVer = auth.terms_required_version || "1.1";
    const isPrivacy = tabKind === "privacy";

    const overlay = mk("div", { id: "nk-terms-modal", class: "nk-modal-backdrop", role: "dialog", "aria-modal": "true" });
    overlay.addEventListener("click", (ev) => {
      if (ev.target === overlay) overlay.remove();
    });

    const box = mk("div", { class: "nk-modal-card" }, [
      mk("div", { class: "nk-modal-head" }, [
        mk("div", {}, [
          mk("h3", {
            text: isPrivacy
              ? L("NenKore Privacy Policy", "سياسة الخصوصية في NenKore")
              : L("NenKore Terms & Conditions", "الشروط والأحكام لـ NenKore"),
          }),
          mk("span", {
            class: "badge",
            text: L(`Version ${reqVer}`, `الإصدار ${reqVer}`),
          }),
        ]),
        mk("button", {
          type: "button",
          class: "btn btn-sm",
          text: "✕",
          onClick: () => overlay.remove(),
        }),
      ]),
      mk(
        "div",
        { class: "nk-modal-body", dir: "auto" },
        isPrivacy
          ? [
              mk("h4", { text: L("1. Local-First Credentials & Zero Token Exposure", "1. حماية محلية للبيانات وعدم كشف التوكنات") }),
              mk("p", {
                text: L(
                  "Your Chrome AI profiles, local OAuth tokens, and conversation SQLite databases stay strictly on your own computer. NenKore never uploads your OAuth tokens or local workspace source files to third-party servers.",
                  "ملفات كروم وحسابات الذكاء الاصطناعي ومحادثاتك المحلية تبقى على جهازك فقط. لا يقوم NenKore برفع توكنات OAuth أو ملفات مشاريعك لأي جهة خارجية."
                ),
              }),
              mk("h4", { text: L("2. Cloud Account & Plan Sync", "2. مزامنة الحساب السحابي والباقات") }),
              mk("p", {
                text: L(
                  "Only your account email, display name, subscription tier, linked PC name, and Terms acceptance version are synced with the NenKore Cloud Portal for licensing and optional Remote Control.",
                  "تتم مزامنة البريد الإلكتروني والاسم والباقة واسم الجهاز وإصدار موافقتك على الشروط فقط مع بوابة NenKore السحابية لإدارة اشتراكك والتحكم عن بُعد الاختياري."
                ),
              }),
              mk("h4", { text: L("3. Optional Remote Control & Encryption", "3. التحكم عن بُعد الاختياري والتشفير") }),
              mk("p", {
                text: L(
                  "Mobile Remote Control is strictly opt-in, protected by scrypt password hashing, per-IP rate limiting, and encrypted Cloudflare Tunnel connections. Live screen touch input stays disabled unless you explicitly turn it on.",
                  "ميزة التحكم عن بُعد اختيارية بالكامل، محمية بتشفير كلمة المرور scrypt وحظر محاولات التخمين ونفق Cloudflare مشفر، ولا يُسمح باللمس أو الكتابة على الشاشة إلا بموافقتك الصريحة."
                ),
              }),
              mk("h4", { text: L("4. Trust & Safety Moderation Metadata", "4. بيانات الحماية وكشف المخالفات") }),
              mk("p", {
                text: L(
                  "Benign private prompts are never uploaded for moderation. Only when an automated safety rule detects a confirmed policy violation is minimal metadata (category, strike count, and a short redacted trigger excerpt) logged to enforce account safety and enable appeal review.",
                  "لا يتم رفع محادثاتك العادية أو الخاصة للمراقبة إطلاقاً. فقط عند رصد مخالفة مؤكدة لسياسة الاستخدام يتم تسجيل بيانات محدودة (نوع المخالفة ورقم الإنذار ومقتطف مختصر خالٍ من الأسرار) لتطبيق الحماية ومراجعة التظلّمات."
                ),
              }),
            ]
          : [
              mk("h4", { text: L("1. Acceptable Use & Account Responsibility", "1. الاستخدام المقبول ومسؤولية الحساب") }),
              mk("p", {
                text: L(
                  "By signing in to NenKore, you agree to use the multi-agent workspace, quota manager, and optional phone remote control lawfully and only on machines and accounts you own or have explicit authorization to operate.",
                  "بتسجيل دخولك إلى NenKore، فإنك توافق على استخدام مساحة عمل فرق الذكاء الاصطناعي وإدارة الحسابات والتحكم عن بُعد بشكل قانوني وفقط على الأجهزة والحسابات التي تملكها أو لديك تفويض صريح بإدارتها."
                ),
              }),
              mk("h4", { text: L("2. Automated Trust & Safety & Graduated Suspension", "2. نظام كشف المخالفات والحظر المتدرّج") }),
              mk("p", {
                text: L(
                  "Requests involving unauthorized hacking/malware, explicit sexual/pornographic content, financial fraud, dangerous weapons, or exploitation are strictly prohibited. Confirmed violations trigger automated graduated account suspension (starting from 1 hour and escalating with repeat strikes or severity up to permanent ban). You may appeal false positives via your account portal.",
                  "يُمنع تماماً استخدام البرنامج في محاولات الاختراق أو البرمجيات الخبيثة أو المحتوى الإباحي المخل أو الاحتيال المالي أو الأسلحة الخطيرة أو استغلال القُصّر. تؤدي المخالفات المؤكدة إلى حظر تلقائي متدرّج للحساب يبدأ من ساعة واحدة ويتصاعد حسب خطورة المخالفة وتكرارها حتى الحظر الدائم، مع إمكانية التظلّم من بوابة حسابك."
                ),
              }),
              mk("h4", { text: L("3. Subscriptions, Trials & Fair Use", "3. الاشتراكات والتجربة المجانية والاستخدام العادل") }),
              mk("p", {
                text: L(
                  "Free, Plus, and Pro plans follow the live device limits and features published on NenKore. Abuse of the 7-day free trial across duplicate accounts or bypassing security gates may result in suspension.",
                  "تخضع باقات المجاني وبلس واحترافي لحدود الأجهزة والمزايا المنشورة في NenKore. قد يؤدي إساءة استخدام التجربة المجانية 7 أيام عبر حسابات مكررة أو محاولة تجاوز الحماية إلى إيقاف الحساب."
                ),
              }),
              mk("h4", { text: L("4. Independent Software & Security", "4. استقلالية المنصة والأمان") }),
              mk("p", {
                text: L(
                  "NenKore is an independent platform and is not affiliated with Google LLC. Keep your mobile remote password strong and private; you are responsible for sessions authorized on your PC.",
                  "NenKore منصة مستقلة غير تابعة لشركة Google LLC. أنت مسؤول عن الحفاظ على قوة وسرية كلمة مرور التحكم عن بُعد وعن الأجهزة المصرّح لها بالاتصال بجهازك."
                ),
              }),
              mk("h4", { text: L("5. Updates to Terms", "5. تحديث الشروط") }),
              mk("p", {
                text: L(
                  "Administrators may publish updated Terms versions when adding major capabilities. Continued use requires confirming acceptance of the latest Terms version.",
                  "قد يتم تحديث الشروط والأحكام عند إضافة ميزات جديدة، ويتطلب الاستمرار في استخدام البرنامج الموافقة على أحدث إصدار من الشروط."
                ),
              }),
            ]
      ),
      mk("div", { class: "nk-modal-foot" }, [
        mk("a", {
          href: portalUrl + (isPrivacy ? "/privacy" : "/terms"),
          target: "_blank",
          rel: "noopener",
          class: "btn btn-sm",
          text: L("Open full page on website ↗", "فتح الصفحة الكاملة على الموقع ↗"),
        }),
        mk("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          text: L("Close", "إغلاق"),
          onClick: () => overlay.remove(),
        }),
      ]),
    ]);
    overlay.appendChild(box);
    document.body.appendChild(overlay);
  }

  function renderTermsReacceptGate(auth) {
    const gate = state.gateEl;
    if (!gate) return;
    clearEl(gate);
    const reqVer = auth.terms_required_version || "1.1";
    const statusBox = mk("div", { class: "auth-status-box", role: "alert" });
    let checked = false;

    const acceptBtn = mk("button", {
      type: "button",
      class: "btn btn-primary",
      style: "width:100%;justify-content:center;padding:12px 16px;font-size:14.5px;",
      disabled: true,
      text: L(`I Agree & Continue (Terms v${reqVer})`, `أوافق وأتابع (الشروط v${reqVer})`),
      onClick: async () => {
        if (!checked) return;
        acceptBtn.disabled = true;
        try {
          const res = await api().authAcceptTerms(reqVer);
          if (res && res.ok && res.auth) {
            store().set({ auth: res.auth });
            syncAuthGate();
            toast(L("Terms accepted — welcome back!", "تم حفظ موافقتك على الشروط بنجاح!"), "success");
          } else {
            statusBox.className = "auth-status-box is-visible is-error";
            statusBox.textContent = (res && res.error) || L("Could not save acceptance", "تعذر حفظ الموافقة");
            acceptBtn.disabled = false;
          }
        } catch (err) {
          statusBox.className = "auth-status-box is-visible is-error";
          statusBox.textContent = String(err.message || err);
          acceptBtn.disabled = false;
        }
      },
    });

    const chk = mk("input", {
      type: "checkbox",
      onChange: () => {
        checked = chk.checked;
        acceptBtn.disabled = !checked;
      },
    });

    const card = mk("div", { class: "auth-card", style: "max-width:520px;margin:auto;" }, [
      mk("div", { style: "display:flex;align-items:center;gap:10px;" }, [
        mk("span", { class: "badge badge-info", text: L(`Updated Terms v${reqVer}`, `تحديث الشروط v${reqVer}`) }),
      ]),
      mk("h2", { style: "margin:4px 0 0;font-size:21px;", text: L("Review & Accept NenKore Terms", "مراجعة والموافقة على شروط NenKore") }),
      mk("p", {
        style: "margin:0;color:var(--text-secondary);font-size:13.5px;line-height:1.65;",
        text: L(
          "To continue using NenKore with your signed-in account, please review and agree to the current Terms & Conditions and Privacy Policy.",
          "للمتابعة واستخدام NenKore بحسابك، يرجى قراءة الشروط والأحكام وسياسة الخصوصية والموافقة عليها."
        ),
      }),
      mk("div", { style: "display:flex;gap:8px;flex-wrap:wrap;" }, [
        mk("button", { type: "button", class: "btn btn-sm", text: L("Read Terms & Conditions", "قراءة الشروط والأحكام"), onClick: () => openTermsModal("terms") }),
        mk("button", { type: "button", class: "btn btn-sm", text: L("Read Privacy Policy", "قراءة سياسة الخصوصية"), onClick: () => openTermsModal("privacy") }),
      ]),
      mk("label", { class: "auth-terms-box" }, [
        chk,
        mk("span", {
          text: L(
            `I have read and agree to the NenKore Terms & Conditions (v${reqVer}) and Privacy Policy.`,
            `أقرّ بأنني قرأت وأوافق على الشروط والأحكام (الإصدار ${reqVer}) وسياسة الخصوصية الخاصة ببرنامج NenKore.`
          ),
        }),
      ]),
      statusBox,
      acceptBtn,
    ]);

    const wrap = mk("div", { style: "flex:1;display:flex;align-items:center;justify-content:center;padding:28px;" }, [card]);
    gate.appendChild(wrap);
  }

  function syncAuthGate() {
    updateTopbarProfileChip();
    const gate = state.gateEl;
    if (!gate) return;
    const auth = (store() && store().get("auth")) || {};
    const isAuthed = Boolean(auth.authenticated);
    if (isAuthed && !auth.needs_terms_acceptance) {
      stopPairPolling();
      gate.hidden = true;
      document.body.classList.remove("auth-locked");
      return;
    }
    gate.hidden = false;
    document.body.classList.add("auth-locked");
    if (isAuthed && auth.needs_terms_acceptance) {
      renderTermsReacceptGate(auth);
      return;
    }
    renderAuthGate();
  }

  function renderAuthGate() {
    const gate = state.gateEl;
    if (!gate) return;
    clearEl(gate);

    const statusBox = mk("div", { class: "auth-status-box", role: "alert" });
    function setStatus(msg, kind) {
      if (!msg) {
        statusBox.className = "auth-status-box";
        statusBox.textContent = "";
        return;
      }
      statusBox.className = "auth-status-box is-visible is-" + (kind || "info");
      statusBox.textContent = msg;
    }

    const topbar = mk("header", { class: "auth-gate-topbar" }, [
      mk("div", { class: "auth-gate-brand" }, [
        mk("img", { src: "/assets/icon.svg", alt: "" }),
        mk("span", { text: "NenKore" }),
        mk("span", { class: "badge", text: L("AI Studio", "استوديو الذكاء الاصطناعي") }),
      ]),
      mk("div", { class: "auth-gate-actions" }, [
        mk("button", {
          type: "button",
          class: "pill",
          text: isAr() ? "EN" : "عربي",
          onClick: () => {
            if (TCC.i18n && TCC.i18n.toggleLang) TCC.i18n.toggleLang();
          },
        }),
        mk("button", {
          type: "button",
          class: "pill",
          text: L("Theme", "المظهر"),
          onClick: () => {
            if (TCC.app && TCC.app.toggleTheme) TCC.app.toggleTheme();
          },
        }),
      ]),
    ]);

    const hero = mk("div", { class: "auth-hero" }, [
      mk("span", {
        class: "auth-hero-pill",
        text: L("Step 1 of 2 · Account Sign-In", "الخطوة 1 من 2 · تسجيل الدخول للبرنامج"),
      }),
      mk("h1", {
        text: L(
          "Sign in to NenKore",
          "سجّل دخولك إلى NenKore"
        ),
      }),
      mk("p", {
        text: L(
          "Authenticate your main account first to unlock your AI Command Center, sync your plan & linked PCs, manage your profile, and optionally enable /remote-control from your phone.",
          "سجّل الدخول بحسابك الأساسي أولاً لفتح مركز القيادة الذكي ومزامنة خطتك وأجهزتك، ثم اربط حسابات جوجل كروم وفريق الذكاء الاصطناعي بكل سهولة."
        ),
      }),
      mk("div", { class: "auth-feature-grid" }, [
        mk("div", { class: "auth-feature-card" }, [
          mk("strong", { text: L("Multi-Agent AI & Team Squads", "فرق الذكاء الاصطناعي والوكلاء") }),
          mk("span", {
            text: L(
              "Parallel & sequential workers, smart quota routing, voice STT & file uploads.",
              "وكلاء متوازون ومتسلسلون، توجيه ذكي للكوتا، تسجيل صوتي ورفع ملفات."
            ),
          }),
        ]),
        mk("div", { class: "auth-feature-card" }, [
          mk("strong", { text: L("Phone Remote Control (/remote-control)", "التحكم عن بُعد من الموبايل") }),
          mk("span", {
            text: L(
              "Opt-in Cloudflare tunnel, QR login, live PC screen & mobile chat PWA.",
              "رابط آمن ورمز QR عند التفعيل، محادثة من الهاتف وبث حي للشاشة."
            ),
          }),
        ]),
        mk("div", { class: "auth-feature-card" }, [
          mk("strong", { text: L("Synced Profile & Plans", "ملف شخصي وخطط متزامنة") }),
          mk("span", {
            text: L(
              "Manage Free/Pro entitlements, coupons, linked PCs & Admin Portal.",
              "إدارة باقة Free/Pro والكوبونات والأجهزة المربوطة ولوحة الإدارة."
            ),
          }),
        ]),
        mk("div", { class: "auth-feature-card" }, [
          mk("strong", { text: L("Step 2: Chrome AI Accounts", "الخطوة 2: حسابات كروم للذكاء الاصطناعي") }),
          mk("span", {
            text: L(
              "Right after sign-in, bind your local Chrome & squad accounts inside the app.",
              "بعد الدخول مباشرة يمكنك ربط حسابات جوجل كروم وفريق العمل داخل البرنامج."
            ),
          }),
        ]),
      ]),
      mk("div", {
        class: "auth-steps-note",
        text: L(
          "🔒 Privacy first: Your refresh token stays strictly on this PC (0o600 permissions) and is never exported. Remote Control stays OFF until you turn it on.",
          "🔒 الخصوصية أولاً: بيانات جلستك محفوظة محلياً بصلاحيات محمية (0o600) ولا يتم تصديرها أبداً، والتحكم عن بُعد متوقف تلقائياً حتى تفعّله بنفسك."
        ),
      }),
    ]);

    const card = mk("div", { class: "auth-card" });

    // Mandatory Terms & Conditions agreement box
    const reqTermsVer = ((store() && store().get("auth")) || {}).terms_required_version || "1.1";
    const termsChk = mk("input", {
      type: "checkbox",
      id: "auth-terms-chk",
      checked: Boolean(state.termsChecked),
      onChange: () => {
        state.termsChecked = termsChk.checked;
        termsBox.classList.remove("is-missing");
        if (state.termsChecked) setStatus("", "info");
      },
    });
    const termsBox = mk("label", { class: "auth-terms-box", for: "auth-terms-chk" }, [
      termsChk,
      mk("span", { class: "auth-terms-text" }, [
        mk("span", {
          text: L("I agree to the ", "أوافق على "),
        }),
        mk("button", {
          type: "button",
          class: "auth-terms-link",
          text: L(`Terms & Conditions (v${reqTermsVer})`, `الشروط والأحكام (v${reqTermsVer})`),
          onClick: (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            openTermsModal("terms");
          },
        }),
        mk("span", { text: L(" and ", " و") }),
        mk("button", {
          type: "button",
          class: "auth-terms-link",
          text: L("Privacy Policy", "سياسة الخصوصية"),
          onClick: (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            openTermsModal("privacy");
          },
        }),
        mk("span", { text: L(" (required to enter).", " (إلزامي للدخول).") }),
      ]),
    ]);

    function requireTermsAgreed() {
      if (state.authMode === "reset") return true;
      if (termsChk.checked) return true;
      termsBox.classList.add("is-missing");
      setStatus(
        L(
          "Please read and agree to the Terms & Conditions and Privacy Policy first.",
          "يرجى الموافقة على الشروط والأحكام وسياسة الخصوصية أولاً قبل تسجيل الدخول أو إنشاء الحساب."
        ),
        "error"
      );
      termsBox.scrollIntoView({ behavior: "smooth", block: "center" });
      return false;
    }

    // Tabs: Sign In | Create Account
    const tabs = mk("div", { class: "auth-tabs" }, [
      mk("button", {
        type: "button",
        class: "auth-tab" + (state.authMode === "signin" ? " is-active" : ""),
        text: L("Sign In", "تسجيل الدخول"),
        onClick: () => {
          state.authMode = "signin";
          renderAuthGate();
        },
      }),
      mk("button", {
        type: "button",
        class: "auth-tab" + (state.authMode === "signup" ? " is-active" : ""),
        text: L("Create Account", "إنشاء حساب"),
        onClick: () => {
          state.authMode = "signup";
          renderAuthGate();
        },
      }),
    ]);
    card.appendChild(tabs);

    // 1-Click Google Sign-In via NenKore Cloud pair flow
    const googleBtn = mk(
      "button",
      {
        type: "button",
        class: "auth-google-btn",
        onClick: async () => {
          if (!requireTermsAgreed()) return;
          googleBtn.disabled = true;
          setStatus(
            L(
              "Opening Google Sign-In in Chrome… Complete login in the browser tab and this app will unlock automatically.",
              "جاري فتح صفحة الدخول بحساب جوجل في كروم… أكمل الدخول في المتصفح وسيُفتح البرنامج تلقائياً."
            ),
            "info"
          );
          try {
            const res = await api().authStartGooglePair(true);
            state.lastPairUrl = (res && res.pair_url) || "";
            if (!res.opened_browser && state.lastPairUrl) {
              setStatus(
                L("Open this link in your browser to sign in with Google: ", "افتح الرابط التالي في متصفحك لإكمال الدخول بجوجل: ") +
                  state.lastPairUrl,
                "info"
              );
            }
            stopPairPolling();
            let tries = 0;
            state.pairPollTimer = setInterval(async () => {
              tries += 1;
              if (tries > 180) {
                stopPairPolling();
                googleBtn.disabled = false;
                return;
              }
              try {
                const st = await api().getAuthStatus();
                if (st && st.auth && st.auth.authenticated) {
                  stopPairPolling();
                  if (st.auth.needs_terms_acceptance && termsChk.checked && api().authAcceptTerms) {
                    try {
                      const accRes = await api().authAcceptTerms(reqTermsVer);
                      if (accRes && accRes.auth) {
                        onSignedInSuccess(accRes.auth);
                        return;
                      }
                    } catch (_) {
                      /* fallback to modal */
                    }
                  }
                  onSignedInSuccess(st.auth);
                }
              } catch (_) {
                /* keep polling */
              }
            }, 2000);
          } catch (err) {
            setStatus(String(err.message || err), "error");
          } finally {
            setTimeout(() => {
              googleBtn.disabled = false;
            }, 2500);
          }
        },
      },
      [googleIconSvg(), mk("span", { text: L("Continue with Google", "المتابعة بحساب جوجل") })]
    );
    card.appendChild(googleBtn);

    if (state.lastPairUrl) {
      card.appendChild(
        mk("button", {
          type: "button",
          class: "auth-link-btn",
          text: L("Copy Google Sign-In link", "نسخ رابط تسجيل الدخول بجوجل"),
          onClick: () => copyStr(state.lastPairUrl, L("Copied Google link", "تم نسخ رابط الدخول")),
        })
      );
    }

    card.appendChild(mk("div", { class: "auth-divider", text: L("or with email", "أو بالبريد الإلكتروني") }));
    card.appendChild(statusBox);

    // Form body
    const nameInput = mk("input", {
      type: "text",
      autocomplete: "name",
      dir: "auto",
      placeholder: L("Your full name", "الاسم الكامل"),
    });
    const emailInput = mk("input", {
      type: "email",
      autocomplete: "email",
      dir: "ltr",
      placeholder: "name@example.com",
      required: true,
    });
    const passInput = mk("input", {
      type: "password",
      autocomplete: state.authMode === "signup" ? "new-password" : "current-password",
      dir: "ltr",
      placeholder: "••••••••",
      required: state.authMode !== "reset",
    });

    const submitBtn = mk("button", {
      type: "submit",
      class: "btn btn-primary",
      style: "width:100%;justify-content:center;padding:11px 16px;font-size:14px;",
      text:
        state.authMode === "signup"
          ? L("Create Account & Enter", "إنشاء الحساب والدخول")
          : state.authMode === "reset"
            ? L("Send Password Reset Email", "إرسال رابط استعادة كلمة المرور")
            : L("Sign In to Workspace", "تسجيل الدخول إلى مساحة العمل"),
    });

    const form = mk("form", {
      class: "auth-form",
      onSubmit: async (ev) => {
        ev.preventDefault();
        setStatus("", "info");
        if (!requireTermsAgreed()) return;
        submitBtn.disabled = true;
        try {
          const email = emailInput.value.trim();
          const pass = passInput.value;
          if (state.authMode === "reset") {
            const res = await api().authResetPassword(email);
            if (res && res.ok) {
              setStatus(
                L("Password reset link sent to ", "تم إرسال رابط استعادة كلمة المرور إلى ") + email,
                "success"
              );
            } else {
              setStatus((res && res.error) || L("Reset failed", "فشل إرسال الرابط"), "error");
            }
          } else if (state.authMode === "signup") {
            const res = await api().authSignup(email, pass, nameInput.value.trim(), true);
            if (res && res.ok && res.auth) {
              onSignedInSuccess(res.auth);
            } else {
              setStatus((res && res.error) || L("Sign up failed", "فشل إنشاء الحساب"), "error");
            }
          } else {
            const res = await api().authLogin(email, pass, true);
            if (res && res.ok && res.auth) {
              onSignedInSuccess(res.auth);
            } else {
              setStatus((res && res.error) || L("Sign in failed", "فشل تسجيل الدخول"), "error");
            }
          }
        } catch (err) {
          setStatus(String(err.message || err), "error");
        } finally {
          submitBtn.disabled = false;
        }
      },
    });

    if (state.authMode === "signup") {
      form.appendChild(
        mk("div", { class: "auth-field" }, [
          mk("label", { text: L("Display Name", "الاسم الظاهر") }),
          nameInput,
        ])
      );
    }
    form.appendChild(
      mk("div", { class: "auth-field" }, [
        mk("label", { text: L("Email Address", "البريد الإلكتروني") }),
        emailInput,
      ])
    );
    if (state.authMode !== "reset") {
      form.appendChild(
        mk("div", { class: "auth-field" }, [
          mk("label", { text: L("Password", "كلمة المرور") }),
          passInput,
        ])
      );
      form.appendChild(termsBox);
    }
    form.appendChild(submitBtn);
    card.appendChild(form);

    if (state.authMode === "signin") {
      card.appendChild(
        mk("button", {
          type: "button",
          class: "auth-link-btn",
          text: L("Forgot password?", "نسيت كلمة المرور؟"),
          onClick: () => {
            state.authMode = "reset";
            renderAuthGate();
          },
        })
      );
    } else if (state.authMode === "reset") {
      card.appendChild(
        mk("button", {
          type: "button",
          class: "auth-link-btn",
          text: L("← Back to Sign In", "→ العودة لتسجيل الدخول"),
          onClick: () => {
            state.authMode = "signin";
            renderAuthGate();
          },
        })
      );
    }

    gate.appendChild(topbar);
    gate.appendChild(mk("div", { class: "auth-gate-grid" }, [hero, card]));
  }

  function onSignedInSuccess(authStatus) {
    stopPairPolling();
    if (store()) store().set({ auth: authStatus });
    syncAuthGate();
    const email = (authStatus && authStatus.user && authStatus.user.email) || "";
    toast(
      (isAr() ? "أهلاً بك! تم تسجيل الدخول بنجاح: " : "Welcome! Signed in as ") + email,
      "success"
    );
    // Step 2 convenience: if user has 0 connected AI Chrome accounts, guide them straight to Chrome Sign-In!
    const kpis = (store() && store().get("kpis")) || {};
    if ((kpis.connected_accounts || 0) === 0 && TCC.app && TCC.app.navigate) {
      toast(
        L(
          "Step 2: Link your Google Chrome AI accounts to activate squad chat.",
          "الخطوة 2: اربط حسابات جوجل كروم الآن لتفعيل فريق الذكاء الاصطناعي."
        ),
        "info"
      );
      TCC.app.navigate("login");
    }
  }

  /* ============================================================================
     2. Profile Page (#view-profile)
     ============================================================================ */

  function renderProfile() {
    const container = state.profileEl;
    if (!container) return;
    clearEl(container);
    container.className = "tcc-view portal-view" + (store().get("route") === "profile" ? " active" : "");

    const auth = (store() && store().get("auth")) || {};
    const user = auth.user || {};
    const plan = auth.plan || {};
    const limits = plan.limits || {};
    const kpis = (store() && store().get("kpis")) || {};
    const accounts = (store() && store().get("accounts")) || [];
    const devices = Array.isArray(auth.devices) ? auth.devices : [];
    const portalUrl = auth.portal_url || "https://github.com/bdalnbyasma268-sketch/nenkore";
    const userPortalUrl = auth.user_portal_url || portalUrl + "/portal/";
    const upgradeUrl = auth.upgrade_url || portalUrl + "/upgrade/";
    const adminUrl = auth.admin_url || portalUrl + "/account";
    const plansCatalog = Array.isArray(auth.plans_catalog) && auth.plans_catalog.length ? auth.plans_catalog : [];

    const wrap = mk("div", { class: "portal-container" });

    // Clean Symmetrical Page Header
    wrap.appendChild(
      mk("div", { class: "portal-page-header" }, [
        mk("div", {}, [
          mk("h1", { text: L("Account & Subscription", "الملف الشخصي والباقات") }),
          mk("p", {
            text: L(
              "Manage your NenKore cloud account, subscription plan, coupons, linked PCs, and Chrome AI accounts.",
              "إدارة حسابك السحابي في NenKore والباقة والكوبونات والأجهزة المربوطة وحسابات كروم للذكاء الاصطناعي."
            ),
          }),
        ]),
        mk("div", { class: "portal-form-row" }, [
          mk("button", {
            type: "button",
            class: "btn btn-sm",
            text: L("Sync Cloud", "مزامنة السحابة"),
            onClick: async () => {
              try {
                const res = await api().syncProfile();
                if (res && res.auth) {
                  store().set({ auth: res.auth });
                  renderProfile();
                  toast(L("Profile & plan synced with cloud", "تمت مزامنة الملف والخطة مع السحابة"), "success");
                }
              } catch (err) {
                toast(String(err.message || err), "error");
              }
            },
          }),
          auth.is_admin
            ? mk("a", {
                href: adminUrl,
                target: "_blank",
                rel: "noopener",
                class: "btn btn-primary btn-sm",
                text: L("Admin Dashboard ↗", "لوحة الأدمن ↗"),
              })
            : null,
          mk("button", {
            type: "button",
            class: "btn btn-sm btn-danger",
            text: L("Sign Out", "تسجيل الخروج"),
            onClick: async () => {
              try {
                const res = await api().authLogout();
                if (res && res.auth) store().set({ auth: res.auth });
                syncAuthGate();
                toast(L("Signed out", "تم تسجيل الخروج"), "info");
              } catch (err) {
                toast(String(err.message || err), "error");
              }
            },
          }),
        ]),
      ])
    );

    // Admin / System banners
    if (auth.gate_blocked && auth.gate_reason) {
      wrap.appendChild(
        mk("div", { class: "portal-banner portal-banner--warn" }, [
          mk("strong", { text: "⚠ " + auth.gate_reason }),
        ])
      );
    }
    if (auth.banner_message || auth.user_message || auth.announcement) {
      const msg = auth.user_message || auth.banner_message || auth.announcement;
      wrap.appendChild(
        mk("div", { class: "portal-banner" }, [
          mk("span", { dir: "auto", text: "📢 " + msg }),
          mk("a", {
            href: userPortalUrl,
            target: "_blank",
            rel: "noopener",
            class: "btn btn-sm",
            text: L("Open Account Portal", "فتح البوابة السحابية"),
          }),
        ])
      );
    }

    // Profile Identity & Entitlements Strip
    const avatarEl = mk("div", { class: "profile-avatar" });
    if (user.photo) {
      avatarEl.appendChild(mk("img", { src: user.photo, alt: user.display_name || "" }));
    } else {
      avatarEl.textContent = initialsOf(user.display_name, user.email);
    }

    const activePlanId = String(plan.plan_id || (plan.tier === "pro" ? "pro" : "free"));
    const tierLabel =
      (isAr() ? plan.name_ar : plan.name_en) ||
      (plan.tier === "pro" ? (plan.trial ? "Pro (Trial)" : "Pro") : "Free");

    const heroCard = mk("div", { class: "portal-hero-card" }, [
      mk("div", { class: "profile-identity" }, [
        avatarEl,
        mk("div", { class: "profile-meta" }, [
          mk("div", { class: "profile-name-row" }, [
            mk("h2", { dir: "auto", text: user.display_name || L("Signed-in User", "مستخدم مسجّل") }),
            mk("span", {
              class: "badge " + (plan.tier === "pro" ? "badge-success" : "badge-info"),
              text: tierLabel,
            }),
            auth.is_admin ? mk("span", { class: "badge badge-warning", text: L("Admin", "مدير النظام") }) : null,
          ]),
          mk("div", { class: "profile-email", dir: "ltr", text: user.email || "—" }),
          mk("div", {
            class: "profile-uid",
            dir: "ltr",
            text: `UID: ${user.uid || "—"} · PC: ${user.device_id || "—"}`,
          }),
        ]),
      ]),
      mk("div", { class: "portal-kpi-row", style: "min-width:280px;" }, [
        mk("div", { class: "portal-kpi" }, [
          mk("span", { class: "portal-kpi-label", text: L("Valid Until", "صالحة حتى") }),
          mk("span", { class: "portal-kpi-val", text: plan.pro_until ? formatDate(plan.pro_until) : L("Free Forever", "مجاني دائماً") }),
        ]),
        mk("div", { class: "portal-kpi" }, [
          mk("span", { class: "portal-kpi-label", text: L("Max Devices", "حد الأجهزة") }),
          mk("span", { class: "portal-kpi-val", text: String(limits.maxDevices || 1) }),
        ]),
      ]),
    ]);
    wrap.appendChild(heroCard);

    // Exact 3-Column NenKore Plans Catalog (Free / Plus / Pro) + Monthly/Yearly Switch + Coupon
    const plansSection = mk("div", { class: "portal-card" });
    const cycleSwitch = mk("div", { class: "cycle-switch" }, [
      mk("button", {
        type: "button",
        class: "cycle-btn" + (state.billingCycle === "monthly" ? " is-active" : ""),
        text: L("Monthly", "شهري"),
        onClick: () => {
          state.billingCycle = "monthly";
          renderProfile();
        },
      }),
      mk("button", {
        type: "button",
        class: "cycle-btn" + (state.billingCycle === "yearly" ? " is-active" : ""),
        text: L("Yearly · Save 20%", "سنوي · وفّر 20%"),
        onClick: () => {
          state.billingCycle = "yearly";
          renderProfile();
        },
      }),
    ]);

    plansSection.appendChild(
      mk("div", { class: "plans-header-row" }, [
        mk("div", {}, [
          mk("h3", { style: "margin:0;", text: L("NenKore Plans", "باقات NenKore") }),
          mk("div", {
            class: "portal-list-sub",
            text: L(
              "Start free or upgrade for fixed links, live screen control, and up to 8 devices.",
              "ابدأ مجاناً أو قم بالترقية للحصول على رابط ثابت، بث الشاشة، وحتى 8 أجهزة."
            ),
          }),
        ]),
        cycleSwitch,
      ])
    );

    const plansGrid = mk("div", { class: "plans-grid-3" });
    plansCatalog.forEach((pl) => {
      const isCurrent = pl.id === activePlanId;
      const isYearly = state.billingCycle === "yearly";
      const price = isYearly ? Number(pl.priceYearly || 0) : Number(pl.priceMonthly || 0);
      const currency = pl.currency === "USD" ? "$" : (pl.currency || "$") + " ";
      const priceStr = price <= 0 ? (isAr() ? "مجاناً" : "$0") : `${currency}${price % 1 === 0 ? price : price.toFixed(1)}`;
      const periodStr = price <= 0 ? "" : isYearly ? L("/ year", "/ سنوياً") : L("/ month", "/ شهرياً");
      const feats = isAr()
        ? (Array.isArray(pl.featuresAr) && pl.featuresAr.length ? pl.featuresAr : pl.featuresEn || [])
        : (Array.isArray(pl.featuresEn) && pl.featuresEn.length ? pl.featuresEn : pl.featuresAr || []);

      const badgeNode = isCurrent
        ? mk("span", { class: "badge badge-success", text: L("Current", "باقتك الحالية") })
        : pl.popular
          ? mk("span", { class: "badge badge-info", text: L("Popular", "الأكثر شيوعاً") })
          : null;

      const cardCls =
        "plan-tier-card" + (pl.popular ? " is-popular" : "") + (isCurrent ? " is-current" : "");
      plansGrid.appendChild(
        mk("div", { class: cardCls }, [
          mk("div", { class: "plan-tier-top" }, [
            mk("h4", { text: isAr() ? (pl.nameAr || pl.name) : (pl.nameEn || pl.name) }),
            badgeNode,
          ]),
          mk("div", { class: "plan-tier-price" }, [
            mk("strong", { text: priceStr }),
            periodStr ? mk("span", { text: periodStr }) : null,
          ]),
          pl.trialDays > 0
            ? mk("div", {
                class: "plan-tier-trial",
                text: isAr() ? `تجربة مجانية ${pl.trialDays} أيام بدون بطاقة` : `${pl.trialDays}-day free trial · no card`,
              })
            : mk("div", { class: "portal-list-sub", text: L("Free forever", "مجاني مدى الحياة") }),
          mk(
            "ul",
            { class: "plan-tier-features" },
            feats.map((f) => mk("li", { text: String(f) }))
          ),
          isCurrent
            ? mk("button", {
                type: "button",
                class: "btn btn-sm plan-tier-cta",
                disabled: true,
                text: L("Active Plan", "الباقة المفعّلة"),
              })
            : price <= 0
              ? mk("a", {
                  href: userPortalUrl,
                  target: "_blank",
                  rel: "noopener",
                  class: "btn btn-sm plan-tier-cta",
                  text: L("Manage Account", "إدارة الحساب"),
                })
              : mk("a", {
                  href: `${upgradeUrl}?plan=${encodeURIComponent(pl.id)}&cycle=${state.billingCycle}`,
                  target: "_blank",
                  rel: "noopener",
                  class: "btn " + (pl.popular ? "btn-primary " : "") + "btn-sm plan-tier-cta",
                  text: pl.trialDays > 0 ? L("Try Free / Subscribe ↗", "جرّب مجاناً أو اشترك ↗") : L("Upgrade Now ↗", "اشترك الآن ↗"),
                }),
        ])
      );
    });
    plansSection.appendChild(plansGrid);

    const couponInput = mk("input", {
      type: "text",
      dir: "ltr",
      placeholder: L("Have a coupon code? Enter it here…", "عندك كود كوبون؟ اكتبه هنا…"),
    });
    const couponBtn = mk("button", {
      type: "button",
      class: "btn btn-primary btn-sm",
      text: L("Redeem Coupon", "تفعيل الكوبون"),
      onClick: async () => {
        const code = couponInput.value.trim();
        if (!code) return;
        couponBtn.disabled = true;
        try {
          const res = await api().redeemCoupon(code);
          if (res && res.ok) {
            couponInput.value = "";
            if (res.auth) store().set({ auth: res.auth });
            renderProfile();
            toast(L("Coupon redeemed!", "تم تفعيل الكوبون بنجاح!"), "success");
          }
        } catch (err) {
          toast(String(err.message || err), "error");
        } finally {
          couponBtn.disabled = false;
        }
      },
    });
    plansSection.appendChild(mk("div", { class: "portal-form-row" }, [couponInput, couponBtn]));
    plansSection.appendChild(
      mk("div", { class: "plan-pay-methods" }, [
        mk("span", { text: L("Supported payments:", "طرق الدفع المتاحة:") }),
        mk("span", { class: "plan-pay-chip", text: "PayPal & Cards" }),
        mk("span", { class: "plan-pay-chip", text: L("Vodafone Cash", "فودافون كاش") }),
        mk("span", { class: "plan-pay-chip", text: L("InstaPay", "إنستاباي") }),
        mk("span", { class: "plan-pay-chip", text: L("Fawry", "فوري") }),
      ])
    );
    wrap.appendChild(plansSection);

    const nameEditInput = mk("input", {
      type: "text",
      dir: "auto",
      value: user.display_name || "",
      placeholder: L("Display name", "الاسم الظاهر"),
    });
    const saveNameBtn = mk("button", {
      type: "button",
      class: "btn btn-primary btn-sm",
      text: L("Save Name", "حفظ الاسم"),
      onClick: async () => {
        saveNameBtn.disabled = true;
        try {
          const res = await api().updateProfile({ display_name: nameEditInput.value.trim() });
          if (res && res.auth) {
            store().set({ auth: res.auth });
            updateTopbarProfileChip();
            renderProfile();
            toast(L("Profile updated", "تم تحديث الملف الشخصي"), "success");
          }
        } catch (err) {
          toast(String(err.message || err), "error");
        } finally {
          saveNameBtn.disabled = false;
        }
      },
    });

    const editCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Profile & Account Security", "بيانات الحساب والأمان") }),
      ]),
      mk("div", { class: "portal-form-row" }, [nameEditInput, saveNameBtn]),
      mk("div", { class: "portal-form-row" }, [
        mk("button", {
          type: "button",
          class: "btn btn-sm",
          text: L("Send Password Reset Email", "إرسال بريد تغيير كلمة المرور"),
          onClick: async () => {
            if (!user.email) return;
            try {
              await api().authResetPassword(user.email);
              toast(L("Password reset email sent to ", "تم إرسال رابط تغيير كلمة المرور إلى ") + user.email, "success");
            } catch (err) {
              toast(String(err.message || err), "error");
            }
          },
        }),
        mk("button", {
          type: "button",
          class: "btn btn-sm",
          text: L("Open Remote Control", "إعدادات التحكم عن بُعد"),
          onClick: () => TCC.app && TCC.app.navigate && TCC.app.navigate("remote"),
        }),
      ]),
      mk("div", { class: "portal-list-sub" }, [
        auth.sync_status && auth.sync_status.last
          ? L("Last cloud sync: ", "آخر مزامنة سحابية: ") + formatDate(auth.sync_status.last)
          : L("Cloud sync runs automatically every 3 minutes.", "تتم المزامنة السحابية تلقائياً كل 3 دقائق."),
      ]),
    ]);

    // Linked PCs + Step-2 AI Chrome Accounts Summary
    const devicesList = mk("div", { class: "portal-list" });
    if (!devices.length) {
      devicesList.appendChild(
        mk("div", {
          class: "portal-list-sub",
          text: L("This computer will appear here after your first cloud sync.", "سيظهر هذا الكمبيوتر هنا بعد أول مزامنة سحابية."),
        })
      );
    } else {
      devices.forEach((d) => {
        devicesList.appendChild(
          mk("div", { class: "portal-list-row" }, [
            mk("div", {}, [
              mk("strong", { text: d.name || d.id }),
              d.is_current ? mk("span", { class: "badge badge-success", style: "margin-inline-start:8px;", text: L("This PC", "هذا الجهاز") }) : null,
              mk("div", { class: "portal-list-sub", text: `${d.os || "Linux"} · v${d.version || "—"} · ${d.tunnel_mode || "quick"}` }),
            ]),
            mk("span", { class: "portal-list-sub", text: formatDate(d.last_seen) }),
          ])
        );
      });
    }

    const devicesCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Linked Computers", "أجهزة الكمبيوتر المربوطة") }),
        mk("span", { class: "badge", text: `${devices.length} / ${limits.maxDevices || 1}` }),
      ]),
      devicesList,
    ]);

    const aiCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Step 2: Connected AI & Squad Accounts", "الخطوة 2: حسابات الذكاء الاصطناعي والفريق") }),
        mk("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          text: L("Manage Chrome Accounts", "ربط حسابات كروم"),
          onClick: () => TCC.app && TCC.app.navigate && TCC.app.navigate("login"),
        }),
      ]),
      mk("div", { class: "portal-kpi-row" }, [
        mk("div", { class: "portal-kpi" }, [
          mk("span", { class: "portal-kpi-label", text: L("Connected AI Accounts", "حسابات AI المتصلة") }),
          mk("span", { class: "portal-kpi-val", text: `${kpis.connected_accounts || 0} / ${kpis.total_accounts || accounts.length}` }),
        ]),
        mk("div", { class: "portal-kpi" }, [
          mk("span", { class: "portal-kpi-label", text: L("Avg Gemini Weekly", "متوسط كوتا Gemini") }),
          mk("span", { class: "portal-kpi-val", text: kpis.avg_gemini_weekly != null ? `${kpis.avg_gemini_weekly}%` : "—" }),
        ]),
      ]),
      mk("div", {
        class: "portal-list-sub",
        text: L(
          "Your main app account above is separate from your Google Chrome AI squad accounts. Link or switch AI accounts anytime.",
          "حسابك الأساسي في البرنامج منفصل عن حسابات جوجل كروم الخاصة بفريق الذكاء الاصطناعي، ويمكنك إدارتها في أي وقت."
        ),
      }),
    ]);

    wrap.appendChild(mk("div", { class: "portal-grid-2" }, [editCard, aiCard]));
    wrap.appendChild(devicesCard);
    container.appendChild(wrap);
  }

  /* ============================================================================
     3. Remote Control & Cloud Portal Page (#view-remote)
     ============================================================================ */

  function renderRemote() {
    const container = state.remoteEl;
    if (!container) return;
    clearEl(container);
    container.className = "tcc-view portal-view" + (store().get("route") === "remote" ? " active" : "");

    const rem = (store() && store().get("remoteStatus")) || {};
    const auth = (store() && store().get("auth")) || {};
    const running = Boolean(rem.running);
    const devices = Array.isArray(rem.devices) ? rem.devices : [];
    const portalUrl = auth.portal_url || "https://github.com/bdalnbyasma268-sketch/nenkore";
    const userPortalUrl = auth.user_portal_url || portalUrl + "/portal/";
    const adminUrl = auth.admin_url || portalUrl + "/account";

    const wrap = mk("div", { class: "portal-container" });

    // Top Master Control Card
    const masterBtn = mk("button", {
      type: "button",
      class: running ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm",
      text: running ? L("Disable Remote Control", "إيقاف التحكم عن بُعد") : L("Enable Remote Control", "تفعيل التحكم عن بُعد"),
      onClick: async () => {
        masterBtn.disabled = true;
        try {
          const res = running ? await api().disableRemote() : await api().enableRemote({});
          if (res) {
            store().set({ remoteStatus: res });
            renderRemote();
            toast(
              running
                ? L("Remote Control stopped", "تم إيقاف التحكم عن بُعد")
                : L("Remote Control is now LIVE!", "التحكم عن بُعد يعمل الآن!"),
              running ? "info" : "success"
            );
          }
        } catch (err) {
          toast(String(err.message || err), "error");
        } finally {
          masterBtn.disabled = false;
        }
      },
    });

    wrap.appendChild(
      mk("div", { class: "portal-hero-card" }, [
        mk("div", { class: "profile-meta" }, [
          mk("div", { class: "profile-name-row" }, [
            mk("h2", { text: L("Phone Remote Control & Live Screen", "التحكم عن بُعد من الموبايل والبث الحي للشاشة") }),
            mk("span", {
              class: "badge " + (running ? "badge-success" : "badge"),
              text: running ? L("Live", "نشط الآن") : L("Off (Opt-In)", "متوقف (اختياري)"),
            }),
          ]),
          mk("div", {
            class: "portal-list-sub",
            text: L(
              "Type /remote-control in chat anytime, or toggle here to start the password-protected mobile PWA, Cloudflare tunnel & live desktop screen.",
              "اكتب /remote-control داخل المحادثة في أي وقت أو فعّل من هنا لتشغيل واجهة الموبايل المحمية بكلمة مرور ورابط Cloudflare والبث المباشر للشاشة."
            ),
          }),
        ]),
        mk("div", { class: "portal-form-row" }, [
          masterBtn,
          running
            ? mk("button", {
                type: "button",
                class: "btn btn-sm",
                text: L("Rotate Link", "رابط جديد"),
                onClick: async () => {
                  try {
                    const res = await api().rotateRemoteLink();
                    if (res) {
                      store().set({ remoteStatus: res });
                      renderRemote();
                      toast(L("Generated fresh tunnel link", "تم توليد رابط جديد"), "success");
                    }
                  } catch (err) {
                    toast(String(err.message || err), "error");
                  }
                },
              })
            : null,
        ]),
      ])
    );

    if (rem.last_error) {
      wrap.appendChild(
        mk("div", { class: "portal-banner portal-banner--warn" }, [
          mk("span", { text: "⚠ " + rem.last_error }),
        ])
      );
    }

    // QR Code & Links Card (when enabled/running)
    const qrCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Mobile Connection & QR Code", "رابط الموبايل ورمز QR") }),
        mk("span", {
          class: "badge",
          text: `${L("Port", "المنفذ")}: ${rem.port || 8785} · ${rem.tunnel_mode || "none"}`,
        }),
      ]),
    ]);

    if (!running) {
      qrCard.appendChild(
        mk("div", {
          class: "portal-list-sub",
          text: L(
            "Enable Remote Control above (or type /remote-control in Chat) to launch the gateway and display your QR code.",
            "فعّل التحكم عن بُعد من الزر بالأعلى (أو اكتب /remote-control في الشات) لبدء البوابة وعرض رمز QR."
          ),
        })
      );
    } else {
      const qrBox = mk("div", { class: "remote-qr-box" });
      if (rem.qr_svg) {
        qrBox.appendChild(
          mk("img", {
            alt: "Remote QR Code",
            src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(rem.qr_svg),
          })
        );
      } else {
        qrBox.appendChild(mk("span", { class: "portal-list-sub", text: L("QR unavailable", "QR غير متاح") }));
      }

      const linksCol = mk("div", { class: "remote-links-col" });
      if (rem.public_url) {
        linksCol.appendChild(
          mk("div", { class: "remote-url-box" }, [
            mk("code", { text: rem.public_url }),
            mk("button", {
              type: "button",
              class: "btn btn-sm",
              text: L("Copy", "نسخ"),
              onClick: () => copyStr(rem.public_url, L("Copied public URL", "تم نسخ الرابط العام")),
            }),
          ])
        );
      }
      if (rem.lan_url) {
        linksCol.appendChild(
          mk("div", { class: "remote-url-box" }, [
            mk("code", { text: rem.lan_url }),
            mk("button", {
              type: "button",
              class: "btn btn-sm",
              text: L("Copy LAN", "نسخ المحلي"),
              onClick: () => copyStr(rem.lan_url, L("Copied LAN URL", "تم نسخ رابط الشبكة المحلية")),
            }),
          ])
        );
      }
      linksCol.appendChild(
        mk("div", {
          class: "portal-list-sub",
          text: rem.has_password
            ? L(
                "🔒 Password is saved permanently & Remote Control auto-resumes on every app restart. Scan QR to connect.",
                "🔒 كلمة المرور محفوظة دائماً، والتحكم عن بُعد يشتغل تلقائياً بعد قفل البرنامج وإعادة تشغيله. امسح رمز QR للاتصال."
              )
            : L(
                "⚠ Set a mobile password once below (>=8 chars); it stays saved permanently.",
                "⚠ عيّن كلمة مرور للموبايل مرة واحدة بالأسفل (8 أحرف+) وستظل محفوظة دائماً."
              ),
        })
      );
      qrCard.appendChild(mk("div", { class: "remote-qr-layout" }, [qrBox, linksCol]));
    }
    wrap.appendChild(qrCard);

    // Security & Live Screen Controls | Connected Phones
    const pwInput = mk("input", {
      type: "password",
      dir: "ltr",
      placeholder: rem.has_password
        ? L("Password saved ✓ (enter new password only to change)", "كلمة المرور محفوظة ✓ (اكتب كلمة جديدة للتغيير فقط)")
        : L("Set mobile password once (min 8 chars)", "عيّن كلمة مرور الموبايل مرة واحدة (8 أحرف+)"),
    });
    const savePwBtn = mk("button", {
      type: "button",
      class: "btn btn-primary btn-sm",
      text: rem.has_password ? L("Change Password", "تغيير كلمة المرور") : L("Save Password", "حفظ كلمة المرور"),
      onClick: async () => {
        const pw = pwInput.value;
        if (pw.length < 8) {
          toast(L("Password must be at least 8 characters.", "كلمة المرور يجب أن تكون 8 أحرف على الأقل."), "warning");
          return;
        }
        savePwBtn.disabled = true;
        try {
          const res = await api().setRemotePassword(pw);
          if (res) {
            pwInput.value = "";
            store().set({ remoteStatus: res });
            renderRemote();
            toast(L("Remote password saved (scrypt hashed)", "تم حفظ كلمة مرور التحكم عن بُعد بأمان"), "success");
          }
        } catch (err) {
          toast(String(err.message || err), "error");
        } finally {
          savePwBtn.disabled = false;
        }
      },
    });

    const screenChk = mk("input", {
      type: "checkbox",
      checked: Boolean(rem.screen_control_enabled),
      onChange: async () => {
        try {
          const res = await api().saveRemoteConfig({ screen_control_enabled: screenChk.checked });
          if (res) store().set({ remoteStatus: res });
          toast(
            screenChk.checked
              ? L("Tap-to-Click / Keyboard enabled on live screen", "تم تفعيل اللمس والكتابة على الشاشة المباشرة")
              : L("Live screen set to view-only", "الشاشة المباشرة للعرض فقط الآن"),
            "info"
          );
        } catch (err) {
          toast(String(err.message || err), "error");
        }
      },
    });

    const ntfyInput = mk("input", {
      type: "text",
      dir: "ltr",
      value: rem.ntfy_topic || "",
      placeholder: "ntfy topic (e.g. nenkore-alerts)",
    });
    const saveNtfyBtn = mk("button", {
      type: "button",
      class: "btn btn-sm",
      text: L("Save ntfy", "حفظ الإشعار"),
      onClick: async () => {
        try {
          const res = await api().saveRemoteConfig({ ntfy_topic: ntfyInput.value.trim() });
          if (res) store().set({ remoteStatus: res });
          toast(L("Saved ntfy notification topic", "تم حفظ قناة إشعارات ntfy"), "success");
        } catch (err) {
          toast(String(err.message || err), "error");
        }
      },
    });

    const securityCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Security, Live Screen & Alerts", "الأمان، الشاشة المباشرة والإشعارات") }),
        mk("span", {
          class: "badge " + (rem.has_password ? "badge-success" : "badge-warning"),
          text: rem.has_password ? L("Password Set", "محمي بكلمة مرور") : L("No Password", "بدون كلمة مرور"),
        }),
      ]),
      mk("div", { class: "portal-form-row" }, [pwInput, savePwBtn]),
      mk("label", { class: "portal-list-row portal-toggle-row" }, [
        mk("span", { text: L("Allow remote Tap-to-Click & Keyboard input on Live Screen", "السماح بالنقر والكتابة من الموبايل على شاشة الكمبيوتر") }),
        screenChk,
      ]),
      mk("div", { class: "portal-form-row" }, [ntfyInput, saveNtfyBtn]),
    ]);

    const devList = mk("div", { class: "portal-list" });
    if (!devices.length) {
      devList.appendChild(
        mk("div", {
          class: "portal-list-sub",
          text: L("No phones signed in yet.", "لا توجد هواتف متصلة حالياً."),
        })
      );
    } else {
      devices.forEach((d) => {
        devList.appendChild(
          mk("div", { class: "portal-list-row" }, [
            mk("div", {}, [
              mk("strong", { text: d.label || "Phone" }),
              mk("div", { class: "portal-list-sub", dir: "ltr", text: d.ip || "" }),
            ]),
            mk("span", { class: "portal-list-sub", text: formatDate(d.last_seen) }),
          ])
        );
      });
    }

    const phonesCard = mk("div", { class: "portal-card" }, [
      mk("div", { class: "portal-card-head" }, [
        mk("h3", { text: L("Connected Mobile Devices", "الهواتف المتصلة") }),
        mk("button", {
          type: "button",
          class: "btn btn-sm btn-danger",
          text: L("Logout All Phones", "فصل كل الهواتف"),
          disabled: !devices.length,
          onClick: async () => {
            try {
              const res = await api().logoutAllRemoteDevices();
              if (res) {
                store().set({ remoteStatus: res });
                renderRemote();
                toast(L("All mobile sessions revoked", "تم فصل جميع الهواتف"), "info");
              }
            } catch (err) {
              toast(String(err.message || err), "error");
            }
          },
        }),
      ]),
      devList,
    ]);

    wrap.appendChild(mk("div", { class: "portal-grid-2" }, [securityCard, phonesCard]));

    // AgRemote Admin Dashboard Integration Card
    const adminBody = mk("div", { class: "portal-list" });
    if (auth.is_admin) {
      const uid = (auth.user && auth.user.uid) || "";
      if (state.adminLoadedFor !== uid && api().getAdminOverview) {
        state.adminLoadedFor = uid;
        api()
          .getAdminOverview()
          .then((ov) => {
            state.adminOverview = ov;
            if (store().get("route") === "remote") renderRemote();
          })
          .catch(() => {});
      }
      const ov = state.adminOverview;
      if (ov && ov.is_admin) {
        const rev = ov.revenue || {};
        const pending = Array.isArray(ov.pending_payments) ? ov.pending_payments : [];
        adminBody.appendChild(
          mk("div", { class: "portal-kpi-row" }, [
            mk("div", { class: "portal-kpi" }, [
              mk("span", { class: "portal-kpi-label", text: L("Pending Payments", "مدفوعات بانتظار المراجعة") }),
              mk("span", { class: "portal-kpi-val", text: String(pending.length) }),
            ]),
            mk("div", { class: "portal-kpi" }, [
              mk("span", { class: "portal-kpi-label", text: L("Total Revenue", "إجمالي الإيرادات") }),
              mk("span", {
                class: "portal-kpi-val",
                text: rev.total != null ? String(rev.total) : (rev.totalRevenue != null ? String(rev.totalRevenue) : "—"),
              }),
            ]),
            mk("div", { class: "portal-kpi" }, [
              mk("span", { class: "portal-kpi-label", text: L("Linked PCs", "الأجهزة المسجلة") }),
              mk("span", { class: "portal-kpi-val", text: String((auth.devices || []).length) }),
            ]),
          ])
        );
      } else {
        adminBody.appendChild(
          mk("div", {
            class: "portal-list-sub",
            text: L("Admin account detected — click Open Admin Dashboard to manage users, plans, coupons & banners.", "حساب أدمن مفعّل — اضغط فتح لوحة الأدمن لإدارة المستخدمين والخطط والكوبونات واللافتات."),
          })
        );
      }
    } else {
      adminBody.appendChild(
        mk("div", {
          class: "portal-list-sub",
          text: L(
            "Connected to your Cloud Account Portal. Open the web portal to view your online computers, manage plans, or open Admin tools if granted.",
            "متصل بالبوابة السحابية لحسابك. افتح البوابة لإدارة أجهزتك وخططك أو لوحة الأدمن إذا كان حسابك مديراً."
          ),
        })
      );
    }

    wrap.appendChild(
      mk("div", { class: "portal-card" }, [
        mk("div", { class: "portal-card-head" }, [
          mk("h3", { text: L("Cloud Portal & Admin Dashboard", "البوابة السحابية ولوحة الأدمن") }),
          mk("div", { class: "portal-form-row" }, [
            mk("a", {
              href: userPortalUrl,
              target: "_blank",
              rel: "noopener",
              class: "btn btn-sm",
              text: L("User Portal ↗", "بوابة المستخدم ↗"),
            }),
            mk("a", {
              href: adminUrl,
              target: "_blank",
              rel: "noopener",
              class: "btn btn-primary btn-sm",
              text: L("Admin Dashboard ↗", "لوحة الأدمن ↗"),
            }),
          ]),
        ]),
        adminBody,
      ])
    );

    container.appendChild(wrap);
  }

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    if (evt.type === "auth_updated" && evt.data) {
      if (store()) store().set({ auth: evt.data });
      syncAuthGate();
      if (store() && store().get("route") === "profile") renderProfile();
      if (store() && store().get("route") === "remote") renderRemote();
    } else if (evt.type === "remote_status" && evt.data) {
      if (store()) store().set({ remoteStatus: evt.data });
      if (store() && store().get("route") === "remote") renderRemote();
    }
  }

  function init(els) {
    state.gateEl = (els && els.gate) || document.getElementById("tcc-auth-gate");
    state.profileEl = (els && els.profile) || document.getElementById("view-profile");
    state.remoteEl = (els && els.remote) || document.getElementById("view-remote");
  }

  TCC.portal = {
    init,
    syncAuthGate,
    renderAuthGate,
    renderProfile,
    renderRemote,
    updateTopbarProfileChip,
    handleWsEvent,
  };
})();
