/* tonytak Control Center — Antigravity Chat Canvas, Subagent Cards, Composer & Team View */
(function () {
  "use strict";

  window.TCC = window.TCC || {};

  /* ========================================================================
     1. Static Icons (hardcoded safe SVG constants — zero user interpolation)
     ======================================================================== */

  var ICONS = {
    send:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<line x1="12" y1="19" x2="12" y2="5"></line><polyline points="5 12 12 5 19 12"></polyline></svg>',
    stop:
      '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">' +
      '<rect x="6" y="6" width="12" height="12" rx="2"></rect></svg>',
    chevron:
      '<svg class="tool-step-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="9 18 15 12 9 6"></polyline></svg>',
    check:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="20 6 9 17 4 12"></polyline></svg>',
    error:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="12" cy="12" r="9"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>',
    file:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>',
    terminal:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line></svg>',
    edit:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg>',
    search:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>',
    copy:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>',
    spark:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"></path></svg>',
    brain:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"></path></svg>',
    link:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path>' +
      '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path></svg>',
    arrowDown:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<line x1="12" y1="5" x2="12" y2="19"></line><polyline points="19 12 12 19 5 12"></polyline></svg>',
    users:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle>' +
      '<path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>',
    reply:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<polyline points="9 17 4 12 9 7"></polyline><path d="M20 18v-2a4 4 0 0 0-4-4H4"></path></svg>',
    paperclip:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"></path></svg>',
    mic:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"></path>' +
      '<path d="M19 10v2a7 7 0 0 1-14 0v-2"></path><line x1="12" y1="19" x2="12" y2="23"></line></svg>',
    branch:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<line x1="6" y1="3" x2="6" y2="15"></line><circle cx="18" cy="6" r="3"></circle>' +
      '<circle cx="6" cy="18" r="3"></circle><path d="M18 9a9 9 0 0 1-9 9"></path></svg>',
    folder:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>',
    refresh:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"></path><polyline points="3 3 3 8 8 8"></polyline>' +
      '<path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"></path></svg>',
    download:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline>' +
      '<line x1="12" y1="15" x2="12" y2="3"></line></svg>',
  };

  /* ========================================================================
     2. Constants: Mentions, Slash Commands, Effort Hints, Squad Colors
     ======================================================================== */

  var MENTIONS = [
    { key: "all", label: "@all", desc: "Broadcast to every squad & role" },
    { key: "architect", label: "@architect", desc: "Squad 1 Lead — Architecture & Docs" },
    { key: "docs", label: "@docs", desc: "Squad 1 — Documentation & Specs" },
    { key: "worker_1", label: "@worker_1", desc: "Squad 1 — Member" },
    { key: "frontend", label: "@frontend", desc: "Squad 2 Lead — Engineering & Build" },
    { key: "worker_2", label: "@worker_2", desc: "Squad 2 — Member" },
    { key: "worker_3", label: "@worker_3", desc: "Squad 2 — Member" },
    { key: "worker_7", label: "@worker_7", desc: "Squad 2 — Member" },
    { key: "media_qa", label: "@media_qa", desc: "Squad 3 Lead — Media & QA" },
    { key: "worker_9", label: "@worker_9", desc: "Squad 3 — Member" },
    { key: "worker_10", label: "@worker_10", desc: "Squad 3 — Member" },
    { key: "admin", label: "@admin", desc: "Supreme Commander / Admin" },
    { key: "server", label: "@server", desc: "Control Center Backend" },
  ];

  var SLASH_COMMANDS = [
    { key: "/remote-control", desc: "Start or manage phone Remote Control (QR + tunnel)" },
    { key: "/remote", desc: "Shortcut for /remote-control" },
    { key: "/profile", desc: "Open your Account Profile & Plan" },
    { key: "/new", desc: "Start a fresh conversation draft" },
    { key: "/team", desc: "Open Team & Squad channels" },
    { key: "/models", desc: "Open Models & Thinking Levels" },
    { key: "/accounts", desc: "Open Accounts & Quotas" },
    { key: "/quota", desc: "Toggle Quota & Tokens aux panel" },
    { key: "/refresh", desc: "Refresh account quotas now" },
    { key: "/clear", desc: "Clear canvas into a new draft" },
    { key: "/help", desc: "Show composer shortcuts & commands" },
  ];

  var DEFAULT_EFFORTS = ["low", "medium", "high", "xhigh"];

  var DEFAULT_EFFORT_HINTS = {
    low: "Fastest responses, concise reasoning",
    medium: "Balanced speed and reasoning depth",
    high: "Deep multi-step planning and verification",
    xhigh: "Maximum reasoning depth for hard tasks",
  };

  var STARTER_PROMPTS = [
    {
      title: "Inspect active squad status",
      desc: "Summarize accounts, quota headroom & active workers",
      prompt: "Summarize our connected accounts, available Gemini & Claude quota headroom, and any active squad workers.",
    },
    {
      title: "مراجعة المشروع بالعربي",
      desc: "اختبار سلس لدعم اللغة العربية مع الكود والـ BiDi",
      prompt: "اشرح لي حالة المشروع الحالية بالعربي مع ذكر أسماء الملفات المهمة وخطوات التحقق التالية.",
    },
    {
      title: "Delegate a task to @architect",
      desc: "Draft a clean contract & milestone checklist",
      prompt: "@architect Draft a concise CONTRACT.md checklist and file ownership plan for our next milestone.",
    },
    {
      title: "Run engineering QA review",
      desc: "Check linting, tests, security & edge cases",
      prompt: "Outline a thorough QA verification pass (lint, tests, security checks, and browser audit) before delivery.",
    },
  ];

  var ROLE_COLORS = {
    admin: "#10b981",
    altoy: "#10b981",
    architect: "#38bdf8",
    docs: "#0ea5e9",
    worker_1: "#22d3ee",
    frontend: "#a78bfa",
    worker_2: "#8b5cf6",
    worker_3: "#c084fc",
    worker_7: "#818cf8",
    media_qa: "#f59e0b",
    worker_9: "#fbbf24",
    worker_10: "#fb923c",
    server: "#64748b",
  };

  var SQUAD_MAP = {
    admin: { label: "Admin", cls: "squad-badge--admin" },
    altoy: { label: "Admin", cls: "squad-badge--admin" },
    architect: { label: "Squad 1", cls: "squad-badge--1" },
    docs: { label: "Squad 1", cls: "squad-badge--1" },
    worker_1: { label: "Squad 1", cls: "squad-badge--1" },
    frontend: { label: "Squad 2", cls: "squad-badge--2" },
    worker_2: { label: "Squad 2", cls: "squad-badge--2" },
    worker_3: { label: "Squad 2", cls: "squad-badge--2" },
    worker_7: { label: "Squad 2", cls: "squad-badge--2" },
    media_qa: { label: "Squad 3", cls: "squad-badge--3" },
    worker_9: { label: "Squad 3", cls: "squad-badge--3" },
    worker_10: { label: "Squad 3", cls: "squad-badge--3" },
  };

  var TEAM_MSG_TYPES = ["all", "chat", "task", "handoff", "bug", "status"];

  /* ========================================================================
     3. Module State & Safe Accessors
     ======================================================================== */

  var state = {
    chatContainer: null,
    teamContainer: null,
    scrollEl: null,
    columnEl: null,
    scrollBottomBtn: null,
    globalSubagentDock: null,
    composerInput: null,
    composerHint: null,
    modelBtnLabel: null,
    modelMenu: null,
    effortBtnLabel: null,
    effortMenu: null,
    continueBtn: null,
    actionBtn: null,
    popoverEl: null,
    popoverMode: null, // "mention" | "slash" | null
    popoverItems: [],
    popoverActiveIdx: 0,
    popoverRange: null, // { start, end }
    activeConversation: null,
    messages: [],
    models: [],
    efforts: DEFAULT_EFFORTS.slice(),
    effortHints: Object.assign({}, DEFAULT_EFFORT_HINTS),
    selectedModel: "",
    selectedEffort: "high",
    selectedRole: "auto",
    workingDir: "",
    pendingAttachments: [],
    workspaceBtnLabel: null,
    attachStripEl: null,
    fileInputEl: null,
    roleBtnLabel: null,
    roleMenu: null,
    micBtn: null,
    micLabelEl: null,
    recognition: null,
    mediaRecorder: null,
    mediaStream: null,
    audioChunks: [],
    recordStartedAt: 0,
    recordTimerId: null,
    isRecording: false,
    isTranscribing: false,
    continueSession: true,
    fastMode: true,
    fastBtn: null,
    warmupTimer: null,
    turnPhases: Object.create(null),
    streamingTurnId: null,
    streamingConvId: null,
    streamingMsgId: null,
    turnToMsgId: Object.create(null),
    turnNodes: Object.create(null), // key: msgId or turnId -> { el, bodyEl, metaEl, proseEl, toolsEl, subDockEl, statusEl, cursorEl }
    toolNodes: Object.create(null), // key: toolEventId -> { el, statusEl, verbEl, targetEl, subEl, durEl, outputEl }
    streamBuffers: Object.create(null), // key: msgId -> string
    subagents: Object.create(null), // key: id -> subagent object
    pendingRaf: Object.create(null), // key: msgId -> bool
    subagentTimerId: null,
    isSending: false,
    // Team view state
    teamBuilt: false,
    teamMessages: [],
    teamChannels: [],
    teamActiveChannel: "all",
    teamFilterType: "all",
    teamSearchQuery: "",
    teamReplyTo: null,
    teamEls: {},
  };

  function getStore() { return window.TCC && window.TCC.store; }
  function getApi() { return window.TCC && window.TCC.api; }
  function getMd() { return window.TCC && window.TCC.md; }
  function getDom() { return window.TCC && window.TCC.dom; }

  function toast(msg, kind) {
    var dom = getDom();
    if (dom && typeof dom.toast === "function") {
      dom.toast(msg, kind || "info");
    }
  }

  function makeEl(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      var keys = Object.keys(attrs);
      for (var i = 0; i < keys.length; i++) {
        var k = keys[i];
        var v = attrs[k];
        if (v == null || v === false) continue;
        if (k === "class" || k === "className") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k === "html") node.innerHTML = v; // ONLY for trusted static SVG constants!
        else if (k.indexOf("on") === 0 && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (v === true) {
          node.setAttribute(k, "");
        } else {
          node.setAttribute(k, String(v));
        }
      }
    }
    if (children != null) {
      var list = Array.isArray(children) ? children : [children];
      for (var j = 0; j < list.length; j++) {
        var ch = list[j];
        if (ch == null || ch === false) continue;
        if (typeof ch === "string" || typeof ch === "number") {
          node.appendChild(document.createTextNode(String(ch)));
        } else {
          node.appendChild(ch);
        }
      }
    }
    return node;
  }

  function clearEl(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function formatElapsed(sec) {
    var s = Math.max(0, Math.floor(Number(sec) || 0));
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var rem = s % 60;
    var mm = m < 10 ? "0" + m : String(m);
    var ss = rem < 10 ? "0" + rem : String(rem);
    return h > 0 ? h + ":" + mm + ":" + ss : mm + ":" + ss;
  }

  function formatTokensCompact(n) {
    var num = Number(n);
    if (!isFinite(num) || num < 0) return "0";
    if (num >= 1000000) return (num / 1000000).toFixed(num >= 10000000 ? 1 : 2) + "M";
    if (num >= 1000) return (num / 1000).toFixed(num >= 10000 ? 0 : 1) + "k";
    return String(Math.round(num));
  }

  function formatTimeShort(ts) {
    if (!ts) return "";
    var d = typeof ts === "number" ? new Date(ts < 1e12 ? ts * 1000 : ts) : new Date(ts);
    if (isNaN(d.getTime())) return "";
    var hh = d.getHours();
    var mm = d.getMinutes();
    return (hh < 10 ? "0" + hh : hh) + ":" + (mm < 10 ? "0" + mm : mm);
  }

  function formatRelTime(ts) {
    var dom = getDom();
    if (dom && typeof dom.formatRelativeTime === "function") {
      return dom.formatRelativeTime(ts);
    }
    return formatTimeShort(ts);
  }

  function squadBadgeInfo(role, explicitSquad) {
    var r = String(role || "").toLowerCase();
    if (SQUAD_MAP[r]) return SQUAD_MAP[r];
    var sq = String(explicitSquad || "").toLowerCase();
    if (sq.indexOf("1") !== -1) return { label: "Squad 1", cls: "squad-badge--1" };
    if (sq.indexOf("2") !== -1) return { label: "Squad 2", cls: "squad-badge--2" };
    if (sq.indexOf("3") !== -1) return { label: "Squad 3", cls: "squad-badge--3" };
    if (sq.indexOf("admin") !== -1 || sq.indexOf("command") !== -1) {
      return { label: "Admin", cls: "squad-badge--admin" };
    }
    if (explicitSquad) return { label: explicitSquad, cls: "squad-badge--1" };
    return null;
  }

  function roleAvatarColor(role) {
    var r = String(role || "").toLowerCase();
    if (ROLE_COLORS[r]) return ROLE_COLORS[r];
    var palette = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#f472b6", "#60a5fa"];
    var hash = 0;
    for (var i = 0; i < r.length; i++) hash = (hash * 31 + r.charCodeAt(i)) >>> 0;
    return palette[hash % palette.length];
  }

  function roleInitials(role) {
    var r = String(role || "?").trim();
    if (!r) return "?";
    var parts = r.split(/[_\-\s]+/);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return r.slice(0, 2).toUpperCase();
  }

  function parseJsonMaybe(val, fallback) {
    if (val == null) return fallback;
    if (typeof val === "object") return val;
    try {
      return JSON.parse(val);
    } catch (_err) {
      return fallback;
    }
  }

  function redact(str) {
    var md = getMd();
    if (md && typeof md.redactSecrets === "function") return md.redactSecrets(str);
    return str == null ? "" : String(str);
  }

  function openFile(url) {
    var api = getApi();
    if (api && typeof api.openFileLink === "function") {
      api.openFileLink(url).catch(function (err) {
        toast("Could not open file: " + (err.message || err), "error");
      });
    } else {
      toast(url, "info");
    }
  }

  function isNearBottom() {
    var el = state.scrollEl;
    if (!el) return true;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  }

  function scrollToBottom(force) {
    var el = state.scrollEl;
    if (!el) return;
    if (force || isNearBottom()) {
      el.scrollTop = el.scrollHeight;
      updateScrollBottomBtn();
    }
  }

  function updateScrollBottomBtn() {
    if (!state.scrollBottomBtn || !state.scrollEl) return;
    var away = state.scrollEl.scrollHeight - state.scrollEl.scrollTop - state.scrollEl.clientHeight > 180;
    state.scrollBottomBtn.classList.toggle("is-visible", away);
  }

  /* ========================================================================
     4. Build Chat View Shell & Floating Pill Composer
     ======================================================================== */

  function buildChatShell(container) {
    clearEl(container);
    container.classList.add("chat-view");

    var scrollEl = makeEl("div", { class: "chat-scroll" });
    var columnEl = makeEl("div", { class: "chat-column" });
    var globalDock = makeEl("div", { class: "subagent-dock", style: "display:none" });
    scrollEl.appendChild(columnEl);
    scrollEl.appendChild(globalDock);

    scrollEl.addEventListener("scroll", updateScrollBottomBtn, { passive: true });

    var scrollBtn = makeEl(
      "button",
      {
        type: "button",
        class: "chat-scroll-bottom-btn",
        "aria-label": "Scroll to bottom",
        onClick: function () { scrollToBottom(true); },
      },
      [makeEl("span", { html: ICONS.arrowDown }), makeEl("span", { text: "Latest" })]
    );

    // Floating Bottom Pill Composer
    var composerWrap = makeEl("div", { class: "composer-wrap" });
    var composerInner = makeEl("div", { class: "composer-inner" });

    var popoverEl = makeEl("div", { class: "composer-popover", role: "listbox" });
    var shell = makeEl("div", { class: "composer-shell" });

    var textarea = makeEl("textarea", {
      id: "chat-composer-input",
      name: "chat_prompt",
      class: "composer-input",
      rows: "1",
      dir: "auto",
      placeholder: "Ask anything, @mention a squad role, or type / for commands…",
      "aria-label": "Message composer",
    });

    textarea.addEventListener("input", function () {
      autoResizeTextarea(textarea, 220);
      syncActionButton();
      updatePopoverFromCursor();
    });

    textarea.addEventListener("keydown", handleComposerKeydown);
    textarea.addEventListener("click", function () {
      updatePopoverFromCursor();
    });

    // Toolbar left: Model selector, Thinking Level, Continue toggle
    var modelLabel = makeEl("span", { text: state.selectedModel || "Model" });
    var modelBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn",
        title: "Select model",
        onClick: function (ev) {
          ev.stopPropagation();
          toggleMenu(state.modelMenu, state.effortMenu);
        },
      },
      [makeEl("span", { html: ICONS.spark }), modelLabel]
    );
    var modelMenu = makeEl("div", { class: "composer-menu", role: "menu" });
    var modelPicker = makeEl("div", { class: "composer-picker" }, [modelBtn, modelMenu]);

    var effortLabel = makeEl("span", { text: capitalize(state.selectedEffort || "high") });
    var effortBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn",
        title: state.effortHints[state.selectedEffort] || "Select thinking level",
        onClick: function (ev) {
          ev.stopPropagation();
          toggleMenu(state.effortMenu, state.modelMenu);
        },
      },
      [makeEl("span", { html: ICONS.brain }), effortLabel]
    );
    var effortMenu = makeEl("div", { class: "composer-menu", role: "menu" });
    var effortPicker = makeEl("div", { class: "composer-picker" }, [effortBtn, effortMenu]);

    var continueBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn composer-toggle" + (state.continueSession ? " is-active" : ""),
        title: "Continue the previous Antigravity CLI session context",
        "aria-pressed": state.continueSession ? "true" : "false",
        onClick: function () {
          state.continueSession = !state.continueSession;
          continueBtn.classList.toggle("is-active", state.continueSession);
          continueBtn.setAttribute("aria-pressed", state.continueSession ? "true" : "false");
          var store = getStore();
          if (store) store.set({ continueSession: state.continueSession });
        },
      },
      [makeEl("span", { html: ICONS.link }), makeEl("span", { text: "Continue" })]
    );

    var fastBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn composer-toggle" + (state.fastMode ? " is-active" : ""),
        title: "Fast Chat Mode: skips heavy MCP startup for 5–8s replies (turn off for full MCP tools)",
        "aria-pressed": state.fastMode ? "true" : "false",
        onClick: function () {
          state.fastMode = !state.fastMode;
          fastBtn.classList.toggle("is-active", state.fastMode);
          fastBtn.setAttribute("aria-pressed", state.fastMode ? "true" : "false");
          var lbl = fastBtn.querySelector(".fast-toggle-label");
          if (lbl) lbl.textContent = state.fastMode ? "⚡ Fast" : "Full MCP";
          var api = getApi();
          if (api && typeof api.saveSettings === "function") {
            api.saveSettings({ fast_chat_mode: state.fastMode }).catch(function () {});
          }
          scheduleProactiveWarmup();
        },
      },
      [makeEl("span", { class: "fast-toggle-label", text: state.fastMode ? "⚡ Fast" : "Full MCP" })]
    );
    state.fastBtn = fastBtn;

    // Account Smart Router Picker (Auto Best Quota vs pinned account)
    var roleBtnLabel = makeEl("span", { text: "Auto" });
    var roleBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn",
        title: "Account router: Auto picks highest remaining quota, or pin any connected account",
        onClick: function (ev) {
          ev.stopPropagation();
          populateRoleMenu();
          if (state.modelMenu) state.modelMenu.classList.remove("is-open");
          if (state.effortMenu) state.effortMenu.classList.remove("is-open");
          if (state.roleMenu) state.roleMenu.classList.toggle("is-open");
        },
      },
      [makeEl("span", { html: ICONS.users }), roleBtnLabel]
    );
    var roleMenu = makeEl("div", { class: "composer-menu", role: "menu" });
    var rolePicker = makeEl("div", { class: "composer-picker" }, [roleBtn, roleMenu]);

    // Hidden file input + paperclip button + mic voice button
    var fileInput = makeEl("input", {
      type: "file",
      multiple: true,
      style: "display:none",
    });
    fileInput.addEventListener("change", function () {
      if (fileInput.files && fileInput.files.length) {
        uploadFilesList(fileInput.files);
        fileInput.value = "";
      }
    });
    var attachBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn",
        title: "Attach image, screenshot, code, or PDF (or drag & drop / Ctrl+V)",
        onClick: function () {
          fileInput.click();
        },
      },
      [makeEl("span", { html: ICONS.paperclip })]
    );

    var micLabelEl = makeEl("span", { class: "mic-timer-label", text: "" });
    var micBtn = makeEl(
      "button",
      {
        type: "button",
        class: "composer-pill-btn composer-mic-btn",
        title: "Record voice message (local Arabic / English speech-to-text)",
        onClick: function () {
          toggleVoiceInput();
        },
      },
      [makeEl("span", { html: ICONS.mic }), micLabelEl]
    );

    var controlsLeft = makeEl("div", { class: "composer-controls-left" }, [
      modelPicker,
      effortPicker,
      rolePicker,
      fastBtn,
      continueBtn,
    ]);

    var hintEl = makeEl("span", { class: "composer-hint", text: "" });

    var actionBtn = makeEl("button", {
      type: "button",
      class: "composer-action-btn composer-send-btn",
      "aria-label": "Send message",
      title: "Send message (Enter)",
      onClick: function () {
        if (isCurrentConvStreaming()) {
          handleCancelTurn();
        } else {
          handleSendMessage();
        }
      },
    });
    actionBtn.innerHTML = ICONS.send;
    actionBtn.disabled = true;

    var controlsRight = makeEl("div", { class: "composer-controls-right" }, [
      attachBtn,
      micBtn,
      hintEl,
      actionBtn,
    ]);

    var attachStripEl = makeEl("div", { class: "composer-attachments", style: "display:none" });
    var toolbar = makeEl("div", { class: "composer-toolbar" }, [controlsLeft, controlsRight]);
    shell.appendChild(fileInput);
    shell.appendChild(attachStripEl);
    shell.appendChild(textarea);
    shell.appendChild(toolbar);

    // Drag & drop + Ctrl+V image/file paste support
    shell.addEventListener("dragover", function (ev) {
      ev.preventDefault();
      shell.classList.add("is-dragover");
    });
    shell.addEventListener("dragleave", function () {
      shell.classList.remove("is-dragover");
    });
    shell.addEventListener("drop", function (ev) {
      ev.preventDefault();
      shell.classList.remove("is-dragover");
      if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
        uploadFilesList(ev.dataTransfer.files);
      }
    });
    textarea.addEventListener("paste", function (ev) {
      if (!ev.clipboardData || !ev.clipboardData.files || !ev.clipboardData.files.length) return;
      ev.preventDefault();
      uploadFilesList(ev.clipboardData.files);
    });

    // Slim Chat Context Bar: Workspace Picker + Export MD/HTML
    var wsLabel = makeEl("span", { text: "Workspace: default" });
    var wsBtn = makeEl(
      "button",
      {
        type: "button",
        class: "chat-ctx-pill",
        title: "Choose local project folder for this conversation",
        onClick: function () {
          var app = window.TCC && window.TCC.app;
          if (!app || !app.openWorkspacePicker) return;
          app.openWorkspacePicker(state.workingDir || "", function (chosen) {
            state.workingDir = chosen;
            updateWorkspaceChip();
            if (state.activeConversation && state.activeConversation.id) {
              state.activeConversation.working_dir = chosen;
              var api = getApi();
              if (api && api.updateConversation) {
                api.updateConversation(state.activeConversation.id, { working_dir: chosen }).catch(function () {});
              }
            }
            toast("Workspace set to " + chosen, "success");
          });
        },
      },
      [makeEl("span", { html: ICONS.folder }), wsLabel]
    );
    var exportMdBtn = makeEl(
      "button",
      {
        type: "button",
        class: "chat-ctx-pill",
        title: "Download conversation as Markdown",
        onClick: function () { triggerExport("md"); },
      },
      [makeEl("span", { html: ICONS.download }), makeEl("span", { text: "MD" })]
    );
    var exportHtmlBtn = makeEl(
      "button",
      {
        type: "button",
        class: "chat-ctx-pill",
        title: "Download conversation as HTML",
        onClick: function () { triggerExport("html"); },
      },
      [makeEl("span", { html: ICONS.download }), makeEl("span", { text: "HTML" })]
    );
    var ctxBar = makeEl("div", { class: "chat-context-bar" }, [
      wsBtn,
      makeEl("div", { class: "chat-ctx-actions" }, [exportMdBtn, exportHtmlBtn]),
    ]);

    var footnote = makeEl("div", { class: "composer-footnote" }, [
      makeEl("span", {}, [
        makeEl("kbd", { text: "Enter" }),
        " send · ",
        makeEl("kbd", { text: "Ctrl+V" }),
        " paste image · ",
        makeEl("kbd", { text: "@" }),
        " role · ",
        makeEl("kbd", { text: "/" }),
        " cmd",
      ]),
      makeEl("span", { text: "Honest CLI telemetry · smart quota auto-failover" }),
    ]);

    composerInner.appendChild(popoverEl);
    composerInner.appendChild(shell);
    composerInner.appendChild(footnote);
    composerWrap.appendChild(composerInner);

    container.appendChild(ctxBar);
    container.appendChild(scrollEl);
    container.appendChild(scrollBtn);
    container.appendChild(composerWrap);

    state.chatContainer = container;
    state.scrollEl = scrollEl;
    state.columnEl = columnEl;
    state.globalSubagentDock = globalDock;
    state.scrollBottomBtn = scrollBtn;
    state.composerInput = textarea;
    state.composerHint = hintEl;
    state.modelBtnLabel = modelLabel;
    state.modelMenu = modelMenu;
    state.effortBtnLabel = effortLabel;
    state.effortMenu = effortMenu;
    state.roleBtnLabel = roleBtnLabel;
    state.roleMenu = roleMenu;
    state.workspaceBtnLabel = wsLabel;
    state.attachStripEl = attachStripEl;
    state.fileInputEl = fileInput;
    state.micBtn = micBtn;
    state.micLabelEl = micLabelEl;
    state.continueBtn = continueBtn;
    state.actionBtn = actionBtn;
    state.popoverEl = popoverEl;

    document.removeEventListener("click", handleGlobalClickCloseMenus);
    document.addEventListener("click", handleGlobalClickCloseMenus);
    populateEffortMenu();
    syncFromStoreModels();
    updateComposerHint();
    startSubagentTimer();
  }

  function handleGlobalClickCloseMenus(ev) {
    if (state.modelMenu && !state.modelMenu.parentNode.contains(ev.target)) {
      state.modelMenu.classList.remove("is-open");
    }
    if (state.effortMenu && !state.effortMenu.parentNode.contains(ev.target)) {
      state.effortMenu.classList.remove("is-open");
    }
    if (state.roleMenu && !state.roleMenu.parentNode.contains(ev.target)) {
      state.roleMenu.classList.remove("is-open");
    }
    if (
      state.popoverEl &&
      state.popoverEl.classList.contains("is-open") &&
      ev.target !== state.composerInput &&
      !state.popoverEl.contains(ev.target)
    ) {
      closePopover();
    }
  }

  function updateWorkspaceChip() {
    if (!state.workspaceBtnLabel) return;
    var wd = state.workingDir || (state.activeConversation && state.activeConversation.working_dir) || "";
    if (!wd) {
      state.workspaceBtnLabel.textContent = "Workspace: default";
      state.workspaceBtnLabel.parentNode.title = "Choose local project folder";
    } else {
      var segs = wd.replace(/\/+$/, "").split("/");
      var base = segs[segs.length - 1] || wd;
      state.workspaceBtnLabel.textContent = base;
      state.workspaceBtnLabel.parentNode.title = wd;
    }
  }

  function triggerExport(fmt) {
    var api = getApi();
    var convId = state.activeConversation && state.activeConversation.id;
    if (!api || !convId) {
      toast("Open or start a conversation first to export.", "warning");
      return;
    }
    var url = api.exportConversationUrl(convId, fmt);
    var a = document.createElement("a");
    a.href = url;
    a.download = "";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  function stripBaseModelName(label) {
    return String(label || "").replace(/\s*\((Low|Medium|High|XHigh)\)\s*$/i, "").trim();
  }

  function isPaidAccountTier(tier) {
    return /pro|ultra|enterprise|team|business/i.test(String(tier || ""));
  }

  function extractUnlockedModelsForAccount(acc) {
    var avail = Object.create(null);
    var count = 0;
    var rawModels = Array.isArray(acc && acc.models) ? acc.models : [];
    for (var i = 0; i < rawModels.length; i++) {
      var m = rawModels[i];
      var lbl = typeof m === "string" ? m : (m && (m.label || m.name || m.id)) || "";
      var base = stripBaseModelName(lbl);
      if (base && !avail[base]) {
        avail[base] = true;
        count++;
      }
    }
    return { set: avail, hasReport: count > 0 };
  }

  function getRoleFilteredModels(role) {
    var store = getStore();
    var accounts = (store && store.get("accounts")) || [];
    var canonical = state.models && state.models.length ? state.models.slice() : ["Gemini Hydrogen"];
    var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";
    var PAID_ONLY = {
      "Gemini Carbon": true,
      "Gemini Neon": true,
      "Claude Sonnet": true,
      "Claude Opus": true,
      "Orchestrator (Neon)": true,
      "Orchestrator (Carbon)": true,
    };

    if (!role || role === "auto" || role === "best") {
      var counts = Object.create(null);
      var anyReport = false;
      var activeCount = 0;
      for (var i = 0; i < accounts.length; i++) {
        var a = accounts[i];
        if (!a || !a.role) continue;
        var st = String(a.state || a.status || "").toLowerCase();
        if (st && st !== "connected" && st !== "active" && st !== "ok") continue;
        activeCount++;
        var info = extractUnlockedModelsForAccount(a);
        if (info.hasReport) {
          anyReport = true;
          Object.keys(info.set).forEach(function (k) {
            counts[k] = (counts[k] || 0) + 1;
          });
        } else {
          var paid = isPaidAccountTier(a.tier);
          canonical.forEach(function (cm) {
            var base = stripBaseModelName(typeof cm === "string" ? cm : (cm.name || cm.id || ""));
            if (base && (paid || !PAID_ONLY[base])) {
              counts[base] = (counts[base] || 0) + 1;
            }
          });
        }
      }
      if (!activeCount && !anyReport) {
        return canonical.map(function (m) {
          var n = typeof m === "string" ? m : (m.name || m.id || String(m));
          return { name: n, desc: "" };
        });
      }
      var unionNames = [];
      var seen = Object.create(null);
      canonical.forEach(function (m) {
        var n = stripBaseModelName(typeof m === "string" ? m : (m.name || m.id || ""));
        if (n && !seen[n] && (counts[n] || 0) > 0) {
          seen[n] = true;
          unionNames.push(n);
        }
      });
      Object.keys(counts).sort().forEach(function (n) {
        if (!seen[n] && counts[n] > 0) {
          seen[n] = true;
          unionNames.push(n);
        }
      });
      if (!unionNames.length) {
        return canonical.map(function (m) {
          var n = typeof m === "string" ? m : (m.name || m.id || String(m));
          return { name: n, desc: "" };
        });
      }
      return unionNames.map(function (n) {
        var c = counts[n] || 0;
        var desc = isAr ? (c === 1 ? "حساب واحد متاح" : c + " حسابات متاحة") : (c === 1 ? "1 account" : c + " accounts");
        return { name: n, desc: desc };
      });
    }

    var acc = null;
    for (var j = 0; j < accounts.length; j++) {
      if (accounts[j] && accounts[j].role === role) {
        acc = accounts[j];
        break;
      }
    }
    if (!acc) {
      return canonical.map(function (m) {
        var n = typeof m === "string" ? m : (m.name || m.id || String(m));
        return { name: n, desc: "" };
      });
    }

    var accInfo = extractUnlockedModelsForAccount(acc);
    var accPaid = isPaidAccountTier(acc.tier);
    var out = [];
    var seenAcc = Object.create(null);
    var addIfAllowed = function (rawName) {
      var base = stripBaseModelName(rawName);
      if (!base || seenAcc[base]) return;
      var unlocked = accInfo.hasReport ? Boolean(accInfo.set[base]) : (accPaid || !PAID_ONLY[base]);
      if (unlocked) {
        seenAcc[base] = true;
        out.push({
          name: base,
          desc: isAr ? ("متاح على @" + role) : ("Available on @" + role),
        });
      }
    };
    canonical.forEach(function (m) {
      addIfAllowed(typeof m === "string" ? m : (m.name || m.id || ""));
    });
    Object.keys(accInfo.set).sort().forEach(addIfAllowed);

    if (!out.length) {
      out.push({ name: "Gemini Hydrogen", desc: isAr ? "الافتراضي" : "Default" });
    }
    return out;
  }

  function reconcileModelForRole(notifyOnSwitch) {
    var entries = getRoleFilteredModels(state.selectedRole);
    var curBase = stripBaseModelName(state.selectedModel);
    var hasCur = entries.some(function (e) {
      return stripBaseModelName(e.name) === curBase;
    });
    if (!hasCur && entries.length) {
      var prevModel = state.selectedModel;
      var store = getStore();
      var mc = (store && store.get("modelsConf")) || {};
      var assign = (mc.assignments && state.selectedRole !== "auto" && mc.assignments[state.selectedRole]) || null;
      var preferred = assign && stripBaseModelName(assign.model || "");
      var fallback = (preferred && entries.some(function (e) { return e.name === preferred; }))
        ? preferred
        : entries[0].name;
      state.selectedModel = fallback;
      if (store) store.set({ selectedModel: fallback });
      if (state.modelBtnLabel) {
        state.modelBtnLabel.textContent = fallback.length > 26 ? fallback.slice(0, 24) + "…" : fallback;
        if (state.modelBtnLabel.parentNode) state.modelBtnLabel.parentNode.title = fallback;
      }
      if (notifyOnSwitch && prevModel && prevModel !== fallback) {
        var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";
        toast(
          isAr
            ? ("تم تحديث النموذج إلى " + fallback + " لأن " + prevModel + " غير متاح على @" + state.selectedRole)
            : ("Switched model to " + fallback + " (" + prevModel + " is not available on @" + state.selectedRole + ")"),
          "info"
        );
      }
    }
    populateModelMenu();
  }

  function populateRoleMenu() {
    var menu = state.roleMenu;
    if (!menu) return;
    clearEl(menu);
    var store = getStore();
    var accounts = (store && store.get("accounts")) || [];
    var items = [{ role: "auto", desc: "Smart Router — highest quota & auto-failover" }];
    for (var i = 0; i < accounts.length; i++) {
      var a = accounts[i];
      if (!a || !a.role) continue;
      var qTxt = a.gemini_weekly && a.gemini_weekly.available ? (a.gemini_weekly.percent + "% wk") : (a.state || "");
      items.push({ role: a.role, desc: (a.email ? a.email + " · " : "") + qTxt });
    }
    items.forEach(function (it) {
      var btn = makeEl(
        "button",
        {
          type: "button",
          class: "composer-menu-item" + (it.role === state.selectedRole ? " is-selected" : ""),
          role: "menuitem",
          onClick: function () {
            state.selectedRole = it.role;
            if (state.roleBtnLabel) state.roleBtnLabel.textContent = it.role === "auto" ? "Auto" : "@" + it.role;
            menu.classList.remove("is-open");
            reconcileModelForRole(true);
            scheduleProactiveWarmup();
          },
        },
        [
          makeEl("span", { text: it.role === "auto" ? "⚡ Auto (Best Quota)" : "@" + it.role }),
          it.desc ? makeEl("span", { class: "composer-menu-sub", text: it.desc }) : null,
        ]
      );
      menu.appendChild(btn);
    });
  }

  function renderAttachmentStrip() {
    var strip = state.attachStripEl;
    if (!strip) return;
    clearEl(strip);
    if (!state.pendingAttachments.length) {
      strip.style.display = "none";
      return;
    }
    strip.style.display = "flex";
    state.pendingAttachments.forEach(function (att, idx) {
      var chip = makeEl("div", { class: "composer-att-chip" }, [
        att.is_image && att.url
          ? makeEl("img", { src: att.url, alt: att.filename, class: "composer-att-thumb" })
          : makeEl("span", { html: ICONS.file }),
        makeEl("span", { class: "composer-att-name", text: att.filename }),
        makeEl(
          "button",
          {
            type: "button",
            class: "composer-att-rm",
            title: "Remove attachment",
            onClick: function () {
              state.pendingAttachments.splice(idx, 1);
              renderAttachmentStrip();
              syncActionButton();
            },
          },
          ["×"]
        ),
      ]);
      strip.appendChild(chip);
    });
  }

  function uploadFilesList(fileList) {
    var api = getApi();
    if (!api || !api.uploadAttachment) return;
    var arr = Array.prototype.slice.call(fileList || []);
    arr.forEach(function (file) {
      api
        .uploadAttachment(file)
        .then(function (res) {
          if (res && res.attachment) {
            state.pendingAttachments.push(res.attachment);
            renderAttachmentStrip();
            syncActionButton();
            toast("Attached " + res.attachment.filename, "success");
          }
        })
        .catch(function (err) {
          toast("Upload failed: " + (err.message || err), "error");
        });
    });
  }

  function stopMediaTracks() {
    if (state.recordTimerId) {
      clearInterval(state.recordTimerId);
      state.recordTimerId = null;
    }
    if (state.mediaStream) {
      try {
        state.mediaStream.getTracks().forEach(function (tr) {
          tr.stop();
        });
      } catch (_) {
        /* ignore */
      }
      state.mediaStream = null;
    }
  }

  function updateMicVisual() {
    if (!state.micBtn) return;
    state.micBtn.classList.toggle("is-recording", Boolean(state.isRecording));
    state.micBtn.classList.toggle("is-transcribing", Boolean(state.isTranscribing));
    if (state.micLabelEl) {
      if (state.isRecording) {
        var secs = Math.max(0, Math.floor((Date.now() - state.recordStartedAt) / 1000));
        state.micLabelEl.textContent = formatElapsed(secs);
      } else if (state.isTranscribing) {
        state.micLabelEl.textContent = "…";
      } else {
        state.micLabelEl.textContent = "";
      }
    }
  }

  function toggleVoiceInput() {
    var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";
    if (state.isTranscribing) {
      toast(isAr ? "جاري تحويل الصوت إلى نص…" : "Transcribing recorded audio…", "info");
      return;
    }

    // Stop active MediaRecorder recording
    if (state.isRecording && state.mediaRecorder) {
      try {
        if (state.mediaRecorder.state !== "inactive") {
          state.mediaRecorder.stop();
        }
      } catch (_) {
        stopMediaTracks();
        state.isRecording = false;
        updateMicVisual();
      }
      return;
    }

    // Primary: real browser MediaRecorder + local server STT (/api/voice/transcribe)
    var hasMediaRec =
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === "function" &&
      typeof window.MediaRecorder !== "undefined";

    if (hasMediaRec) {
      var api = getApi();
      navigator.mediaDevices
        .getUserMedia({ audio: true })
        .then(function (stream) {
          state.mediaStream = stream;
          state.audioChunks = [];
          var mimeCandidates = [
            "audio/webm;codecs=opus",
            "audio/webm",
            "audio/ogg;codecs=opus",
            "audio/ogg",
          ];
          var chosenMime = "";
          for (var i = 0; i < mimeCandidates.length; i++) {
            if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(mimeCandidates[i])) {
              chosenMime = mimeCandidates[i];
              break;
            }
          }
          var rec = chosenMime ? new window.MediaRecorder(stream, { mimeType: chosenMime }) : new window.MediaRecorder(stream);
          state.mediaRecorder = rec;
          state.isRecording = true;
          state.recordStartedAt = Date.now();
          updateMicVisual();
          state.recordTimerId = setInterval(updateMicVisual, 500);
          toast(
            isAr ? "جاري التسجيل… اضغط على المايك مرة أخرى للإيقاف والتحويل" : "Recording… click mic again to stop & transcribe",
            "info"
          );

          rec.ondataavailable = function (ev) {
            if (ev.data && ev.data.size > 0) {
              state.audioChunks.push(ev.data);
            }
          };

          rec.onerror = function (ev) {
            stopMediaTracks();
            state.mediaRecorder = null;
            state.isRecording = false;
            updateMicVisual();
            toast(
              (isAr ? "فشل التسجيل الصوتي: " : "Voice recording error: ") +
                ((ev && ev.error && ev.error.message) || "audio error"),
              "error"
            );
          };

          rec.onstop = function () {
            var mime = rec.mimeType || chosenMime || "audio/webm";
            var ext = mime.indexOf("ogg") !== -1 ? "ogg" : "webm";
            var blob = new Blob(state.audioChunks, { type: mime });
            state.audioChunks = [];
            state.mediaRecorder = null;
            state.isRecording = false;
            stopMediaTracks();

            if (!blob.size) {
              updateMicVisual();
              toast(isAr ? "التسجيل فارغ." : "Voice recording was empty.", "warning");
              return;
            }

            if (!api || !api.transcribeVoice) {
              updateMicVisual();
              toast("Voice transcription API unavailable.", "error");
              return;
            }

            state.isTranscribing = true;
            updateMicVisual();
            var lang = isAr ? "ar" : "auto";
            api
              .transcribeVoice(blob, lang, "voice_" + Date.now() + "." + ext)
              .then(function (res) {
                if (res && res.ok && res.text) {
                  if (state.composerInput) {
                    var cur = state.composerInput.value;
                    state.composerInput.value = (cur ? cur + " " : "") + res.text.trim();
                    autoResizeTextarea(state.composerInput, 220);
                    syncActionButton();
                    state.composerInput.focus();
                  }
                  toast(
                    (isAr ? "تم تحويل الصوت لنص" : "Transcribed voice") +
                      (res.engine ? " (" + res.engine + ")" : ""),
                    "success"
                  );
                } else if (res && res.attachment) {
                  state.pendingAttachments.push(res.attachment);
                  renderAttachmentStrip();
                  syncActionButton();
                  toast(
                    (isAr ? "تم إرفاق التسجيل الصوتي: " : "Audio attached (STT unavailable): ") +
                      (res.error || res.attachment.filename),
                    "warning"
                  );
                } else {
                  toast(
                    (isAr ? "لم يتم التعرف على كلام واضح: " : "No speech detected: ") +
                      ((res && res.error) || ""),
                    "warning"
                  );
                }
              })
              .catch(function (err) {
                toast((isAr ? "فشل تحويل الصوت: " : "Transcription failed: ") + (err.message || err), "error");
              })
              .finally(function () {
                state.isTranscribing = false;
                updateMicVisual();
              });
          };

          rec.start(250);
        })
        .catch(function (err) {
          stopMediaTracks();
          state.isRecording = false;
          updateMicVisual();
          var msg = (err && err.name === "NotAllowedError")
            ? (isAr ? "تم رفض صلاحية الميكروفون. اسمح للمتصفح بالوصول للمايكروفون." : "Microphone permission denied. Allow microphone access in Chrome.")
            : (isAr ? "تعذر فتح الميكروفون: " : "Could not access microphone: ") + (err && err.message ? err.message : err);
          toast(msg, "error");
        });
      return;
    }

    // Legacy fallback only if MediaRecorder is completely missing
    var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      toast(isAr ? "المتصفح لا يدعم تسجيل الصوت." : "Browser does not support audio recording.", "warning");
      return;
    }
    if (state.isRecording && state.recognition) {
      try { state.recognition.stop(); } catch (_) { /* ignore */ }
      state.isRecording = false;
      updateMicVisual();
      return;
    }
    try {
      var srec = new SpeechRec();
      srec.lang = isAr ? "ar-EG" : "en-US";
      srec.interimResults = false;
      srec.continuous = false;
      srec.onresult = function (ev) {
        var transcript = "";
        for (var i = ev.resultIndex; i < ev.results.length; i++) {
          if (ev.results[i][0]) transcript += ev.results[i][0].transcript;
        }
        if (transcript && state.composerInput) {
          state.composerInput.value = (state.composerInput.value ? state.composerInput.value + " " : "") + transcript.trim();
          autoResizeTextarea(state.composerInput, 220);
          syncActionButton();
          state.composerInput.focus();
        }
      };
      srec.onerror = function (ev) {
        toast("Voice input error: " + (ev.error || "unavailable"), "warning");
      };
      srec.onend = function () {
        state.isRecording = false;
        updateMicVisual();
      };
      state.recognition = srec;
      state.isRecording = true;
      updateMicVisual();
      srec.start();
    } catch (err) {
      state.isRecording = false;
      updateMicVisual();
      toast("Could not start voice input: " + (err.message || err), "warning");
    }
  }

  function toggleMenu(targetMenu, otherMenu) {
    if (otherMenu) otherMenu.classList.remove("is-open");
    if (targetMenu) targetMenu.classList.toggle("is-open");
  }

  function capitalize(s) {
    var str = String(s || "");
    return str ? str.charAt(0).toUpperCase() + str.slice(1) : "";
  }

  function autoResizeTextarea(el, maxPx) {
    if (!el) return;
    el.style.height = "auto";
    var next = Math.min(maxPx, el.scrollHeight);
    el.style.height = Math.max(24, next) + "px";
  }

  function isCurrentConvStreaming() {
    var store = getStore();
    var convId = state.activeConversation && state.activeConversation.id;
    var activeStream = state.streamingTurnId || (store && store.get("streamingTurnId"));
    if (!activeStream) return false;
    return !state.streamingConvId || !convId || state.streamingConvId === convId;
  }

  function syncActionButton() {
    var btn = state.actionBtn;
    if (!btn) return;
    if (isCurrentConvStreaming()) {
      btn.className = "composer-action-btn composer-stop-btn";
      btn.setAttribute("aria-label", "Stop generating");
      btn.setAttribute("title", "Stop generating");
      btn.innerHTML = ICONS.stop;
      btn.disabled = false;
    } else {
      btn.className = "composer-action-btn composer-send-btn";
      btn.setAttribute("aria-label", "Send message");
      btn.setAttribute("title", "Send message (Enter)");
      btn.innerHTML = ICONS.send;
      var hasText = state.composerInput && state.composerInput.value.trim().length > 0;
      var hasAtts = Array.isArray(state.pendingAttachments) && state.pendingAttachments.length > 0;
      btn.disabled = state.isSending || (!hasText && !hasAtts);
    }
  }

  function scheduleProactiveWarmup() {
    if (state.warmupTimer) clearTimeout(state.warmupTimer);
    state.warmupTimer = setTimeout(function () {
      state.warmupTimer = null;
      var api = getApi();
      if (!api || typeof api.warmupEngine !== "function") return;
      if (isCurrentConvStreaming()) return;
      api.warmupEngine({
        model: state.selectedModel || undefined,
        effort: state.selectedEffort || undefined,
        fast_mode: state.fastMode,
      }).catch(function () {});
    }, 400);
  }

  function syncFromStoreModels() {
    var store = getStore();
    if (!store) return;
    var settings = store.get("settings") || {};
    if (typeof settings.fast_chat_mode === "boolean") {
      state.fastMode = settings.fast_chat_mode;
      if (state.fastBtn) {
        state.fastBtn.classList.toggle("is-active", state.fastMode);
        state.fastBtn.setAttribute("aria-pressed", state.fastMode ? "true" : "false");
        var flbl = state.fastBtn.querySelector(".fast-toggle-label");
        if (flbl) flbl.textContent = state.fastMode ? "⚡ Fast" : "Full MCP";
      }
    }
    var mc = store.get("modelsConf") || {};
    var models = mc.canonical_models || store.get("canonicalModels") || [];
    var selModel = store.get("selectedModel") || state.selectedModel || (models[0] || "");
    var selEffort = store.get("selectedEffort") || state.selectedEffort || "high";
    if (mc.efforts && mc.efforts.length) state.efforts = mc.efforts;
    if (mc.effort_hints) state.effortHints = Object.assign({}, DEFAULT_EFFORT_HINTS, mc.effort_hints);
    updateComposerModels(models, selModel, selEffort);
  }

  function updateComposerModels(models, selectedModel, selectedEffort) {
    if (Array.isArray(models) && models.length) {
      state.models = models.slice();
    }
    if (selectedModel) state.selectedModel = selectedModel;
    if (selectedEffort) state.selectedEffort = selectedEffort;

    if (state.modelBtnLabel) {
      var shortModel = state.selectedModel || "Default model";
      state.modelBtnLabel.textContent = shortModel.length > 26 ? shortModel.slice(0, 24) + "…" : shortModel;
      state.modelBtnLabel.parentNode.title = state.selectedModel || "Select model";
    }
    if (state.effortBtnLabel) {
      state.effortBtnLabel.textContent = capitalize(state.selectedEffort || "high");
      state.effortBtnLabel.parentNode.title =
        state.effortHints[state.selectedEffort] || "Select thinking level";
    }
    populateModelMenu();
    populateEffortMenu();
  }

  function populateModelMenu() {
    var menu = state.modelMenu;
    if (!menu) return;
    clearEl(menu);
    var list = getRoleFilteredModels(state.selectedRole);
    for (var i = 0; i < list.length; i++) {
      (function (entry) {
        var name = entry.name;
        var desc = entry.desc || "";
        var item = makeEl(
          "button",
          {
            type: "button",
            class: "composer-menu-item" + (name === state.selectedModel ? " is-selected" : ""),
            role: "menuitem",
            onClick: function () {
              state.selectedModel = name;
              var store = getStore();
              if (store) store.set({ selectedModel: name });
              updateComposerModels(state.models, name, state.selectedEffort);
              menu.classList.remove("is-open");
              if (state.activeConversation && state.activeConversation.id) {
                var api = getApi();
                if (api) api.updateConversation(state.activeConversation.id, { model: name }).catch(function () {});
              }
              scheduleProactiveWarmup();
            },
          },
          [
            makeEl("span", { text: name }),
            desc ? makeEl("span", { class: "composer-menu-sub", text: desc }) : null,
          ]
        );
        menu.appendChild(item);
      })(list[i]);
    }
  }

  function populateEffortMenu() {
    var menu = state.effortMenu;
    if (!menu) return;
    clearEl(menu);
    var list = state.efforts && state.efforts.length ? state.efforts : DEFAULT_EFFORTS;
    for (var i = 0; i < list.length; i++) {
      (function (effort) {
        var item = makeEl(
          "button",
          {
            type: "button",
            class: "composer-menu-item" + (effort === state.selectedEffort ? " is-selected" : ""),
            role: "menuitem",
            onClick: function () {
              state.selectedEffort = effort;
              var store = getStore();
              if (store) store.set({ selectedEffort: effort });
              updateComposerModels(state.models, state.selectedModel, effort);
              menu.classList.remove("is-open");
              if (state.activeConversation && state.activeConversation.id) {
                var api = getApi();
                if (api) api.updateConversation(state.activeConversation.id, { effort: effort }).catch(function () {});
              }
              scheduleProactiveWarmup();
            },
          },
          [
            makeEl("span", { text: capitalize(effort) }),
            makeEl("span", {
              class: "composer-menu-sub",
              text: state.effortHints[effort] || DEFAULT_EFFORT_HINTS[effort] || "",
            }),
          ]
        );
        menu.appendChild(item);
      })(list[i]);
    }
  }

  function updateComposerHint(customSummary) {
    if (!state.composerHint) return;
    var store = getStore();
    var summary = customSummary || (store && store.get("tokenSummary"));
    var convId = state.activeConversation && state.activeConversation.id;
    if (summary && convId && summary.by_conversation) {
      var bc = summary.by_conversation[convId] || null;
      if (Array.isArray(summary.by_conversation)) {
        bc = null;
        for (var i = 0; i < summary.by_conversation.length; i++) {
          if (summary.by_conversation[i].conversation_id === convId) {
            bc = summary.by_conversation[i];
            break;
          }
        }
      }
      if (bc && bc.measured_turns > 0 && bc.total_tokens != null) {
        state.composerHint.textContent = formatTokensCompact(bc.total_tokens) + " tok";
        state.composerHint.title = "Measured tokens across " + bc.measured_turns + " turn(s)";
        return;
      }
    }
    var msgCount = state.messages ? state.messages.length : 0;
    state.composerHint.textContent = msgCount ? msgCount + " msg" : "";
    state.composerHint.title = msgCount ? msgCount + " messages in this conversation" : "";
  }

  /* ========================================================================
     5. @ Mention & / Slash Command Popovers
     ======================================================================== */

  function updatePopoverFromCursor() {
    var ta = state.composerInput;
    if (!ta) return;
    var val = ta.value;
    var pos = ta.selectionStart || 0;
    var before = val.slice(0, pos);

    // Check slash command at very start of composer
    var slashMatch = /^\/([a-zA-Z_-]*)$/.exec(before);
    if (slashMatch) {
      var qSlash = slashMatch[1].toLowerCase();
      var sItems = SLASH_COMMANDS.filter(function (c) {
        return c.key.slice(1).indexOf(qSlash) === 0;
      });
      if (sItems.length) {
        openPopover("slash", sItems, { start: 0, end: pos });
        return;
      }
    }

    // Check @mention token immediately before cursor
    var mentionMatch = /(?:^|[\s(])@([a-zA-Z0-9_]*)$/.exec(before);
    if (mentionMatch) {
      var q = mentionMatch[1].toLowerCase();
      var mItems = MENTIONS.filter(function (m) {
        return m.key.indexOf(q) !== -1;
      });
      if (mItems.length) {
        var atPos = before.lastIndexOf("@");
        openPopover("mention", mItems, { start: atPos, end: pos });
        return;
      }
    }

    closePopover();
  }

  function openPopover(mode, items, range) {
    state.popoverMode = mode;
    state.popoverItems = items;
    state.popoverActiveIdx = 0;
    state.popoverRange = range;
    renderPopover();
    state.popoverEl.classList.add("is-open");
  }

  function closePopover() {
    state.popoverMode = null;
    state.popoverItems = [];
    state.popoverActiveIdx = 0;
    state.popoverRange = null;
    if (state.popoverEl) state.popoverEl.classList.remove("is-open");
  }

  function renderPopover() {
    var el = state.popoverEl;
    if (!el) return;
    clearEl(el);
    el.appendChild(
      makeEl("div", {
        class: "popover-heading",
        text: state.popoverMode === "slash" ? "Commands" : "Mention Role",
      })
    );
    for (var i = 0; i < state.popoverItems.length; i++) {
      (function (item, idx) {
        var row = makeEl(
          "button",
          {
            type: "button",
            class: "popover-item" + (idx === state.popoverActiveIdx ? " is-active" : ""),
            role: "option",
            "aria-selected": idx === state.popoverActiveIdx ? "true" : "false",
            onMouseDown: function (ev) {
              ev.preventDefault();
              applyPopoverSelection(item);
            },
          },
          [
            makeEl("span", { class: "popover-item-left" }, [
              makeEl("span", { class: "popover-item-key", text: item.label || item.key }),
            ]),
            makeEl("span", { class: "popover-item-desc", text: item.desc }),
          ]
        );
        el.appendChild(row);
      })(state.popoverItems[i], i);
    }
  }

  function applyPopoverSelection(item) {
    var ta = state.composerInput;
    if (!ta || !state.popoverRange) return;
    if (state.popoverMode === "slash") {
      closePopover();
      ta.value = "";
      autoResizeTextarea(ta, 220);
      syncActionButton();
      executeSlashCommand(item.key);
      return;
    }
    var insertText = (item.label || "@" + item.key) + " ";
    var before = ta.value.slice(0, state.popoverRange.start);
    var after = ta.value.slice(state.popoverRange.end);
    ta.value = before + insertText + after;
    var caret = before.length + insertText.length;
    ta.setSelectionRange(caret, caret);
    closePopover();
    autoResizeTextarea(ta, 220);
    syncActionButton();
    ta.focus();
  }

  function handleComposerKeydown(ev) {
    // IME / Arabic composition safety
    if (ev.isComposing || ev.keyCode === 229) return;

    if (state.popoverEl && state.popoverEl.classList.contains("is-open")) {
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        state.popoverActiveIdx = (state.popoverActiveIdx + 1) % state.popoverItems.length;
        renderPopover();
        return;
      }
      if (ev.key === "ArrowUp") {
        ev.preventDefault();
        state.popoverActiveIdx =
          (state.popoverActiveIdx - 1 + state.popoverItems.length) % state.popoverItems.length;
        renderPopover();
        return;
      }
      if (ev.key === "Enter" || ev.key === "Tab") {
        ev.preventDefault();
        var active = state.popoverItems[state.popoverActiveIdx];
        if (active) applyPopoverSelection(active);
        return;
      }
      if (ev.key === "Escape") {
        ev.preventDefault();
        closePopover();
        return;
      }
    }

    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      if (!isCurrentConvStreaming()) {
        handleSendMessage();
      }
    }
  }

  function renderInlineRemoteCard(statusData) {
    if (!state.columnEl) return;
    var emptyEl = state.columnEl.querySelector(".chat-empty");
    if (emptyEl) clearEl(state.columnEl);

    var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";
    var card = makeEl("article", { class: "turn turn-assistant remote-inline-card" });

    function populate(st) {
      clearEl(card);
      var enabled = Boolean(st && st.enabled);
      var running = Boolean(st && st.running);
      var pubUrl = (st && st.public_url) || "";
      var lanUrl = (st && st.lan_url) || "";
      var devices = Array.isArray(st && st.devices) ? st.devices : [];
      var qrSvg = (st && st.qr_svg) || "";

      var badgeCls = running ? "badge badge-success" : enabled ? "badge badge-warning" : "badge";
      var badgeTxt = running
        ? (isAr ? "نشط · متصل" : "Live · Running")
        : enabled
          ? (isAr ? "جاري التشغيل" : "Starting")
          : (isAr ? "متوقف" : "Disabled");

      card.appendChild(
        makeEl("div", { class: "remote-inline-head" }, [
          makeEl("div", { class: "remote-inline-title" }, [
            makeEl("strong", { text: isAr ? "التحكم عن بُعد من الموبايل (/remote-control)" : "Phone Remote Control (/remote-control)" }),
            makeEl("span", { class: badgeCls, text: badgeTxt }),
          ]),
          makeEl("button", {
            type: "button",
            class: "subagent-btn",
            text: isAr ? "فتح لوحة التحكم عن بُعد" : "Open Remote Panel",
            onClick: function () {
              var app = window.TCC && window.TCC.app;
              if (app && app.navigate) app.navigate("remote");
            },
          }),
        ])
      );

      if (!enabled) {
        card.appendChild(
          makeEl("p", {
            class: "remote-inline-note",
            dir: "auto",
            text: isAr
              ? "ميزة التحكم عن بُعد مطفأة افتراضيًا للأمان. اضغط على الزر لتشغيل بوابة الموبايل وتوليد رابط آمن ورمز QR."
              : "Remote Control is OFF by default for security. Enable it below to start the password-protected mobile gateway & Cloudflare link.",
          })
        );
        var enableBtn = makeEl("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          text: isAr ? "تفعيل التحكم عن بُعد الآن" : "Enable Remote Control",
          onClick: function () {
            enableBtn.disabled = true;
            enableBtn.textContent = isAr ? "جاري التفعيل…" : "Enabling…";
            var api = getApi();
            api
              .enableRemote({})
              .then(function (res) {
                var store = getStore();
                if (store && res) store.set({ remoteStatus: res });
                populate(res);
                toast(isAr ? "تم تفعيل التحكم عن بُعد!" : "Remote Control enabled!", "success");
              })
              .catch(function (err) {
                enableBtn.disabled = false;
                enableBtn.textContent = isAr ? "تفعيل التحكم عن بُعد الآن" : "Enable Remote Control";
                toast("Enable failed: " + (err.message || err), "error");
              });
          },
        });
        card.appendChild(makeEl("div", { class: "remote-inline-actions" }, [enableBtn]));
      } else {
        var grid = makeEl("div", { class: "remote-inline-body" });
        if (qrSvg) {
          var qrImg = makeEl("img", {
            class: "remote-inline-qr",
            alt: "Remote Control QR Code",
            src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(qrSvg),
          });
          grid.appendChild(qrImg);
        }

        var infoCol = makeEl("div", { class: "remote-inline-info" });
        if (pubUrl) {
          infoCol.appendChild(
            makeEl("div", { class: "remote-inline-link-row" }, [
              makeEl("span", { class: "remote-inline-lbl", text: isAr ? "الرابط العام:" : "Public URL:" }),
              makeEl("code", { class: "remote-inline-url", dir: "ltr", text: pubUrl }),
            ])
          );
        }
        if (lanUrl) {
          infoCol.appendChild(
            makeEl("div", { class: "remote-inline-link-row" }, [
              makeEl("span", { class: "remote-inline-lbl", text: isAr ? "رابط الشبكة المحلية:" : "LAN URL:" }),
              makeEl("code", { class: "remote-inline-url", dir: "ltr", text: lanUrl }),
            ])
          );
        }
        infoCol.appendChild(
          makeEl("div", {
            class: "remote-inline-meta",
            text:
              (isAr ? "الهواتف المتصلة: " : "Connected phones: ") +
              devices.length +
              " · " +
              (st && st.has_password
                ? (isAr ? "محمي بكلمة مرور" : "Password protected")
                : (isAr ? "⚠ عيّن كلمة مرور للموبايل في لوحة التحكم عن بُعد" : "⚠ Set a mobile password in Remote panel")),
          })
        );

        var copyUrl = pubUrl || lanUrl;
        var btns = [];
        if (copyUrl) {
          btns.push(
            makeEl("button", {
              type: "button",
              class: "subagent-btn",
              text: isAr ? "نسخ الرابط" : "Copy Link",
              onClick: function () {
                var md = getMd();
                if (md && md.copyText) {
                  md.copyText(copyUrl).then(function () {
                    toast(isAr ? "تم نسخ الرابط" : "Copied link", "success");
                  });
                }
              },
            })
          );
        }
        btns.push(
          makeEl("button", {
            type: "button",
            class: "subagent-btn",
            text: isAr ? "رابط جديد" : "New Link",
            onClick: function () {
              var api = getApi();
              api.rotateRemoteLink().then(function (res) {
                populate(res);
                toast(isAr ? "تم توليد رابط جديد" : "Rotated remote link", "success");
              }).catch(function (err) {
                toast("Rotate failed: " + (err.message || err), "error");
              });
            },
          })
        );
        btns.push(
          makeEl("button", {
            type: "button",
            class: "subagent-btn subagent-btn--stop",
            text: isAr ? "إيقاف التحكم عن بُعد" : "Stop Remote",
            onClick: function () {
              var api = getApi();
              api.disableRemote().then(function (res) {
                var store = getStore();
                if (store && res) store.set({ remoteStatus: res });
                populate(res);
                toast(isAr ? "تم إيقاف التحكم عن بُعد" : "Remote Control stopped", "info");
              }).catch(function (err) {
                toast("Stop failed: " + (err.message || err), "error");
              });
            },
          })
        );
        infoCol.appendChild(makeEl("div", { class: "remote-inline-actions" }, btns));
        grid.appendChild(infoCol);
        card.appendChild(grid);
      }
    }

    populate(statusData);
    state.columnEl.appendChild(card);
    scrollToBottom(true);
  }

  function handleRemoteSlashCommand(rawCmd) {
    var api = getApi();
    if (!api || !api.getRemoteStatus) {
      toast("Remote Control API unavailable.", "error");
      return true;
    }
    var parts = rawCmd.trim().toLowerCase().split(/\s+/);
    var sub = parts[1] || "";
    var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";

    if (sub === "off" || sub === "stop") {
      api.disableRemote().then(function (res) {
        var store = getStore();
        if (store) store.set({ remoteStatus: res });
        renderInlineRemoteCard(res);
        toast(isAr ? "تم إيقاف التحكم عن بُعد" : "Remote Control disabled", "info");
      }).catch(function (err) {
        toast("Disable failed: " + (err.message || err), "error");
      });
      return true;
    }
    if (sub === "on" || sub === "enable") {
      api.enableRemote({}).then(function (res) {
        var store = getStore();
        if (store) store.set({ remoteStatus: res });
        renderInlineRemoteCard(res);
        toast(isAr ? "تم تفعيل التحكم عن بُعد!" : "Remote Control enabled!", "success");
      }).catch(function (err) {
        toast("Enable failed: " + (err.message || err), "error");
      });
      return true;
    }
    if (sub === "new-link" || sub === "rotate") {
      api.rotateRemoteLink().then(function (res) {
        var store = getStore();
        if (store) store.set({ remoteStatus: res });
        renderInlineRemoteCard(res);
        toast(isAr ? "تم تجديد رابط التحكم عن بُعد" : "New remote link generated", "success");
      }).catch(function (err) {
        toast("Rotate failed: " + (err.message || err), "error");
      });
      return true;
    }

    api.getRemoteStatus().then(function (res) {
      var store = getStore();
      if (store) store.set({ remoteStatus: res });
      renderInlineRemoteCard(res);
    }).catch(function (err) {
      toast("Remote status error: " + (err.message || err), "error");
    });
    return true;
  }

  function executeSlashCommand(rawCmd) {
    var cmd = rawCmd.trim().toLowerCase().split(/\s+/)[0];
    var app = window.TCC && window.TCC.app;
    var api = getApi();
    if (cmd === "/remote-control" || cmd === "/remote" || cmd === "/remot") {
      return handleRemoteSlashCommand(rawCmd);
    }
    if (cmd === "/profile") {
      if (app && app.navigate) app.navigate("profile");
      return true;
    }
    if (cmd === "/new" || cmd === "/clear") {
      newConversationDraft();
      toast("Started a new conversation draft", "info");
      return true;
    }
    if (cmd === "/team") {
      if (app && app.navigate) app.navigate("team");
      return true;
    }
    if (cmd === "/models") {
      if (app && app.navigate) app.navigate("models");
      return true;
    }
    if (cmd === "/accounts") {
      if (app && app.navigate) app.navigate("accounts");
      return true;
    }
    if (cmd === "/quota") {
      if (app && app.toggleAux) app.toggleAux("tokens");
      return true;
    }
    if (cmd === "/refresh") {
      if (api && api.refreshAccounts) {
        api.refreshAccounts().then(function () {
          toast("Refreshing account quotas…", "info");
        }).catch(function (err) {
          toast("Refresh failed: " + (err.message || err), "error");
        });
      }
      return true;
    }
    if (cmd === "/help") {
      toast("Commands: /remote-control /profile /new /team /models /accounts /quota /refresh /clear · Mentions: @architect @frontend @media_qa @all", "info");
      return true;
    }
    return false;
  }

  /* ========================================================================
     6. Sending & Cancelling Turns
     ======================================================================== */

  function handleSendMessage() {
    var ta = state.composerInput;
    if (!ta || state.isSending) return;
    var text = ta.value.trim();
    var hasAtts = Array.isArray(state.pendingAttachments) && state.pendingAttachments.length > 0;
    if (!text && !hasAtts) return;

    // Direct slash command execution when typed verbatim
    if (
      text.charAt(0) === "/" &&
      /^\/(remote-control|remote|remot|profile|new|team|models|accounts|quota|refresh|clear|help)\b/i.test(text)
    ) {
      if (executeSlashCommand(text)) {
        ta.value = "";
        closePopover();
        autoResizeTextarea(ta, 220);
        syncActionButton();
        return;
      }
    }

    if (!text && hasAtts) {
      var isAr = window.TCC && window.TCC.i18n && window.TCC.i18n.getLang() === "ar";
      text = isAr ? "حلّل الملفات المرفقة." : "Analyze the attached file(s).";
    }

    var api = getApi();
    var store = getStore();
    if (!api) {
      toast("API client not ready yet", "error");
      return;
    }

    state.isSending = true;
    closePopover();
    ta.value = "";
    autoResizeTextarea(ta, 220);
    syncActionButton();

    var convPromise;
    var attachmentsToSend = state.pendingAttachments.slice();
    state.pendingAttachments = [];
    renderAttachmentStrip();

    if (state.activeConversation && state.activeConversation.id) {
      convPromise = Promise.resolve(state.activeConversation);
    } else {
      var title = text.length > 56 ? text.slice(0, 56).trim() + "…" : text;
      convPromise = api
        .createConversation({
          title: title,
          model: state.selectedModel || undefined,
          effort: state.selectedEffort || undefined,
          role: state.selectedRole === "auto" ? "altoy" : state.selectedRole,
          working_dir: state.workingDir || "",
        })
        .then(function (created) {
          var conv = created.conversation || created;
          state.activeConversation = conv;
          state.messages = [];
          updateWorkspaceChip();
          if (store) {
            var existing = store.get("conversations") || [];
            var exists = existing.some(function (c) { return c.id === conv.id; });
            store.set({
              activeConversationId: conv.id,
              conversations: exists ? existing : [conv].concat(existing),
            });
          }
          clearEl(state.columnEl);
          return conv;
        });
    }

    convPromise
      .then(function (conv) {
        return api.sendMessage(conv.id, {
          content: text,
          model: state.selectedModel || undefined,
          effort: state.selectedEffort || undefined,
          role: state.selectedRole || "auto",
          working_dir: state.workingDir || conv.working_dir || "",
          attachments: attachmentsToSend,
          continue_session: state.continueSession,
          fast_mode: state.fastMode,
        }).then(function (res) {
          if (res && res.user_message) {
            upsertAndRenderMessage(res.user_message);
          }
          if (res && res.turn_id) {
            state.streamingTurnId = res.turn_id;
            state.streamingMsgId = res.turn_id;
            state.streamingConvId = conv.id;
            if (store) store.set({ streamingTurnId: res.turn_id });
            upsertAndRenderMessage({
              id: res.turn_id,
              role: "assistant",
              content: "",
              model: state.selectedModel,
              effort: state.selectedEffort,
              status: "streaming",
            });
          }
          scrollToBottom(true);
          syncActionButton();
        });
      })
      .catch(function (err) {
        if (err && err.status === 403 && err.data && err.data.error_code === "policy_violation") {
          renderSafetyNoticeBanner(err.data.violation || null, err.data.error || err.message);
          toast(err.data.error || "Request blocked by NenKore Trust & Safety policy.", "error");
        } else {
          toast("Failed to send message: " + (err.message || err), "error");
          // Restore draft so user never loses typed text
          if (ta && !ta.value) {
            ta.value = text;
            autoResizeTextarea(ta, 220);
          }
        }
      })
      .finally(function () {
        state.isSending = false;
        syncActionButton();
      });
  }

  function renderSafetyNoticeBanner(violation, fallbackMsg) {
    if (!state.columnEl) return;
    var old = state.columnEl.querySelector(".nk-safety-banner");
    if (old) old.remove();
    var v = violation && typeof violation === "object" ? violation : {};
    var lang = (window.TCC && window.TCC.i18n && window.TCC.i18n.getLang && window.TCC.i18n.getLang()) || "ar";
    var isAr = lang === "ar";
    var reason = (isAr ? v.reason_ar : v.reason_en) || v.reason_ar || fallbackMsg || "Request blocked by NenKore Trust & Safety policy.";
    var catLabel = (isAr ? v.label_ar : v.label_en) || v.category || (isAr ? "مخالفة سياسة الاستخدام" : "Policy Violation");
    var banText = "";
    if (v.permanent) {
      banText = isAr ? "حظر دائم للحساب" : "Permanent suspension";
    } else if (v.ban_until && Number(v.ban_until) > Date.now() / 1000) {
      var remMin = Math.max(1, Math.ceil((Number(v.ban_until) - Date.now() / 1000) / 60));
      banText = isAr
        ? ("متبقي على انتهاء الحظر: " + (remMin >= 60 ? (Math.ceil(remMin / 60) + " ساعة") : (remMin + " دقيقة")))
        : ("Suspension remaining: " + (remMin >= 60 ? (Math.ceil(remMin / 60) + "h") : (remMin + "m")));
    }

    var wrap = el("div", {
      class: "nk-safety-banner",
      dir: "auto",
      style:
        "margin:14px 0;padding:14px 16px;border-radius:14px;" +
        "border:1px solid rgba(239,68,68,0.45);background:rgba(239,68,68,0.10);" +
        "color:var(--text-primary);display:flex;flex-direction:column;gap:8px;",
    });
    var hdr = el("div", {
      style: "display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;",
    });
    var title = el("strong", {
      style: "color:#f87171;font-size:14px;",
      text: "🛡️ " + (isAr ? "تنبيه أمان NenKore · " : "NenKore Trust & Safety · ") + catLabel,
    });
    var dismiss = el("button", {
      type: "button",
      class: "btn btn-ghost btn-xs",
      text: isAr ? "إغلاق" : "Dismiss",
      onclick: function () { wrap.remove(); },
    });
    hdr.appendChild(title);
    hdr.appendChild(dismiss);
    wrap.appendChild(hdr);
    wrap.appendChild(el("div", { style: "font-size:13.5px;line-height:1.65;", text: reason }));
    var metaRow = el("div", {
      style: "display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--text-secondary);",
    });
    if (v.strike_number) {
      metaRow.appendChild(el("span", {
        class: "badge badge-danger",
        text: (isAr ? "مخالفة #" : "Strike #") + String(v.strike_number),
      }));
    }
    if (banText) {
      metaRow.appendChild(el("span", { class: "badge badge-warn", text: banText }));
    }
    metaRow.appendChild(el("a", {
      href: "https://github.com/bdalnbyasma268-sketch/nenkore/issues",
      target: "_blank",
      rel: "noopener",
      style: "color:var(--accent);text-decoration:underline;",
      text: isAr ? "تقديم تظلّم عبر بوابة حسابك ↗" : "Appeal via account portal ↗",
    }));
    wrap.appendChild(metaRow);
    state.columnEl.appendChild(wrap);
    scrollToBottom(true);
  }

  function handleCancelTurn() {
    var api = getApi();
    var convId = state.streamingConvId || (state.activeConversation && state.activeConversation.id);
    if (!api || !convId) return;
    api.cancelTurn(convId).then(function () {
      toast("Stopping generation…", "info");
    }).catch(function (err) {
      toast("Could not stop turn: " + (err.message || err), "error");
    });
  }

  /* ========================================================================
     7. Empty State & Turn Rendering
     ======================================================================== */

  function renderEmptyState() {
    clearEl(state.columnEl);
    var store = getStore();
    var kpis = (store && store.get("kpis")) || {};
    var connected = kpis.connected_accounts != null ? kpis.connected_accounts : null;
    var total = kpis.total_accounts != null ? kpis.total_accounts : null;
    var metaText =
      connected != null && total != null
        ? connected + "/" + total + " accounts connected · Antigravity desktop canvas"
        : "Antigravity-style multi-agent reading canvas";

    var chipEls = STARTER_PROMPTS.map(function (sp) {
      return makeEl(
        "button",
        {
          type: "button",
          class: "starter-chip",
          onClick: function () {
            if (!state.composerInput) return;
            state.composerInput.value = sp.prompt;
            autoResizeTextarea(state.composerInput, 220);
            syncActionButton();
            state.composerInput.focus();
          },
        },
        [
          makeEl("span", { class: "starter-chip-title", dir: "auto" }, [
            makeEl("span", { html: ICONS.spark }),
            makeEl("span", { text: sp.title }),
          ]),
          makeEl("span", { class: "starter-chip-desc", dir: "auto", text: sp.desc }),
        ]
      );
    });

    var empty = makeEl("div", { class: "chat-empty" }, [
      makeEl("div", { class: "chat-empty-mark" }, [
        makeEl("img", { src: "assets/icon.svg", alt: "tonytak Control Center" }),
      ]),
      makeEl("h1", { class: "chat-empty-title", text: "What should we build next?" }),
      makeEl("p", {
        class: "chat-empty-subtitle",
        text: "Run live CLI turns with streaming tool steps, watch parallel subagent cards tick in real time, and mix Arabic & English prose seamlessly.",
      }),
      makeEl("div", { class: "chat-empty-meta" }, [
        makeEl("span", { class: "chat-empty-meta-dot" }),
        makeEl("span", { text: metaText }),
      ]),
      makeEl("div", { class: "starter-chips" }, chipEls),
    ]);

    state.columnEl.appendChild(empty);
  }

  function renderTokenPill(usage) {
    if (!usage) return null;
    var kind = usage.measurement_kind || (usage.total_tokens != null ? "measured" : "");
    if (kind === "measured" && usage.total_tokens != null) {
      var inTok = usage.input_tokens != null ? Number(usage.input_tokens) : null;
      var outTok = usage.output_tokens != null ? Number(usage.output_tokens) : null;
      var cacheTok = usage.cached_tokens != null ? Number(usage.cached_tokens) : null;
      var newIn = inTok != null && cacheTok != null && inTok >= cacheTok ? inTok - cacheTok : inTok;
      var detail =
        "Measured turn — total: " +
        usage.total_tokens +
        " · new in: " +
        (newIn != null ? newIn : "?") +
        (cacheTok != null ? " · cached: " + cacheTok : "") +
        " · out: " +
        (outTok != null ? outTok : "?");
      return makeEl("span", {
        class: "token-pill token-pill--measured",
        text: formatTokensCompact(usage.total_tokens) + " tok",
        title: detail,
      });
    }
    if (kind === "unavailable") {
      return makeEl("span", {
        class: "token-pill token-pill--unavailable",
        text: "tokens n/a",
        title: "CLI did not report token counts for this turn (never fabricated)",
      });
    }
    return null;
  }

  function toolKindVerbAndIcon(event) {
    var k = String(event.kind || "").toLowerCase();
    var title = String(event.title || "").trim();
    var lower = (k + " " + title).toLowerCase();
    if (/edit|patch|write|replace|create_file/.test(lower)) {
      return { verb: title || "Edited", icon: ICONS.edit };
    }
    if (/read|view|analyz|open|inspect/.test(lower)) {
      return { verb: title || "Analyzed", icon: ICONS.file };
    }
    if (/search|grep|rg|find|glob/.test(lower)) {
      return { verb: title || "Searched", icon: ICONS.search };
    }
    if (/run|bash|shell|cmd|exec|command|test|lint|ruff|node/.test(lower)) {
      return { verb: title || "Ran", icon: ICONS.terminal };
    }
    return { verb: title || "Tool", icon: ICONS.terminal };
  }

  function renderToolOutput(preEl, rawOutput) {
    clearEl(preEl);
    var safeText = redact(rawOutput || "");
    if (!safeText) {
      preEl.textContent = "(no output)";
      return;
    }
    // Style diff lines safely via textContent spans
    var lines = safeText.split("\n");
    var looksLikeDiff = lines.some(function (l) {
      return l.indexOf("@@ ") === 0 || l.indexOf("--- ") === 0 || l.indexOf("+++ ") === 0;
    });
    if (!looksLikeDiff) {
      preEl.textContent = safeText;
      return;
    }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      var cls = "diff-line";
      if (line.indexOf("+") === 0 && line.indexOf("+++") !== 0) cls += " diff-add";
      else if (line.indexOf("-") === 0 && line.indexOf("---") !== 0) cls += " diff-del";
      else if (line.indexOf("@@") === 0) cls += " diff-hunk";
      preEl.appendChild(makeEl("span", { class: cls, text: line }));
    }
  }

  function createOrUpdateToolStep(toolsContainer, event) {
    var id = event.id || ("tool-" + (event.title || "") + "-" + (event.subtitle || ""));
    var status = String(event.status || "running").toLowerCase();
    var isRunning = status === "running" || status === "pending" || status === "in_progress";
    var isError = status === "error" || status === "failed";
    var meta = toolKindVerbAndIcon(event);

    var rec = state.toolNodes[id];
    if (!rec) {
      var statusEl = makeEl("span", { class: "tool-step-status" });
      var iconEl = makeEl("span", { class: "tool-step-icon", html: meta.icon });
      var verbEl = makeEl("span", { class: "tool-step-verb" });
      var targetEl = makeEl("span", { class: "tool-step-target", dir: "ltr" });
      var subEl = makeEl("span", { class: "tool-step-subtitle" });
      var durEl = makeEl("span", { class: "tool-step-duration" });
      var chevronWrap = makeEl("span", { html: ICONS.chevron });

      var stepEl = makeEl("div", { class: "tool-step" });
      var headBtn = makeEl(
        "button",
        {
          type: "button",
          class: "tool-step-head",
          "aria-expanded": "false",
          onClick: function () {
            var open = stepEl.classList.toggle("is-open");
            headBtn.setAttribute("aria-expanded", open ? "true" : "false");
          },
        },
        [statusEl, iconEl, verbEl, targetEl, subEl, durEl, chevronWrap]
      );
      var preEl = makeEl("pre", { class: "tool-step-output", dir: "ltr" });
      var bodyEl = makeEl("div", { class: "tool-step-body" }, [preEl]);

      stepEl.appendChild(headBtn);
      stepEl.appendChild(bodyEl);
      toolsContainer.appendChild(stepEl);

      rec = {
        el: stepEl,
        statusEl: statusEl,
        verbEl: verbEl,
        targetEl: targetEl,
        subEl: subEl,
        durEl: durEl,
        outputEl: preEl,
      };
      state.toolNodes[id] = rec;
    }

    rec.el.classList.toggle("is-running", isRunning);
    rec.el.classList.toggle("is-done", !isRunning && !isError);
    rec.el.classList.toggle("is-error", isError);

    clearEl(rec.statusEl);
    rec.statusEl.className = "tool-step-status";
    if (isRunning) {
      rec.statusEl.appendChild(makeEl("span", { class: "tool-spinner" }));
    } else if (isError) {
      rec.statusEl.classList.add("tool-step-status--error");
      rec.statusEl.innerHTML = ICONS.error;
    } else {
      rec.statusEl.classList.add("tool-step-status--done");
      rec.statusEl.innerHTML = ICONS.check;
    }

    // Split verb/target elegantly when subtitle present
    var displayTitle = redact(event.title || meta.verb);
    var displaySub = redact(event.subtitle || "");
    if (displaySub && displayTitle.length < 24) {
      rec.verbEl.textContent = displayTitle;
      rec.targetEl.textContent = displaySub;
      rec.subEl.textContent = "";
    } else {
      rec.verbEl.textContent = meta.verb;
      rec.targetEl.textContent = displayTitle === meta.verb ? displaySub : displayTitle;
      rec.subEl.textContent = displayTitle === meta.verb ? "" : displaySub;
    }

    if (event.duration_ms != null && isFinite(Number(event.duration_ms))) {
      var ms = Number(event.duration_ms);
      rec.durEl.textContent = ms >= 1000 ? (ms / 1000).toFixed(1) + "s" : Math.round(ms) + "ms";
    } else {
      rec.durEl.textContent = "";
    }

    if (event.output != null) {
      renderToolOutput(rec.outputEl, event.output);
    }
  }

  /* ========================================================================
     8. Live Subagent & Worker Cards
     ======================================================================== */

  function normalizeSubagentStatus(status) {
    var s = String(status || "running").toLowerCase();
    if (s === "running" || s === "working" || s === "active" || s === "in_progress") return "running";
    if (s === "done" || s === "completed" || s === "ok" || s === "success") return "done";
    if (s === "stopped" || s === "cancelled" || s === "canceled") return "stopped";
    if (s === "error" || s === "failed") return "error";
    return s || "running";
  }

  function createSubagentCard(sa) {
    var normStatus = normalizeSubagentStatus(sa.status);
    var startedMs = sa.started_at
      ? (Number(sa.started_at) < 1e12 ? Number(sa.started_at) * 1000 : Number(sa.started_at))
      : Date.now();
    var elapsedInitial =
      sa.elapsed_s != null ? Number(sa.elapsed_s) : Math.max(0, (Date.now() - startedMs) / 1000);

    var card = makeEl("article", {
      class: "subagent-card is-" + normStatus,
      "data-subagent-id": sa.id || "",
    });

    var roleRow = makeEl("div", { class: "subagent-role-row" }, [
      makeEl("span", { class: "subagent-role", text: sa.role || sa.id || "Subagent" }),
    ]);
    var sq = squadBadgeInfo(sa.role, sa.squad);
    if (sq) {
      roleRow.appendChild(makeEl("span", { class: "squad-badge " + sq.cls, text: sq.label }));
    }

    var titleGroup = makeEl("div", { class: "subagent-title-group" }, [
      roleRow,
      sa.email ? makeEl("span", { class: "subagent-email", text: redact(sa.email) }) : null,
    ]);

    var timerAttrs = {
      class: "subagent-timer",
      text: formatElapsed(elapsedInitial),
    };
    if (normStatus === "running") {
      timerAttrs["data-elapsed-start"] = String(startedMs);
    }

    var head = makeEl("div", { class: "subagent-card-head" }, [
      makeEl("div", { class: "subagent-identity" }, [
        makeEl("span", { class: "subagent-dot", "aria-hidden": "true" }),
        titleGroup,
      ]),
      makeEl("span", timerAttrs),
    ]);
    card.appendChild(head);

    var chips = makeEl("div", { class: "subagent-chips" });
    if (sa.model) chips.appendChild(makeEl("span", { class: "subagent-chip", text: sa.model }));
    if (sa.effort) chips.appendChild(makeEl("span", { class: "subagent-chip", text: capitalize(sa.effort) }));
    if (sa.kind) chips.appendChild(makeEl("span", { class: "subagent-chip", text: sa.kind }));
    if (chips.childNodes.length) card.appendChild(chips);

    if (sa.focus) {
      card.appendChild(
        makeEl("div", { class: "subagent-focus", dir: "auto", text: redact(sa.focus) })
      );
    }

    var steps = parseJsonMaybe(sa.steps != null ? sa.steps : sa.steps_json, []);
    if (Array.isArray(steps) && steps.length) {
      var listEl = makeEl("ul", { class: "subagent-steps" });
      var limit = Math.min(steps.length, 6);
      for (var i = 0; i < limit; i++) {
        var st = steps[i];
        var label = typeof st === "string" ? st : (st.label || st.title || st.name || "");
        var stStatus = typeof st === "object" && st.status ? String(st.status).toLowerCase() : "pending";
        var isDone = stStatus === "done" || stStatus === "completed" || (typeof st === "object" && st.done === true);
        var isAct = !isDone && (stStatus === "active" || stStatus === "running" || stStatus === "in_progress");
        var glyph = isDone ? "[x]" : (isAct ? "[•]" : "[ ]");
        listEl.appendChild(
          makeEl("li", { class: "subagent-step" + (isDone ? " is-done" : (isAct ? " is-active" : "")) }, [
            makeEl("span", { class: "subagent-step-mark", text: glyph }),
            makeEl("span", { class: "subagent-step-label", dir: "auto", text: redact(label) }),
          ])
        );
      }
      card.appendChild(listEl);
    }

    if (sa.output_tail) {
      card.appendChild(
        makeEl("pre", { class: "subagent-tail", dir: "ltr", text: redact(sa.output_tail) })
      );
    }

    var actions = makeEl("div", { class: "subagent-actions" });
    if (normStatus === "running" && sa.id) {
      var stopBtn = makeEl("button", {
        type: "button",
        class: "subagent-btn subagent-btn--stop",
        text: "Stop",
        onClick: function () {
          stopBtn.disabled = true;
          stopBtn.textContent = "Stopping…";
          var api = getApi();
          if (api && api.stopSubagent) {
            api.stopSubagent(sa.id).catch(function (err) {
              stopBtn.disabled = false;
              stopBtn.textContent = "Stop";
              toast("Could not stop subagent: " + (err.message || err), "error");
            });
          }
        },
      });
      actions.appendChild(stopBtn);
    }
    actions.appendChild(
      makeEl("button", {
        type: "button",
        class: "subagent-btn",
        text: "Inspect",
        onClick: function () {
          var app = window.TCC && window.TCC.app;
          if (app && typeof app.toggleAux === "function") {
            app.toggleAux("subagents");
          } else {
            var store = getStore();
            if (store) store.set({ auxOpen: true, auxTab: "subagents" });
          }
        },
      })
    );
    card.appendChild(actions);

    return card;
  }

  function renderSubagentGridInto(dockEl, list, labelText) {
    if (!dockEl) return;
    if (!list || !list.length) {
      dockEl.style.display = "none";
      clearEl(dockEl);
      return;
    }
    dockEl.style.display = "flex";
    clearEl(dockEl);
    if (labelText) {
      dockEl.appendChild(makeEl("div", { class: "subagent-dock-label", text: labelText }));
    }
    var grid = makeEl("div", { class: "subagent-grid" });
    for (var i = 0; i < list.length; i++) {
      grid.appendChild(createSubagentCard(list[i]));
    }
    dockEl.appendChild(grid);
  }

  function refreshGlobalSubagentDock() {
    if (!state.globalSubagentDock) return;
    var activeIds = Object.keys(state.subagents);
    var shown = [];
    var convId = state.activeConversation && state.activeConversation.id;
    for (var i = 0; i < activeIds.length; i++) {
      var sa = state.subagents[activeIds[i]];
      if (!sa) continue;
      var norm = normalizeSubagentStatus(sa.status);
      var matchesConv = !sa.conversation_id || !convId || sa.conversation_id === convId;
      // Show active running agents or agents attached to this conversation that aren't inside a turn card
      if (norm === "running" && !sa._attachedToTurn) {
        shown.push(sa);
      } else if (matchesConv && !sa._attachedToTurn && norm !== "running") {
        // Keep finished global subagents compactly visible in aux pane instead of cluttering empty chat
        continue;
      }
    }
    renderSubagentGridInto(
      state.globalSubagentDock,
      shown,
      shown.length ? "Active Subagents & Workers (" + shown.length + ")" : ""
    );
  }

  function startSubagentTimer() {
    if (state.subagentTimerId) clearInterval(state.subagentTimerId);
    state.subagentTimerId = setInterval(function () {
      var nodes = document.querySelectorAll("[data-elapsed-start]");
      if (!nodes.length) return;
      var now = Date.now();
      for (var i = 0; i < nodes.length; i++) {
        var start = Number(nodes[i].getAttribute("data-elapsed-start"));
        if (isFinite(start) && start > 0) {
          nodes[i].textContent = formatElapsed((now - start) / 1000);
        }
      }
    }, 1000);
  }

  /* ========================================================================
     9. Turn DOM Construction & Incremental Streaming
     ======================================================================== */

  function renderTurnElement(msg) {
    var isUser = String(msg.role || "").toLowerCase() === "user";
    var md = getMd();

    if (isUser) {
      var userCopyBtn = makeEl(
        "button",
        {
          type: "button",
          class: "turn-action-btn",
          title: "Copy prompt",
          onClick: function () {
            if (md && md.copyText) {
              md.copyText(msg.content || "")
                .then(function () {
                  toast("Copied prompt", "success");
                })
                .catch(function () {
                  toast("Clipboard copy blocked by browser context", "warning");
                });
            }
          },
        },
        [makeEl("span", { html: ICONS.copy }), makeEl("span", { text: "Copy" })]
      );

      var userEditBtn = makeEl(
        "button",
        {
          type: "button",
          class: "turn-action-btn",
          title: "Edit & regenerate from here",
          onClick: function () {
            openInlineEditMessage(msg);
          },
        },
        [makeEl("span", { html: ICONS.edit }), makeEl("span", { text: "Edit" })]
      );

      var userBranchBtn = makeEl(
        "button",
        {
          type: "button",
          class: "turn-action-btn",
          title: "Branch a new conversation from this message",
          onClick: function () {
            handleBranchFromMessage(msg.id);
          },
        },
        [makeEl("span", { html: ICONS.branch }), makeEl("span", { text: "Branch" })]
      );

      var attList = Array.isArray(msg.attachments) ? msg.attachments : [];
      var attRow = null;
      if (attList.length) {
        attRow = makeEl(
          "div",
          { class: "turn-attachments" },
          attList.map(function (att) {
            if (att.is_image && att.url) {
              return makeEl("a", { href: att.url, target: "_blank", rel: "noopener", class: "turn-att-img-link" }, [
                makeEl("img", { src: att.url, alt: att.filename || "image", class: "turn-att-img" }),
              ]);
            }
            return makeEl("span", { class: "composer-att-chip" }, [
              makeEl("span", { html: ICONS.file }),
              makeEl("span", { text: att.filename || "file" }),
            ]);
          })
        );
      }

      var userTurn = makeEl("article", { class: "turn turn-user", "data-msg-id": msg.id || "" }, [
        makeEl("div", { class: "turn-user-head" }, [
          makeEl("div", { class: "turn-user-id" }, [
            makeEl("span", { class: "turn-avatar turn-avatar--user", text: "Y" }),
            makeEl("span", { class: "turn-role-name", text: "You" }),
          ]),
          makeEl("div", { class: "turn-hover-meta" }, [
            makeEl("span", { class: "turn-timestamp", text: formatTimeShort(msg.created_at) }),
            userEditBtn,
            userBranchBtn,
            userCopyBtn,
          ]),
        ]),
        attRow,
        makeEl("div", { class: "turn-user-text", dir: "auto", text: redact(msg.content || "") }),
      ]);
      return { el: userTurn };
    }

    // Assistant turn: open seamless editorial prose on canvas
    var turnEl = makeEl("article", {
      class: "turn turn-assistant",
      "data-msg-id": msg.id || "",
    });

    var metaEl = makeEl("div", { class: "turn-meta" });
    var toolsEl = makeEl("div", { class: "tool-steps" });
    var subDockEl = makeEl("div", { class: "subagent-dock", style: "display:none" });
    var proseEl = makeEl("div", { class: "turn-assistant-body" });
    var statusEl = makeEl("div", { style: "display:none" });

    var copyRespBtn = makeEl(
      "button",
      {
        type: "button",
        class: "turn-action-btn",
        title: "Copy response markdown",
        onClick: function () {
          var raw = state.streamBuffers[msg.id] != null ? state.streamBuffers[msg.id] : (msg.content || "");
          if (md && md.copyText) {
            md.copyText(raw)
              .then(function () {
                toast("Copied response", "success");
              })
              .catch(function () {
                toast("Clipboard copy blocked by browser context", "warning");
              });
          }
        },
      },
      [makeEl("span", { html: ICONS.copy }), makeEl("span", { text: "Copy" })]
    );
    var regenBtn = makeEl(
      "button",
      {
        type: "button",
        class: "turn-action-btn",
        title: "Regenerate this response",
        onClick: function () {
          handleRegenerateAssistant(msg);
        },
      },
      [makeEl("span", { html: ICONS.refresh }), makeEl("span", { text: "Regenerate" })]
    );
    var branchRespBtn = makeEl(
      "button",
      {
        type: "button",
        class: "turn-action-btn",
        title: "Branch a new conversation from here",
        onClick: function () {
          handleBranchFromMessage(msg.id);
        },
      },
      [makeEl("span", { html: ICONS.branch }), makeEl("span", { text: "Branch" })]
    );
    var actionsEl = makeEl("div", { class: "turn-actions" }, [
      copyRespBtn,
      regenBtn,
      branchRespBtn,
      msg.created_at
        ? makeEl("span", { class: "turn-timestamp", text: formatTimeShort(msg.created_at) })
        : null,
    ]);

    turnEl.appendChild(metaEl);
    turnEl.appendChild(toolsEl);
    turnEl.appendChild(subDockEl);
    turnEl.appendChild(proseEl);
    turnEl.appendChild(statusEl);
    turnEl.appendChild(actionsEl);

    var rec = {
      el: turnEl,
      metaEl: metaEl,
      toolsEl: toolsEl,
      subDockEl: subDockEl,
      proseEl: proseEl,
      statusEl: statusEl,
      msg: msg,
    };

    updateAssistantMeta(rec, msg);

    var toolEvents = parseJsonMaybe(msg.tool_events != null ? msg.tool_events : msg.tool_events_json, []);
    if (Array.isArray(toolEvents)) {
      for (var t = 0; t < toolEvents.length; t++) {
        createOrUpdateToolStep(toolsEl, toolEvents[t]);
      }
    }

    var saList = parseJsonMaybe(msg.subagents != null ? msg.subagents : msg.subagents_json, []);
    if (Array.isArray(saList) && saList.length) {
      for (var s = 0; s < saList.length; s++) {
        if (saList[s].id) {
          saList[s]._attachedToTurn = true;
          state.subagents[saList[s].id] = saList[s];
        }
      }
      renderSubagentGridInto(subDockEl, saList, "");
    }

    var content = msg.content || "";
    var isStreaming = String(msg.status || "").toLowerCase() === "streaming";
    state.streamBuffers[msg.id] = content;
    renderAssistantBody(rec, content, isStreaming);
    renderTurnStatusBanner(rec, msg.status, (msg.metadata && msg.metadata.error) || msg.error);

    return rec;
  }

  function updateAssistantMeta(rec, msg) {
    clearEl(rec.metaEl);
    rec.metaEl.appendChild(
      makeEl("span", { class: "turn-avatar turn-avatar--assistant", html: ICONS.spark })
    );
    rec.metaEl.appendChild(
      makeEl("span", { class: "turn-role-name", text: msg.role === "assistant" ? "Assistant" : (msg.role || "Assistant") })
    );
    if (msg.model) {
      rec.metaEl.appendChild(makeEl("span", { class: "turn-meta-chip", text: msg.model }));
    }
    if (msg.effort) {
      rec.metaEl.appendChild(
        makeEl("span", { class: "turn-meta-chip turn-meta-chip--effort", text: msg.effort })
      );
    }
    var metaObj = msg.metadata || {};
    if (metaObj.failover_from && metaObj.account_role) {
      rec.metaEl.appendChild(
        makeEl("span", {
          class: "turn-meta-chip",
          text: "Failover: @" + metaObj.failover_from + " -> @" + metaObj.account_role,
        })
      );
    } else if (metaObj.account_role && metaObj.account_role !== "altoy") {
      rec.metaEl.appendChild(makeEl("span", { class: "turn-meta-chip", text: "@" + metaObj.account_role }));
    }
    var tokenUsage = msg.token_usage || (msg.metadata && msg.metadata.token_usage) || null;
    var pill = renderTokenPill(tokenUsage);
    if (pill) rec.metaEl.appendChild(pill);
  }

  function renderAssistantBody(rec, content, isStreaming) {
    var md = getMd();
    if (!content && isStreaming) {
      var phaseLabel = (rec.msg && state.turnPhases[rec.msg.id]) || "Thinking…";
      clearEl(rec.proseEl);
      rec.proseEl.appendChild(
        makeEl("div", { class: "turn-thinking-placeholder" }, [
          makeEl("span", { class: "tool-spinner" }),
          makeEl("span", { class: "turn-phase-text", text: phaseLabel }),
        ])
      );
      return;
    }

    if (md && typeof md.renderInto === "function") {
      md.renderInto(rec.proseEl, content, openFile);
    } else {
      clearEl(rec.proseEl);
      rec.proseEl.appendChild(makeEl("div", { class: "md-prose", dir: "auto", text: redact(content) }));
    }

    if (isStreaming) {
      var cursor = makeEl("span", { class: "stream-cursor", "aria-hidden": "true" });
      var lastChild = rec.proseEl.lastElementChild;
      if (lastChild && lastChild.classList.contains("md-prose") && lastChild.lastElementChild) {
        lastChild.lastElementChild.appendChild(cursor);
      } else {
        rec.proseEl.appendChild(cursor);
      }
    }
  }

  function renderTurnStatusBanner(rec, status, errorMsg) {
    var st = String(status || "").toLowerCase();
    if (st === "error") {
      rec.statusEl.style.display = "flex";
      rec.statusEl.className = "turn-status-banner turn-status-banner--error";
      rec.statusEl.textContent = redact(errorMsg || "The turn ended with an error.");
    } else if (st === "cancelled" || st === "canceled" || st === "stopped") {
      rec.statusEl.style.display = "flex";
      rec.statusEl.className = "turn-status-banner turn-status-banner--cancelled";
      rec.statusEl.textContent = "Generation stopped.";
    } else {
      rec.statusEl.style.display = "none";
      rec.statusEl.textContent = "";
    }
  }

  function handleBranchFromMessage(msgId) {
    var api = getApi();
    var convId = state.activeConversation && state.activeConversation.id;
    if (!api || !convId || !api.branchConversation) return;
    api
      .branchConversation(convId, msgId)
      .then(function (res) {
        if (res && res.conversation) {
          toast("Branched conversation created", "success");
          var app = window.TCC && window.TCC.app;
          if (app && app.refreshBootstrap) {
            app.refreshBootstrap().then(function () {
              if (app.openConversation) app.openConversation(res.conversation.id);
            });
          }
        }
      })
      .catch(function (err) {
        toast("Branch failed: " + (err.message || err), "error");
      });
  }

  function openInlineEditMessage(msg) {
    var api = getApi();
    var convId = state.activeConversation && state.activeConversation.id;
    if (!api || !convId || !api.editConversationMessage) return;
    var next = window.prompt("Edit prompt and regenerate:", msg.content || "");
    if (next === null || !next.trim()) return;
    api
      .editConversationMessage(convId, msg.id, {
        content: next.trim(),
        regenerate: true,
        model: state.selectedModel || undefined,
        effort: state.selectedEffort || undefined,
        role: state.selectedRole || "auto",
      })
      .then(function () {
        var app = window.TCC && window.TCC.app;
        if (app && app.openConversation) app.openConversation(convId);
      })
      .catch(function (err) {
        toast("Edit failed: " + (err.message || err), "error");
      });
  }

  function handleRegenerateAssistant(assistantMsg) {
    var api = getApi();
    var convId = state.activeConversation && state.activeConversation.id;
    if (!api || !convId || !api.editConversationMessage) return;
    var targetUser = null;
    for (var i = 0; i < state.messages.length; i++) {
      if (state.messages[i].id === assistantMsg.id) {
        for (var j = i - 1; j >= 0; j--) {
          if (String(state.messages[j].role || "").toLowerCase() === "user") {
            targetUser = state.messages[j];
            break;
          }
        }
        break;
      }
    }
    if (!targetUser) {
      toast("Could not locate preceding prompt to regenerate.", "warning");
      return;
    }
    api
      .editConversationMessage(convId, targetUser.id, {
        content: targetUser.content,
        regenerate: true,
        model: state.selectedModel || undefined,
        effort: state.selectedEffort || undefined,
        role: state.selectedRole || "auto",
      })
      .then(function () {
        var app = window.TCC && window.TCC.app;
        if (app && app.openConversation) app.openConversation(convId);
      })
      .catch(function (err) {
        toast("Regenerate failed: " + (err.message || err), "error");
      });
  }

  function upsertAndRenderMessage(msg) {
    if (!msg) return;
    // Clear empty state when first message arrives
    var emptyEl = state.columnEl && state.columnEl.querySelector(".chat-empty");
    if (emptyEl) clearEl(state.columnEl);

    var id = msg.id || ("tmp-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7));
    msg.id = id;

    var existingIdx = -1;
    for (var i = 0; i < state.messages.length; i++) {
      if (state.messages[i].id === id) {
        existingIdx = i;
        break;
      }
    }
    if (existingIdx !== -1) {
      state.messages[existingIdx] = Object.assign({}, state.messages[existingIdx], msg);
    } else {
      state.messages.push(msg);
    }

    var rec = state.turnNodes[id];
    if (rec && msg.role !== "user") {
      rec.msg = Object.assign({}, rec.msg, msg);
      updateAssistantMeta(rec, rec.msg);
      if (msg.content != null) {
        state.streamBuffers[id] = msg.content;
        renderAssistantBody(rec, msg.content, String(msg.status || "").toLowerCase() === "streaming");
      }
      renderTurnStatusBanner(rec, msg.status, (msg.metadata && msg.metadata.error) || msg.error);
      return rec;
    }

    if (rec && msg.role === "user") return rec;

    var created = renderTurnElement(msg);
    state.turnNodes[id] = created;
    if (state.columnEl) state.columnEl.appendChild(created.el);
    return created;
  }

  function scheduleStreamRender(msgId) {
    if (state.pendingRaf[msgId]) return;
    state.pendingRaf[msgId] = true;
    var raf = window.requestAnimationFrame || function (cb) { return setTimeout(cb, 16); };
    raf(function () {
      state.pendingRaf[msgId] = false;
      var rec = state.turnNodes[msgId];
      if (!rec) return;
      var stick = isNearBottom();
      renderAssistantBody(rec, state.streamBuffers[msgId] || "", true);
      if (stick) scrollToBottom(true);
    });
  }

  /* ========================================================================
     10. Team & Squad Channel View
     ======================================================================== */

  function buildTeamShell(container) {
    clearEl(container);
    container.classList.add("team-view");

    var sidebar = makeEl("aside", { class: "team-sidebar", "aria-label": "Team channels" });
    var main = makeEl("div", { class: "team-main" });

    var filterPills = makeEl("div", { class: "team-filter-pills" });
    var searchInput = makeEl("input", {
      id: "team-search-input",
      name: "team_search",
      type: "search",
      class: "team-search-input",
      placeholder: "Search team messages…",
      "aria-label": "Search team messages",
    });
    searchInput.addEventListener("input", function () {
      state.teamSearchQuery = searchInput.value.trim().toLowerCase();
      renderTeamFeed();
    });

    var toolbar = makeEl("div", { class: "team-toolbar" }, [filterPills, searchInput]);
    var feed = makeEl("div", { class: "team-feed" });

    // Composer bar
    var replyBannerText = makeEl("span", { text: "" });
    var replyBanner = makeEl("div", { class: "team-reply-banner" }, [
      replyBannerText,
      makeEl("button", {
        type: "button",
        class: "team-reply-cancel",
        "aria-label": "Cancel reply",
        text: "×",
        onClick: function () {
          state.teamReplyTo = null;
          replyBanner.classList.remove("is-visible");
        },
      }),
    ]);

    var rolesList = MENTIONS.map(function (m) { return m.key; });
    var fromSelect = makeEl("select", { id: "team-from-select", name: "team_from", class: "team-select", "aria-label": "From role" });
    var toSelect = makeEl("select", { id: "team-to-select", name: "team_to", class: "team-select", "aria-label": "To role" });
    var typeSelect = makeEl("select", { id: "team-type-select", name: "team_type", class: "team-select", "aria-label": "Message type" });

    var senderDefault = (getStore() && getStore().get("settings") && getStore().get("settings").default_chat_sender) || "admin";
    for (var i = 0; i < rolesList.length; i++) {
      var r = rolesList[i];
      if (r !== "all") {
        fromSelect.appendChild(makeEl("option", { value: r, text: r, selected: r === senderDefault }));
      }
      toSelect.appendChild(makeEl("option", { value: r, text: r, selected: r === "all" }));
    }
    ["chat", "task", "handoff", "bug", "status"].forEach(function (tp) {
      typeSelect.appendChild(makeEl("option", { value: tp, text: capitalize(tp) }));
    });

    var controls = makeEl("div", { class: "team-composer-controls" }, [
      makeEl("label", { class: "team-select-group" }, ["From", fromSelect]),
      makeEl("label", { class: "team-select-group" }, ["To", toSelect]),
      makeEl("label", { class: "team-select-group" }, ["Type", typeSelect]),
    ]);

    var msgInput = makeEl("textarea", {
      id: "team-composer-input",
      name: "team_message",
      class: "team-composer-input",
      rows: "1",
      dir: "auto",
      placeholder: "Post a message, task, handoff, or bug report to the team…",
      "aria-label": "Team message",
    });
    msgInput.addEventListener("input", function () {
      autoResizeTextarea(msgInput, 140);
    });
    msgInput.addEventListener("keydown", function (ev) {
      if (ev.isComposing || ev.keyCode === 229) return;
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        sendTeamMessage();
      }
    });

    var sendBtn = makeEl("button", {
      type: "button",
      class: "composer-action-btn composer-send-btn",
      "aria-label": "Send team message",
      title: "Send team message",
      onClick: sendTeamMessage,
    });
    sendBtn.innerHTML = ICONS.send;

    var row = makeEl("div", { class: "team-composer-row" }, [msgInput, sendBtn]);
    var composer = makeEl("div", { class: "team-composer" }, [
      makeEl("div", { class: "team-composer-inner" }, [replyBanner, controls, row]),
    ]);

    main.appendChild(toolbar);
    main.appendChild(feed);
    main.appendChild(composer);
    container.appendChild(sidebar);
    container.appendChild(main);

    state.teamContainer = container;
    state.teamBuilt = true;
    state.teamEls = {
      sidebar: sidebar,
      filterPills: filterPills,
      searchInput: searchInput,
      feed: feed,
      replyBanner: replyBanner,
      replyBannerText: replyBannerText,
      fromSelect: fromSelect,
      toSelect: toSelect,
      typeSelect: typeSelect,
      msgInput: msgInput,
    };
    renderTeamFilterPills();
  }

  function renderTeamFilterPills() {
    var wrap = state.teamEls.filterPills;
    if (!wrap) return;
    clearEl(wrap);
    TEAM_MSG_TYPES.forEach(function (tp) {
      wrap.appendChild(
        makeEl("button", {
          type: "button",
          class: "team-filter-pill" + (state.teamFilterType === tp ? " is-active" : ""),
          text: capitalize(tp),
          onClick: function () {
            state.teamFilterType = tp;
            renderTeamFilterPills();
            renderTeamFeed();
          },
        })
      );
    });
  }

  function deriveTeamChannels(messages, explicitChannels) {
    var base = [{ id: "all", label: "All-Team" }];
    var fallbackSquads = [
      { id: "squad_1", label: "Squad 1 · Arch & Docs" },
      { id: "squad_2", label: "Squad 2 · Engineering" },
      { id: "squad_3", label: "Squad 3 · Media & QA" },
    ];
    var seen = Object.create(null);
    base.forEach(function (c) { seen[c.id] = c; });

    if (Array.isArray(explicitChannels) && explicitChannels.length) {
      explicitChannels.forEach(function (c) {
        var id = typeof c === "string" ? c : (c.id || c.name || "");
        if (!id || id === "ai_commander" || seen[id]) return;
        seen[id] = {
          id: id,
          label: (typeof c === "object" && (c.label || c.title)) || id,
          count: typeof c === "object" ? c.count : undefined,
        };
        base.push(seen[id]);
      });
    } else {
      fallbackSquads.forEach(function (c) {
        seen[c.id] = c;
        base.push(c);
      });
    }

    // Count messages per channel
    var counts = Object.create(null);
    counts.all = messages.length;
    for (var i = 0; i < messages.length; i++) {
      var m = messages[i];
      var ch = String(m.channel || "all").toLowerCase();
      counts[ch] = (counts[ch] || 0) + 1;
      if (!seen[ch]) {
        seen[ch] = { id: ch, label: m.channel || ch };
        base.push(seen[ch]);
      }
    }
    return base.map(function (c) {
      return {
        id: c.id,
        label: c.label,
        count: counts[c.id] != null ? counts[c.id] : (c.count || 0),
      };
    });
  }

  function renderTeamSidebar() {
    var sb = state.teamEls.sidebar;
    if (!sb) return;
    clearEl(sb);
    sb.appendChild(makeEl("div", { class: "team-sidebar-heading", text: "Channels" }));

    var list = deriveTeamChannels(state.teamMessages, state.teamChannels);
    list.forEach(function (ch) {
      sb.appendChild(
        makeEl(
          "button",
          {
            type: "button",
            class: "team-channel-btn" + (state.teamActiveChannel === ch.id ? " is-active" : ""),
            onClick: function () {
              state.teamActiveChannel = ch.id;
              var store = getStore();
              if (store) store.set({ teamChannel: ch.id });
              renderTeamSidebar();
              renderTeamFeed();
            },
          },
          [
            makeEl("span", { class: "team-channel-name", text: ch.label }),
            makeEl("span", { class: "team-channel-count", text: String(ch.count || 0) }),
          ]
        )
      );
    });
  }

  function renderTeamFeed() {
    var feed = state.teamEls.feed;
    if (!feed) return;
    clearEl(feed);

    var ch = String(state.teamActiveChannel || "all").toLowerCase();
    var tp = String(state.teamFilterType || "all").toLowerCase();
    var q = state.teamSearchQuery || "";

    var msgById = Object.create(null);
    for (var k = 0; k < state.teamMessages.length; k++) {
      if (state.teamMessages[k].id) msgById[state.teamMessages[k].id] = state.teamMessages[k];
    }

    var filtered = state.teamMessages.filter(function (m) {
      if (ch !== "all") {
        var mc = String(m.channel || "all").toLowerCase();
        var sRole = String(m.sender || "").toLowerCase();
        var rRole = String(m.recipient || "").toLowerCase();
        if (mc !== ch && sRole !== ch && rRole !== ch) return false;
      }
      if (tp !== "all" && String(m.msg_type || "chat").toLowerCase() !== tp) return false;
      if (q) {
        var hay = [m.sender, m.recipient, m.content, m.msg_type, m.channel]
          .join(" ")
          .toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    if (!filtered.length) {
      feed.appendChild(
        makeEl("div", { class: "team-empty", text: "No messages match this channel or filter yet." })
      );
      return;
    }

    var md = getMd();
    for (var i = 0; i < filtered.length; i++) {
      var m = filtered[i];
      var sender = m.sender || "unknown";
      var recipient = m.recipient || "all";
      var msgType = String(m.msg_type || "chat").toLowerCase();
      var pillCls = "msg-type-pill msg-type-pill--" + (TEAM_MSG_TYPES.indexOf(msgType) > 0 ? msgType : "chat");

      var avatar = makeEl("div", {
        class: "team-avatar",
        style: "background:" + roleAvatarColor(sender),
        text: roleInitials(sender),
      });

      var bodyWrap = makeEl("div", { class: "team-msg-body" });
      if (md && md.renderInto) {
        md.renderInto(bodyWrap, m.content || "", openFile);
      } else {
        bodyWrap.appendChild(makeEl("div", { class: "md-prose", dir: "auto", text: redact(m.content || "") }));
      }

      var replyRefEl = null;
      if (m.parent_id) {
        var parent = msgById[m.parent_id];
        var preview = parent
          ? "Replying to " + (parent.sender || "message") + ": " + redact(String(parent.content || "").slice(0, 72))
          : "Replying to thread #" + String(m.parent_id).slice(0, 8);
        replyRefEl = makeEl("div", { class: "team-msg-reply-ref", dir: "auto", text: preview });
      }

      (function (msgObj) {
        var replyBtn = makeEl(
          "button",
          {
            type: "button",
            class: "team-reply-btn",
            onClick: function () {
              state.teamReplyTo = msgObj;
              if (state.teamEls.replyBanner && state.teamEls.replyBannerText) {
                state.teamEls.replyBannerText.textContent =
                  "Replying to " + (msgObj.sender || "message") + ": " + redact(String(msgObj.content || "").slice(0, 60));
                state.teamEls.replyBanner.classList.add("is-visible");
              }
              if (state.teamEls.toSelect && msgObj.sender) {
                state.teamEls.toSelect.value = msgObj.sender;
              }
              if (state.teamEls.msgInput) state.teamEls.msgInput.focus();
            },
          },
          [makeEl("span", { html: ICONS.reply }), makeEl("span", { text: "Reply" })]
        );

        var card = makeEl("article", { class: "team-msg" }, [
          avatar,
          makeEl("div", { class: "team-msg-main" }, [
            makeEl("div", { class: "team-msg-head" }, [
              makeEl("span", { class: "team-msg-sender", text: sender }),
              makeEl("span", { class: "team-msg-arrow", text: "→" }),
              makeEl("span", { class: "team-msg-recipient", text: recipient }),
              makeEl("span", { class: pillCls, text: msgType }),
              makeEl("span", {
                class: "team-msg-time",
                text: formatRelTime(m.ts || m.created_at || m.timestamp),
              }),
            ]),
            replyRefEl,
            bodyWrap,
            makeEl("div", { class: "team-msg-footer" }, [
              makeEl("span", { class: "team-msg-channel-tag", text: "#" + (m.channel || "all") }),
              replyBtn,
            ]),
          ]),
        ]);
        feed.appendChild(card);
      })(m);
    }

    feed.scrollTop = feed.scrollHeight;
  }

  function sendTeamMessage() {
    var input = state.teamEls.msgInput;
    if (!input) return;
    var text = input.value.trim();
    if (!text) return;
    var api = getApi();
    if (!api || !api.postTeamMessage) {
      toast("Team API unavailable", "error");
      return;
    }
    var payload = {
      sender: state.teamEls.fromSelect.value || "admin",
      recipient: state.teamEls.toSelect.value || "all",
      channel: state.teamActiveChannel || "all",
      msg_type: state.teamEls.typeSelect.value || "chat",
      content: text,
    };
    if (state.teamReplyTo && state.teamReplyTo.id) {
      payload.parent_id = state.teamReplyTo.id;
    }

    input.value = "";
    autoResizeTextarea(input, 140);

    api
      .postTeamMessage(payload)
      .then(function () {
        state.teamReplyTo = null;
        if (state.teamEls.replyBanner) state.teamEls.replyBanner.classList.remove("is-visible");
      })
      .catch(function (err) {
        input.value = text;
        autoResizeTextarea(input, 140);
        toast("Failed to post team message: " + (err.message || err), "error");
      });
  }

  /* ========================================================================
     11. Public Contract Methods (window.TCC.chat)
     ======================================================================== */

  function init(chatContainer, teamContainer) {
    if (chatContainer) buildChatShell(chatContainer);
    if (teamContainer) buildTeamShell(teamContainer);
    renderEmptyState();
    if (teamContainer) {
      renderTeamSidebar();
      renderTeamFeed();
    }
    var store = getStore();
    if (store && typeof store.subscribe === "function" && !state._accountsSubscribed) {
      state._accountsSubscribed = true;
      store.subscribe(function (_st, changedKeys) {
        if (!Array.isArray(changedKeys) || changedKeys.indexOf("accounts") !== -1 || changedKeys.indexOf("modelsConf") !== -1) {
          populateRoleMenu();
          reconcileModelForRole(false);
        }
      });
    }
  }

  function renderConversation(conv, messages) {
    if (!state.columnEl) return;
    state.activeConversation = conv || null;
    state.messages = Array.isArray(messages) ? messages.slice() : [];
    state.turnNodes = Object.create(null);
    state.toolNodes = Object.create(null);
    state.streamBuffers = Object.create(null);
    state.turnToMsgId = Object.create(null);
    state.streamingTurnId = null;
    state.streamingConvId = null;
    state.streamingMsgId = null;
    var saKeys = Object.keys(state.subagents);
    for (var ski = 0; ski < saKeys.length; ski++) {
      state.subagents[saKeys[ski]]._attachedToTurn = false;
    }

    if (conv && conv.model) state.selectedModel = conv.model;
    if (conv && conv.effort) state.selectedEffort = conv.effort;
    updateComposerModels(state.models, state.selectedModel, state.selectedEffort);

    clearEl(state.columnEl);
    if (!state.messages.length) {
      renderEmptyState();
    } else {
      for (var i = 0; i < state.messages.length; i++) {
        var msg = state.messages[i];
        var rec = renderTurnElement(msg);
        if (msg.id) state.turnNodes[msg.id] = rec;
        state.columnEl.appendChild(rec.el);
        if (String(msg.status || "").toLowerCase() === "streaming") {
          state.streamingTurnId = msg.id;
          state.streamingMsgId = msg.id;
          state.streamingConvId = conv ? conv.id : null;
        }
      }
    }

    refreshGlobalSubagentDock();
    updateComposerHint();
    syncActionButton();
    scrollToBottom(true);
  }

  function newConversationDraft() {
    state.activeConversation = null;
    state.messages = [];
    state.turnNodes = Object.create(null);
    state.toolNodes = Object.create(null);
    state.streamBuffers = Object.create(null);
    state.turnToMsgId = Object.create(null);
    state.streamingTurnId = null;
    state.streamingConvId = null;
    state.streamingMsgId = null;
    var draftSaKeys = Object.keys(state.subagents);
    for (var dsi = 0; dsi < draftSaKeys.length; dsi++) {
      state.subagents[draftSaKeys[dsi]]._attachedToTurn = false;
    }
    var store = getStore();
    if (store) {
      store.set({ activeConversationId: null, messages: [], streamingTurnId: null });
    }
    if (state.columnEl) renderEmptyState();
    refreshGlobalSubagentDock();
    updateComposerHint();
    syncActionButton();
    focusComposer();
  }

  function focusComposer() {
    if (state.composerInput && typeof state.composerInput.focus === "function") {
      state.composerInput.focus();
    }
  }

  function renderTeamView(messages, channels, activeChannel) {
    if (!state.teamBuilt && state.teamContainer) {
      buildTeamShell(state.teamContainer);
    }
    if (Array.isArray(messages)) state.teamMessages = messages.slice();
    if (Array.isArray(channels)) state.teamChannels = channels.slice();
    if (activeChannel) state.teamActiveChannel = activeChannel;
    if (!state.teamBuilt) return;
    renderTeamSidebar();
    renderTeamFeed();
  }

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    var data = evt.data || {};
    var currentConvId = state.activeConversation && state.activeConversation.id;

    switch (evt.type) {
      case "chat_message": {
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        if (data.message) {
          var stick = isNearBottom();
          upsertAndRenderMessage(data.message);
          if (String(data.message.status || "").toLowerCase() === "streaming") {
            state.streamingTurnId = data.turn_id || data.message.id;
            state.streamingMsgId = data.message.id;
            state.streamingConvId = data.conversation_id || currentConvId;
            if (data.turn_id && data.message.id) state.turnToMsgId[data.turn_id] = data.message.id;
            syncActionButton();
          }
          updateComposerHint();
          if (stick) scrollToBottom(true);
        }
        break;
      }

      case "chat_chunk": {
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        var msgId = data.message_id || (data.turn_id && state.turnToMsgId[data.turn_id]) || data.turn_id;
        if (!msgId) break;
        if (data.turn_id) state.turnToMsgId[data.turn_id] = msgId;
        var rec = state.turnNodes[msgId];
        if (!rec) {
          rec = upsertAndRenderMessage({
            id: msgId,
            role: "assistant",
            content: "",
            model: state.selectedModel,
            effort: state.selectedEffort,
            status: "streaming",
          });
        }
        state.streamingTurnId = data.turn_id || msgId;
        state.streamingMsgId = msgId;
        state.streamingConvId = data.conversation_id || currentConvId;
        state.streamBuffers[msgId] = (state.streamBuffers[msgId] || "") + (data.delta || "");
        scheduleStreamRender(msgId);
        syncActionButton();
        break;
      }

      case "turn_phase": {
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        var pMsgId = data.message_id || (data.turn_id && state.turnToMsgId[data.turn_id]) || data.turn_id;
        if (!pMsgId) break;
        var pLabel = data.label || "Thinking…";
        state.turnPhases[pMsgId] = pLabel;
        var pRec = state.turnNodes[pMsgId];
        if (!pRec) {
          pRec = upsertAndRenderMessage({
            id: pMsgId,
            role: "assistant",
            content: "",
            model: state.selectedModel,
            effort: state.selectedEffort,
            status: "streaming",
          });
        }
        if (pRec && !state.streamBuffers[pMsgId]) {
          renderAssistantBody(pRec, "", true);
        }
        break;
      }

      case "tool_event": {
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        var tMsgId = data.message_id || (data.turn_id && state.turnToMsgId[data.turn_id]) || data.turn_id;
        var tEvent = data.event;
        if (!tEvent) break;
        if (data.turn_id && tMsgId) state.turnToMsgId[data.turn_id] = tMsgId;
        var tRec = (tMsgId && state.turnNodes[tMsgId]) || null;
        if (!tRec && tMsgId) {
          tRec = upsertAndRenderMessage({
            id: tMsgId,
            role: "assistant",
            content: "",
            model: state.selectedModel,
            effort: state.selectedEffort,
            status: "streaming",
          });
        }
        if (tRec && tRec.toolsEl) {
          var stickTool = isNearBottom();
          createOrUpdateToolStep(tRec.toolsEl, tEvent);
          if (stickTool) scrollToBottom(true);
        }
        break;
      }

      case "subagent_update": {
        var sa = data.subagent || data;
        if (!sa || !sa.id) break;
        var prev = state.subagents[sa.id] || {};
        var merged = Object.assign({}, prev, sa);
        state.subagents[sa.id] = merged;

        // If belonging to active turn in view, render inline in that turn's dock
        var targetTurn = null;
        if (sa.message_id && state.turnNodes[sa.message_id]) targetTurn = state.turnNodes[sa.message_id];
        else if (sa.turn_id && state.turnNodes[sa.turn_id]) targetTurn = state.turnNodes[sa.turn_id];
        else if (merged.conversation_id && merged.conversation_id === currentConvId && state.streamingMsgId) {
          targetTurn = state.turnNodes[state.streamingMsgId];
        }

        if (targetTurn && targetTurn.subDockEl) {
          merged._attachedToTurn = true;
          var attached = [];
          var keys = Object.keys(state.subagents);
          for (var i = 0; i < keys.length; i++) {
            var item = state.subagents[keys[i]];
            if (
              item._attachedToTurn &&
              (item.message_id === (targetTurn.msg && targetTurn.msg.id) ||
                item.turn_id === (targetTurn.msg && targetTurn.msg.id) ||
                (item.conversation_id === currentConvId && !item.message_id))
            ) {
              attached.push(item);
            }
          }
          renderSubagentGridInto(targetTurn.subDockEl, attached, "");
        }
        refreshGlobalSubagentDock();
        break;
      }

      case "token_update": {
        if (data.summary) updateComposerHint(data.summary);
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        var tokMsgId = data.message_id || (data.turn_id && state.turnToMsgId[data.turn_id]) || data.turn_id;
        var tokRec = tokMsgId && state.turnNodes[tokMsgId];
        if (tokRec && data.usage) {
          tokRec.msg = Object.assign({}, tokRec.msg, { token_usage: data.usage });
          updateAssistantMeta(tokRec, tokRec.msg);
        }
        break;
      }

      case "turn_complete": {
        if (data.conversation_id && currentConvId && data.conversation_id !== currentConvId) break;
        var finalMsg = data.message || null;
        var finId =
          (finalMsg && finalMsg.id) ||
          data.message_id ||
          (data.turn_id && state.turnToMsgId[data.turn_id]) ||
          data.turn_id;
        if (finId) {
          var finalContent =
            (finalMsg && finalMsg.content != null)
              ? finalMsg.content
              : (state.streamBuffers[finId] || "");
          var updated = Object.assign({}, finalMsg || {}, {
            id: finId,
            role: (finalMsg && finalMsg.role) || "assistant",
            content: finalContent,
            status: data.status || (finalMsg && finalMsg.status) || "done",
            error: data.error || (finalMsg && finalMsg.error),
          });
          upsertAndRenderMessage(updated);
        }
        state.streamingTurnId = null;
        state.streamingConvId = null;
        state.streamingMsgId = null;
        var store = getStore();
        if (store) store.set({ streamingTurnId: null });
        syncActionButton();
        updateComposerHint();
        scrollToBottom(false);
        break;
      }

      case "team_message": {
        var tMsg = data.message || data;
        if (!tMsg) break;
        var dup = tMsg.id && state.teamMessages.some(function (x) { return x.id === tMsg.id; });
        if (!dup) state.teamMessages.push(tMsg);
        if (state.teamBuilt) {
          renderTeamSidebar();
          renderTeamFeed();
        }
        break;
      }

      case "worker_status": {
        // Reflect running external worker cleanly as a lightweight card if active
        if (data && data.active && data.role) {
          var wId = "worker-" + data.role;
          state.subagents[wId] = Object.assign({}, state.subagents[wId] || {}, {
            id: wId,
            role: data.role,
            squad: data.squad,
            email: data.email || data.account,
            model: data.model,
            effort: data.effort,
            status: "running",
            focus: data.task || data.focus || "Running worker task…",
            started_at: data.started_at || Date.now(),
            kind: "worker",
          });
          refreshGlobalSubagentDock();
        } else if (data && !data.active) {
          var keysW = Object.keys(state.subagents);
          for (var wi = 0; wi < keysW.length; wi++) {
            if (keysW[wi].indexOf("worker-") === 0) {
              state.subagents[keysW[wi]].status = "done";
            }
          }
          refreshGlobalSubagentDock();
        }
        break;
      }

      case "safety_violation": {
        renderSafetyNoticeBanner(data || null, (data && data.reason_ar) || "");
        break;
      }

      default:
        break;
    }
  }

  window.TCC.chat = {
    init: init,
    renderConversation: renderConversation,
    handleWsEvent: handleWsEvent,
    renderTeamView: renderTeamView,
    updateComposerModels: updateComposerModels,
    focusComposer: focusComposer,
    newConversationDraft: newConversationDraft,
  };
})();
