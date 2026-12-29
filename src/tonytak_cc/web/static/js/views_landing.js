/* tonytak Control Center — Landing / Welcome Page & Dedicated Google Chrome Sign-In View
 * Exports:
 *   window.TCC.landing = { init, renderLanding, renderChromeLogin, handleWsEvent }
 * Strict XSS safety: DOM APIs + textContent + createElementNS only.
 * Zero external URLs / CDNs. Full Dark & Light theme parity.
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  window.TCC = window.TCC || {};
  const TCC = window.TCC;

  const SQUAD_OPTIONS = [
    "Supreme Commander",
    "Squad 1: Architecture & Docs",
    "Squad 2: Engineering & Build",
    "Squad 3: Media & QA",
    "Other / System",
  ];

  const PRESET_ROLES = [
    { role: "architect", squad: "Squad 1: Architecture & Docs" },
    { role: "docs", squad: "Squad 1: Architecture & Docs" },
    { role: "worker_1", squad: "Squad 1: Architecture & Docs" },
    { role: "frontend", squad: "Squad 2: Engineering & Build" },
    { role: "worker_2", squad: "Squad 2: Engineering & Build" },
    { role: "worker_3", squad: "Squad 2: Engineering & Build" },
    { role: "worker_7", squad: "Squad 2: Engineering & Build" },
    { role: "media_qa", squad: "Squad 3: Media & QA" },
    { role: "worker_9", squad: "Squad 3: Media & QA" },
    { role: "worker_10", squad: "Squad 3: Media & QA" },
  ];

  const ROLE_COLORS = {
    admin: "#34d399",
    altoy: "#34d399",
    owner: "#34d399",
    architect: "#4f9cf9",
    docs: "#60a5fa",
    worker_1: "#22d3ee",
    frontend: "#a78bfa",
    worker_2: "#c084fc",
    worker_3: "#818cf8",
    worker_7: "#e879f9",
    media_qa: "#fbbf24",
    worker_9: "#f59e0b",
    worker_10: "#fb923c",
  };

  const AVATAR_PALETTE = [
    "#2563eb",
    "#7c3aed",
    "#059669",
    "#d97706",
    "#0891b2",
    "#db2777",
    "#4f46e5",
    "#0d9488",
  ];

  const STATE_LABELS = {
    active: "Active",
    needs_verification: "Needs Verification",
    not_signed_in: "Not Signed In",
    unlinked_chrome: "Unlinked",
    error: "Error",
    not_checked: "Not Checked",
  };

  /* ================= Module State ================= */

  let _containers = { landing: null, login: null };
  let _subscribed = false;

  // Landing state
  let _warmupPending = false;
  let _landingRefs = null;

  // Chrome Login state
  let _selectedChromeDir = "";
  let _roleValue = "";
  let _roleManuallyEdited = false;
  let _squadValue = "Squad 2: Engineering & Build";
  let _chromeSearch = "";
  let _removeRole = "";
  let _loginBusy = false;
  let _activeLoginRole = "";
  let _lastVerifiedRole = "";
  let _rescanning = false;
  const _dismissedVerifyKeys = new Set();
  let _logLines = [];
  let _loginRefs = null;

  /* ================= Safe Core Accessors ================= */

  function store() {
    return TCC.store || { get: () => undefined, set: () => {}, subscribe: () => () => {} };
  }

  function api() {
    return TCC.api || {};
  }

  function dom() {
    return TCC.dom || {};
  }

  function mk(tag, attrs, children) {
    if (dom().el) return dom().el(tag, attrs, children);
    const node = document.createElement(tag);
    if (attrs && typeof attrs === "object") {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === undefined || v === null || v === false) return;
        if (k === "class" || k === "className") node.className = String(v);
        else if (k === "text" || k === "textContent") node.textContent = String(v);
        else if (k === "value") node.value = String(v);
        else if (k === "checked") node.checked = Boolean(v);
        else if (k === "disabled") node.disabled = Boolean(v);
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
      node.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  function clearNode(node) {
    if (!node) return;
    if (dom().clear) {
      dom().clear(node);
      return;
    }
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function replaceChildrenNodes(parent, nodes) {
    if (!parent) return;
    clearNode(parent);
    for (let i = 0; i < nodes.length; i++) {
      if (nodes[i]) parent.appendChild(nodes[i]);
    }
  }

  function toast(msg, kind) {
    if (dom().toast) dom().toast(msg, kind || "info");
  }

  function navigateTo(route, opts) {
    if (TCC.app && typeof TCC.app.navigate === "function") {
      TCC.app.navigate(route, opts);
    }
  }

  /* ================= SVG Builders (createElementNS only) ================= */

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs && typeof attrs === "object") {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i++) {
        node.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    return node;
  }

  function googleLogoSvg(size) {
    const s = size || 16;
    const svg = svgEl("svg", {
      width: s,
      height: s,
      viewBox: "0 0 24 24",
      fill: "none",
      "aria-hidden": "true",
    });
    svg.appendChild(
      svgEl("path", {
        fill: "#4285F4",
        d: "M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z",
      })
    );
    svg.appendChild(
      svgEl("path", {
        fill: "#34A853",
        d: "M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z",
      })
    );
    svg.appendChild(
      svgEl("path", {
        fill: "#FBBC05",
        d: "M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z",
      })
    );
    svg.appendChild(
      svgEl("path", {
        fill: "#EA4335",
        d: "M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z",
      })
    );
    return svg;
  }

  function strokeIcon(name, size) {
    const s = size || 16;
    const svg = svgEl("svg", {
      width: s,
      height: s,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": "1.8",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    });

    const specs = {
      zap: [["polygon", { points: "13 2 3 14 12 14 11 22 21 10 12 10 13 2" }]],
      chat: [["path", { d: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" }]],
      users: [
        ["path", { d: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" }],
        ["circle", { cx: "9", cy: "7", r: "3.5" }],
        ["path", { d: "M22 21v-2a4 4 0 0 0-3-3.87" }],
        ["path", { d: "M16 3.13a3.5 3.5 0 0 1 0 6.74" }],
      ],
      layers: [
        ["path", { d: "M12 2L2 7l10 5 10-5-10-5z" }],
        ["path", { d: "M2 17l10 5 10-5" }],
        ["path", { d: "M2 12l10 5 10-5" }],
      ],
      gauge: [
        ["path", { d: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z" }],
        ["path", { d: "M12 14l4-4" }],
        ["path", { d: "M12 8v1" }],
      ],
      sliders: [
        ["line", { x1: "4", y1: "21", x2: "4", y2: "14" }],
        ["line", { x1: "4", y1: "10", x2: "4", y2: "3" }],
        ["line", { x1: "12", y1: "21", x2: "12", y2: "12" }],
        ["line", { x1: "12", y1: "8", x2: "12", y2: "3" }],
        ["line", { x1: "20", y1: "21", x2: "20", y2: "16" }],
        ["line", { x1: "20", y1: "12", x2: "20", y2: "3" }],
        ["line", { x1: "1", y1: "14", x2: "7", y2: "14" }],
        ["line", { x1: "9", y1: "8", x2: "15", y2: "8" }],
        ["line", { x1: "17", y1: "16", x2: "23", y2: "16" }],
      ],
      refresh: [
        ["path", { d: "M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" }],
        ["polyline", { points: "3 3 3 8 8 8" }],
        ["path", { d: "M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" }],
        ["polyline", { points: "16 16 21 16 21 21" }],
      ],
      search: [
        ["circle", { cx: "11", cy: "11", r: "7" }],
        ["line", { x1: "20", y1: "20", x2: "16.2", y2: "16.2" }],
      ],
      check: [["polyline", { points: "20 6 9 17 4 12" }]],
      alert: [
        ["path", { d: "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" }],
        ["line", { x1: "12", y1: "9", x2: "12", y2: "13" }],
        ["line", { x1: "12", y1: "17", x2: "12.01", y2: "17" }],
      ],
      external: [
        ["path", { d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" }],
        ["polyline", { points: "15 3 21 3 21 9" }],
        ["line", { x1: "10", y1: "14", x2: "21", y2: "3" }],
      ],
      trash: [
        ["polyline", { points: "3 6 5 6 21 6" }],
        ["path", { d: "M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" }],
        ["path", { d: "M10 11v6M14 11v6" }],
      ],
      arrowLeft: [
        ["line", { x1: "19", y1: "12", x2: "5", y2: "12" }],
        ["polyline", { points: "12 19 5 12 12 5" }],
      ],
      arrowRight: [
        ["line", { x1: "5", y1: "12", x2: "19", y2: "12" }],
        ["polyline", { points: "12 5 19 12 12 19" }],
      ],
      plus: [
        ["line", { x1: "12", y1: "5", x2: "12", y2: "19" }],
        ["line", { x1: "5", y1: "12", x2: "19", y2: "12" }],
      ],
      terminal: [
        ["polyline", { points: "4 17 10 11 4 5" }],
        ["line", { x1: "12", y1: "19", x2: "20", y2: "19" }],
      ],
      shield: [
        ["path", { d: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" }],
        ["path", { d: "M9.5 12l1.8 1.8 3.7-3.8" }],
      ],
    };

    const list = specs[name] || specs.zap;
    for (let i = 0; i < list.length; i++) {
      svg.appendChild(svgEl(list[i][0], list[i][1]));
    }
    return svg;
  }

  /* ================= Data Normalization Helpers ================= */

  function parseQuotaPct(slot) {
    if (!slot || typeof slot !== "object") return null;
    if (typeof slot.percent === "number" && slot.available !== false) {
      return Math.max(0, Math.min(100, Math.round(slot.percent)));
    }
    const raw = String(slot.pct || slot.text || "").trim();
    if (!raw || raw.toLowerCase() === "disabled") return null;
    const m = raw.match(/(\d+)/);
    return m ? Math.max(0, Math.min(100, Number(m[1]))) : null;
  }

  function getAccountsList() {
    const raw = store().get("accounts");
    return Array.isArray(raw) ? raw : [];
  }

  function getServerHealth() {
    const h = store().get("serverHealth") || store().get("server_health");
    return h && typeof h === "object" ? h : { state: "idle" };
  }

  function computeQuotaStats(accounts) {
    const kpis = store().get("kpis") || {};
    const ts = store().get("tokenSummary") || {};
    const qs = ts.quota_summary || {};

    const activeCount =
      accounts.length > 0
        ? accounts.filter((a) => String(a.state || "").toLowerCase() === "active").length
        : Number(kpis.active || qs.connected_accounts || 0);
    const totalCount =
      accounts.length > 0
        ? accounts.length
        : Number(kpis.total || qs.total_accounts || 0);

    let weeklyPct = qs.avg_gemini_weekly_pct ?? kpis.avg_weekly_quota ?? null;
    if (weeklyPct === null || weeklyPct === undefined) {
      const vals = [];
      accounts.forEach((a) => {
        const p = parseQuotaPct(a.gemini_weekly || (a.usage && a.usage.gemini_weekly));
        if (p !== null) vals.push(p);
      });
      if (vals.length > 0) {
        weeklyPct = Math.round(vals.reduce((sum, n) => sum + n, 0) / vals.length);
      }
    } else if (Number.isFinite(Number(weeklyPct))) {
      weeklyPct = Math.round(Number(weeklyPct));
    } else {
      weeklyPct = null;
    }

    return { activeCount, totalCount, weeklyPct };
  }

  function getMergedChromeProfiles() {
    const rawAll = Array.isArray(store().get("chromeProfiles")) ? store().get("chromeProfiles") : [];
    const rawUnlinked = Array.isArray(store().get("unlinkedChrome")) ? store().get("unlinkedChrome") : [];
    const accounts = getAccountsList();

    const accByChromeDir = new Map();
    const accByEmail = new Map();
    accounts.forEach((a) => {
      if (a.chrome_profile_dir) accByChromeDir.set(String(a.chrome_profile_dir), a);
      if (a.email) accByEmail.set(String(a.email).toLowerCase(), a);
    });

    const byDir = new Map();
    const ingest = (cp) => {
      if (!cp || typeof cp !== "object") return;
      const dir = String(cp.profile_dir || cp.chrome_profile_dir || "").trim();
      if (!dir) return;
      const prev = byDir.get(dir) || {};
      const linkedAcc =
        accByChromeDir.get(dir) ||
        (cp.email ? accByEmail.get(String(cp.email).toLowerCase()) : null) ||
        null;

      byDir.set(dir, {
        profile_dir: dir,
        display_name: cp.display_name || prev.display_name || cp.gaia_name || dir,
        email: cp.email || prev.email || (linkedAcc && linkedAcc.email) || "",
        gaia_name: cp.gaia_name || prev.gaia_name || "",
        ai_subscription_tier: cp.ai_subscription_tier || prev.ai_subscription_tier || "",
        linked_role: cp.linked_role || prev.linked_role || (linkedAcc && linkedAcc.role) || "",
        linked_state: (linkedAcc && linkedAcc.state) || cp.state || prev.linked_state || "unlinked_chrome",
        linked_squad: (linkedAcc && linkedAcc.squad) || "",
      });
    };

    rawAll.forEach(ingest);
    rawUnlinked.forEach(ingest);

    return Array.from(byDir.values());
  }

  function getUnlinkedCount() {
    const unlinked = store().get("unlinkedChrome");
    if (Array.isArray(unlinked) && unlinked.length > 0) return unlinked.length;
    const profiles = getMergedChromeProfiles();
    return profiles.filter((p) => !p.linked_role).length;
  }

  function roleColor(role) {
    return ROLE_COLORS[String(role || "").toLowerCase()] || "#4f9cf9";
  }

  function avatarColor(seed) {
    const str = String(seed || "G");
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
      hash = (hash * 31 + str.charCodeAt(i)) >>> 0;
    }
    return AVATAR_PALETTE[hash % AVATAR_PALETTE.length];
  }

  function avatarInitial(name, email, dir) {
    const source = String(name || email || dir || "G").trim();
    if (!source) return "G";
    const parts = source.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return (parts[0][0] + parts[1][0]).toUpperCase();
    }
    return source.slice(0, 1).toUpperCase();
  }

  function suggestNextFreeRole(accounts) {
    const used = new Set(accounts.map((a) => String(a.role || "").toLowerCase()));
    for (let i = 0; i < PRESET_ROLES.length; i++) {
      if (!used.has(PRESET_ROLES[i].role)) {
        return PRESET_ROLES[i];
      }
    }
    for (let n = 4; n <= 50; n++) {
      const candidate = `worker_${n}`;
      if (!used.has(candidate)) {
        return { role: candidate, squad: "Squad 2: Engineering & Build" };
      }
    }
    return { role: "worker_custom", squad: "Squad 2: Engineering & Build" };
  }

  function inferSquadForRole(role) {
    const r = String(role || "").toLowerCase();
    if (r === "altoy" || r === "admin" || r === "owner") return "Supreme Commander";
    const found = PRESET_ROLES.find((p) => p.role === r);
    if (found) return found.squad;
    const existing = getAccountsList().find((a) => String(a.role || "").toLowerCase() === r);
    if (existing && existing.squad) return existing.squad;
    return "";
  }

  function nowStamp() {
    try {
      return new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      });
    } catch (_err) {
      return "now";
    }
  }

  function pushConsoleLog(text, level) {
    const clean = String(text || "").trim();
    if (!clean) return;
    const entry = { ts: nowStamp(), text: clean, level: level || "info" };
    _logLines.push(entry);
    if (_logLines.length > 200) {
      _logLines = _logLines.slice(-200);
    }
    appendConsoleLineToDom(entry);
  }

  function appendConsoleLineToDom(entry) {
    if (!_loginRefs || !_loginRefs.consoleEl || !_loginRefs.consoleEl.isConnected) return;
    const box = _loginRefs.consoleEl;
    const placeholder = box.querySelector("[data-placeholder='1']");
    if (placeholder) placeholder.remove();

    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 36;
    const lvlCls =
      entry.level === "error"
        ? " is-error"
        : entry.level === "warn"
          ? " is-warn"
          : entry.level === "success"
            ? " is-success"
            : "";

    box.appendChild(
      mk("div", { class: `login-console-line${lvlCls}` }, [
        mk("span", { class: "login-console-ts", text: `[${entry.ts}]` }),
        mk("span", { class: "login-console-msg", text: entry.text }),
      ])
    );
    while (box.children.length > 200) {
      box.removeChild(box.firstChild);
    }
    if (nearBottom) {
      box.scrollTop = box.scrollHeight;
    }
  }

  function stateBadgeClass(state) {
    switch (String(state || "").toLowerCase()) {
      case "active":
        return "badge badge-success";
      case "needs_verification":
        return "badge badge-warning";
      case "error":
        return "badge badge-danger";
      case "not_signed_in":
        return "badge badge-info";
      default:
        return "badge badge-muted";
    }
  }

  function quotaFillClass(pct) {
    if (pct === null || pct === undefined) return "landing-mini-bar-fill";
    if (pct >= 60) return "landing-mini-bar-fill is-good";
    if (pct >= 25) return "landing-mini-bar-fill is-warn";
    return "landing-mini-bar-fill is-low";
  }

  async function reloadAccountsAndChrome() {
    const jobs = [];
    if (typeof api().getAccounts === "function") {
      jobs.push(
        api()
          .getAccounts()
          .then((res) => {
            if (!res) return;
            const patch = {};
            if (Array.isArray(res.accounts)) patch.accounts = res.accounts;
            if (res.kpis) patch.kpis = res.kpis;
            if (Array.isArray(res.unlinked_chrome)) patch.unlinkedChrome = res.unlinked_chrome;
            store().set(patch);
          })
          .catch(() => {})
      );
    }
    if (typeof api().getChromeProfiles === "function") {
      jobs.push(
        api()
          .getChromeProfiles()
          .then((res) => {
            if (!res) return;
            const profiles = Array.isArray(res) ? res : res.profiles || res.chrome_profiles || [];
            const unlinked = Array.isArray(res && res.unlinked)
              ? res.unlinked
              : profiles.filter((p) => !p.linked_role);
            store().set({ chromeProfiles: profiles, unlinkedChrome: unlinked });
          })
          .catch(() => {})
      );
    }
    await Promise.all(jobs);
  }

  /* ======================================================================
   * 1. LANDING / WELCOME PAGE (#view-landing)
   * ====================================================================== */

  function buildEngineStatusPill() {
    const health = getServerHealth();
    const rawState = String(health.state || "idle").toLowerCase();
    const state = _warmupPending && rawState !== "ready" ? "warming" : rawState;
    const rawAvg =
      health.avg_turn_seconds !== undefined && health.avg_turn_seconds !== null
        ? health.avg_turn_seconds
        : health.avg_turn_s;
    const avgSec =
      rawAvg !== undefined && rawAvg !== null && rawAvg !== "" && Number.isFinite(Number(rawAvg))
        ? Number(rawAvg)
        : null;

    let pillCls = "landing-stat-pill";
    let dotCls = "dot dot-muted";
    let label = "Idle — Click to Warm Up";

    if (state === "ready") {
      pillCls += " is-ready";
      dotCls = "dot dot-success";
      label = "\u26A1 Fast Session Ready";
    } else if (state === "warming" || state === "starting") {
      pillCls += " is-warming";
      dotCls = "dot dot-warning dot-pulse";
      label = "Warming AI Engine\u2026";
    } else if (state === "error") {
      pillCls += " is-danger";
      dotCls = "dot dot-danger";
      label = "Engine Offline — Retry Warmup";
    }

    const children = [
      mk("span", { class: dotCls, "aria-hidden": "true" }),
      mk("span", { text: label }),
    ];

    if (avgSec !== null && Number.isFinite(avgSec) && avgSec > 0) {
      children.push(
        mk("span", {
          class: "landing-stat-meta",
          text: `avg ${avgSec.toFixed(1)}s`,
          title: "Average assistant turn latency",
        })
      );
    }

    if (state !== "ready") {
      const warmupBtn = mk(
        "button",
        {
          type: "button",
          class: "landing-warmup-btn",
          disabled: state === "warming" || _warmupPending,
          onClick: triggerWarmupEngine,
        },
        [state === "warming" || _warmupPending ? "Warming\u2026" : "Warm Up Engine"]
      );
      children.push(warmupBtn);
    }

    return mk("div", { class: pillCls, dataset: { landingPart: "engine-pill" } }, children);
  }

  async function triggerWarmupEngine() {
    if (_warmupPending) return;
    _warmupPending = true;
    patchLandingStatusStrip();
    try {
      const fn = api().warmupEngine;
      const res =
        typeof fn === "function"
          ? await fn()
          : typeof api().request === "function"
            ? await api().request("POST", "/api/engine/warmup")
            : null;
      if (res && typeof res === "object") {
        const nextHealth = res.server_health || res.serverHealth || res;
        if (nextHealth && nextHealth.state) {
          store().set({ serverHealth: nextHealth });
        }
      }
      toast("Warming up fast AI session engine\u2026", "info");
    } catch (err) {
      toast(`Warmup request failed: ${err.message || err}`, "error");
    } finally {
      _warmupPending = false;
      patchLandingStatusStrip();
    }
  }

  function buildStatusStripChildren() {
    const accounts = getAccountsList();
    const { activeCount, totalCount, weeklyPct } = computeQuotaStats(accounts);

    const accDot =
      activeCount > 0 ? "dot dot-success" : totalCount > 0 ? "dot dot-warning" : "dot dot-muted";
    const accPill = mk(
      "button",
      {
        type: "button",
        class: "landing-stat-pill",
        title: "Open accounts management",
        onClick: () => navigateTo("settings", { settingsTab: "accounts", tab: "accounts" }),
      },
      [
        mk("span", { class: accDot, "aria-hidden": "true" }),
        mk("span", { text: `${activeCount} / ${totalCount} accounts active` }),
      ]
    );

    let quotaDot = "dot dot-info";
    let quotaCls = "landing-stat-pill";
    if (weeklyPct !== null) {
      if (weeklyPct >= 60) {
        quotaDot = "dot dot-success";
      } else if (weeklyPct >= 25) {
        quotaDot = "dot dot-warning";
      } else {
        quotaDot = "dot dot-danger";
        quotaCls += " is-danger";
      }
    }
    const quotaText =
      weeklyPct !== null
        ? `Official Gemini Weekly: ${weeklyPct}%`
        : "Official Gemini Weekly: —";

    const quotaPill = mk(
      "button",
      {
        type: "button",
        class: quotaCls,
        title: "Open Models & Usage dashboard",
        onClick: () => navigateTo("models"),
      },
      [
        mk("span", { class: quotaDot, "aria-hidden": "true" }),
        mk("span", { text: quotaText }),
      ]
    );

    return [buildEngineStatusPill(), accPill, quotaPill];
  }

  function patchLandingStatusStrip() {
    if (!_landingRefs || !_landingRefs.statusStrip || !_landingRefs.statusStrip.isConnected) return;
    replaceChildrenNodes(_landingRefs.statusStrip, buildStatusStripChildren());
  }

  function buildLandingPreviewChildren() {
    const accounts = getAccountsList();
    const unlinkedCount = getUnlinkedCount();
    const activeCount = accounts.filter((a) => String(a.state || "").toLowerCase() === "active").length;

    const header = mk("div", { class: "landing-preview-header" }, [
      mk("div", { class: "landing-preview-heading" }, [
        mk("h2", { class: "landing-preview-title", text: "Connected Squad Accounts" }),
        mk("span", {
          class: activeCount > 0 ? "badge badge-success" : "badge badge-muted",
          text: `${activeCount} active`,
        }),
        unlinkedCount > 0
          ? mk("span", {
              class: "badge badge-info",
              text: `${unlinkedCount} Chrome ready`,
            })
          : null,
      ]),
      mk(
        "button",
        {
          type: "button",
          class: "btn btn-ghost btn-xs",
          onClick: () => navigateTo("settings", { settingsTab: "accounts", tab: "accounts" }),
        },
        ["Manage All"]
      ),
    ]);

    let bodyNode;
    if (accounts.length === 0) {
      bodyNode = mk("div", { class: "landing-preview-empty" }, [
        mk("span", {
          text: "No squad accounts linked yet. Sign in with a local Google Chrome profile to activate fast multi-agent chat.",
        }),
        mk(
          "button",
          {
            type: "button",
            class: "btn btn-secondary btn-sm",
            onClick: () => navigateTo("login"),
          },
          ["Connect Chrome Profile"]
        ),
      ]);
    } else {
      const grid = mk("div", { class: "landing-preview-accounts" });
      accounts.slice(0, 8).forEach((acc) => {
        const pct = parseQuotaPct(acc.gemini_weekly || (acc.usage && acc.usage.gemini_weekly));
        const st = String(acc.state || "not_checked").toLowerCase();
        const card = mk(
          "button",
          {
            type: "button",
            class: `landing-acc-card${st === "needs_verification" ? " is-warning" : ""}`,
            onClick: () => {
              if (st === "needs_verification") {
                navigateTo("login");
              } else {
                navigateTo("settings", { settingsTab: "accounts", tab: "accounts" });
              }
            },
          },
          [
            mk("div", { class: "landing-acc-top" }, [
              mk("span", { class: "landing-acc-role" }, [
                mk("span", {
                  class: "landing-acc-role-dot",
                  style: `background:${roleColor(acc.role)}`,
                }),
                mk("span", { class: "truncate", text: acc.role || "account", dir: "auto" }),
              ]),
              mk("span", {
                class: stateBadgeClass(st),
                text: STATE_LABELS[st] || st,
              }),
            ]),
            mk("div", {
              class: "landing-acc-email",
              dir: "auto",
              text: acc.email || acc.chrome_profile_dir || "No Gmail bound",
              title: acc.email || "",
            }),
            mk("div", { class: "landing-acc-quota" }, [
              mk("div", { class: "landing-acc-quota-row" }, [
                mk("span", { text: "Gemini Weekly" }),
                mk("span", {
                  class: "landing-acc-quota-val",
                  text: pct !== null ? `${pct}%` : "—",
                }),
              ]),
              mk("div", { class: "landing-mini-bar" }, [
                mk("div", {
                  class: quotaFillClass(pct),
                  style: `width:${pct !== null ? pct : 0}%`,
                }),
              ]),
            ]),
          ]
        );
        grid.appendChild(card);
      });
      bodyNode = grid;
    }

    const unlinkedMsg =
      unlinkedCount > 0
        ? [
            mk("span", {
              class: "landing-unlinked-count",
              text: `${unlinkedCount} unlinked Google Chrome profile${unlinkedCount === 1 ? "" : "s"}`,
            }),
            " discovered locally and ready to sign in.",
          ]
        : [
            "Need to add another Gmail account or switch a squad profile? Open Chrome Sign-In anytime.",
          ];

    const unlinkedBar = mk("div", { class: "landing-unlinked-bar" }, [
      mk("div", { class: "landing-unlinked-info" }, [
        googleLogoSvg(16),
        mk("span", {}, unlinkedMsg),
      ]),
      mk(
        "button",
        {
          type: "button",
          class: "landing-link-cta",
          onClick: () => navigateTo("login"),
        },
        ["Link in Chrome Sign-In \u2192"]
      ),
    ]);

    return [header, bodyNode, unlinkedBar];
  }

  function patchLandingPreview() {
    if (!_landingRefs || !_landingRefs.preview || !_landingRefs.preview.isConnected) return;
    replaceChildrenNodes(_landingRefs.preview, buildLandingPreviewChildren());
  }

  function patchLandingStartupToggle() {
    if (!_landingRefs || !_landingRefs.showLandingInput || !_landingRefs.showLandingInput.isConnected) return;
    const settings = store().get("settings") || {};
    const checked = settings.show_landing !== undefined ? Boolean(settings.show_landing) : true;
    _landingRefs.showLandingInput.checked = checked;
  }

  function renderLanding() {
    const target = _containers.landing || document.getElementById("view-landing");
    if (!target) return;
    _containers.landing = target;
    clearNode(target);

    const statusStrip = mk("div", { class: "landing-status-strip" }, buildStatusStripChildren());

    const hero = mk("section", { class: "landing-hero", "aria-label": "Welcome to NenKore" }, [
      mk("div", { class: "landing-brand-row" }, [
        mk("div", { class: "landing-brand-pedestal" }, [
          mk("img", {
            src: "/assets/icon.svg",
            alt: "NenKore logo",
            class: "landing-brand-mark",
            width: "42",
            height: "42",
          }),
        ]),
        mk("div", { class: "landing-badge" }, [
          mk("span", { class: "landing-badge-dot", "aria-hidden": "true" }),
          mk("span", { text: "NenKore \u00B7 Open-Source Multi-Agent Workspace" }),
        ]),
      ]),

      mk("div", { class: "landing-headline-block" }, [
        mk("h1", {
          class: "landing-headline",
          text: "Command Your AI Squads at Desktop Speed",
        }),
        mk("p", {
          class: "landing-subtitle",
          dir: "auto",
          text: "Run pre-warmed local AI sessions with zero cold starts, connect Google Chrome profiles with guided verification, and monitor honest multi-account Gemini & Claude quotas in one unified control center.",
        }),
      ]),

      statusStrip,

      mk("div", { class: "landing-cta-row" }, [
        mk(
          "button",
          {
            type: "button",
            class: "btn-google-chrome",
            onClick: () => navigateTo("login"),
          },
          [
            mk("span", { class: "google-icon-badge" }, [googleLogoSvg(15)]),
            mk("span", { text: "Sign In with Google Chrome" }),
          ]
        ),
        mk(
          "button",
          {
            type: "button",
            class: "landing-cta-btn landing-cta-elevated",
            onClick: () => navigateTo("chat"),
          },
          [strokeIcon("zap", 15), mk("span", { text: "Start Fast Chat" })]
        ),
        mk(
          "button",
          {
            type: "button",
            class: "landing-cta-btn landing-cta-subtle",
            onClick: () => navigateTo("settings", { settingsTab: "accounts", tab: "accounts" }),
          },
          [strokeIcon("users", 15), mk("span", { text: "Add / Manage Accounts" })]
        ),
        mk(
          "button",
          {
            type: "button",
            class: "landing-cta-btn landing-cta-subtle",
            onClick: () => navigateTo("models"),
          },
          [strokeIcon("layers", 15), mk("span", { text: "Models & Usage" })]
        ),
      ]),
    ]);

    const featureSpecs = [
      {
        title: "Fast Persistent AI Chat",
        desc: "Pre-warmed local stream-json engine eliminating cold starts",
        icon: strokeIcon("zap", 18),
        tone: "is-accent",
        onClick: () => navigateTo("chat"),
      },
      {
        title: "Google Chrome Account Sign-In",
        desc: "Auto-discovers Chrome profiles & routes OAuth + verification cleanly",
        icon: googleLogoSvg(18),
        tone: "is-chrome",
        onClick: () => navigateTo("login"),
      },
      {
        title: "Multi-Account Quota & Measured Tokens",
        desc: "Honest official % remaining across all accounts + real CLI token counts",
        icon: strokeIcon("gauge", 18),
        tone: "is-success",
        onClick: () => navigateTo("models"),
      },
      {
        title: "Add & Remove Squad Accounts Anytime",
        desc: "Manage roles, models, thinking levels & team event bus in Settings",
        icon: strokeIcon("sliders", 18),
        tone: "is-purple",
        onClick: () => navigateTo("settings", { settingsTab: "accounts", tab: "accounts" }),
      },
    ];

    const featuresGrid = mk(
      "section",
      { class: "landing-features", "aria-label": "Core capabilities" },
      featureSpecs.map((f) =>
        mk(
          "button",
          {
            type: "button",
            class: "landing-feature-card",
            onClick: f.onClick,
          },
          [
            mk("div", { class: `landing-feature-icon ${f.tone}` }, [f.icon]),
            mk("div", { class: "landing-feature-body" }, [
              mk("h3", { class: "landing-feature-title", text: f.title }),
              mk("p", { class: "landing-feature-desc", text: f.desc }),
            ]),
          ]
        )
      )
    );

    const preview = mk(
      "section",
      { class: "landing-preview", "aria-label": "Connected accounts preview" },
      buildLandingPreviewChildren()
    );

    const settings = store().get("settings") || {};
    const showLanding = settings.show_landing !== undefined ? Boolean(settings.show_landing) : true;
    const showLandingInput = mk("input", {
      id: "landing-show-on-launch",
      name: "show_landing",
      type: "checkbox",
      checked: showLanding,
      onChange: async (e) => {
        const checked = Boolean(e.target.checked);
        const cur = Object.assign({}, store().get("settings") || {}, { show_landing: checked });
        store().set({ settings: cur });
        if (typeof api().saveSettings === "function") {
          try {
            await api().saveSettings({ show_landing: checked });
            toast(
              checked
                ? "Welcome landing page will show on launch"
                : "Startup preference saved — app will open in Chat",
              "success"
            );
          } catch (err) {
            toast(`Could not save startup preference: ${err.message || err}`, "error");
          }
        }
      },
    });

    const footer = mk("footer", { class: "landing-footer" }, [
      mk("label", { class: "landing-pref-toggle", for: "landing-show-on-launch" }, [
        mk("span", { class: "toggle-switch" }, [
          showLandingInput,
          mk("span", { class: "toggle-slider", "aria-hidden": "true" }),
        ]),
        mk("span", { text: "Show this welcome landing page when launching the app" }),
      ]),
      mk(
        "button",
        {
          type: "button",
          class: "landing-skip-btn",
          onClick: () => navigateTo("chat"),
        },
        ["Skip to Chat \u2192"]
      ),
    ]);

    _landingRefs = {
      statusStrip,
      preview,
      showLandingInput,
    };

    target.appendChild(mk("div", { class: "landing-shell" }, [hero, featuresGrid, preview, footer]));
  }

  /* ======================================================================
   * 2. DEDICATED GOOGLE CHROME SIGN-IN PAGE (#view-login)
   * ====================================================================== */

  function getActiveVerificationItems() {
    const items = [];
    const banner = store().get("verificationBanner");
    if (banner && (banner.verification_url || banner.role)) {
      const key = `${banner.role || "account"}|${banner.verification_url || "verify"}`;
      if (!_dismissedVerifyKeys.has(key)) {
        items.push({
          key,
          role: banner.role || _activeLoginRole || _roleValue || "account",
          email: banner.email || "",
          url: banner.verification_url || "",
          chromeDir: banner.chrome_profile_dir || _selectedChromeDir || "Default",
          message:
            banner.message ||
            "Google requested confirmation on your browser/phone. Approve in Chrome, then retry sign-in.",
        });
      }
    }

    getAccountsList().forEach((acc) => {
      if (String(acc.state || "").toLowerCase() === "needs_verification") {
        const key = `${acc.role}|${acc.verification_url || "verify"}`;
        if (!_dismissedVerifyKeys.has(key) && !items.some((x) => x.role === acc.role)) {
          items.push({
            key,
            role: acc.role,
            email: acc.email || "",
            url: acc.verification_url || "",
            chromeDir: acc.chrome_profile_dir || "Default",
            message:
              acc.error ||
              "Google requested confirmation on your browser/phone before completing sign-in.",
          });
        }
      }
    });

    return items;
  }

  function computeStepperState() {
    const profiles = getMergedChromeProfiles();
    const selectedProfile = profiles.find((p) => p.profile_dir === _selectedChromeDir) || null;
    const accounts = getAccountsList();
    const cleanRole = _roleValue.trim().toLowerCase();
    const matchedAcc =
      accounts.find((a) => String(a.role || "").toLowerCase() === cleanRole) ||
      (selectedProfile && selectedProfile.linked_role
        ? accounts.find((a) => a.role === selectedProfile.linked_role)
        : null);

    const verifyItems = getActiveVerificationItems();
    const needsVerify =
      verifyItems.length > 0 &&
      (!cleanRole || verifyItems.some((v) => v.role.toLowerCase() === cleanRole) || _activeLoginRole);

    const step1Done = Boolean(_selectedChromeDir);
    const isVerifiedReady =
      !_loginBusy &&
      !needsVerify &&
      ((_lastVerifiedRole && _lastVerifiedRole.toLowerCase() === cleanRole) ||
        Boolean(selectedProfile && matchedAcc && String(matchedAcc.state || "").toLowerCase() === "active"));

    const step2Done = step1Done && Boolean(cleanRole) && (_loginBusy || needsVerify || isVerifiedReady);
    const step3Done = isVerifiedReady;

    return [
      {
        num: 1,
        label: "Select Chrome Profile",
        caption: selectedProfile ? selectedProfile.profile_dir : "Choose local profile",
        state: step1Done ? "done" : "active",
      },
      {
        num: 2,
        label: "Assign Role & Squad",
        caption: cleanRole ? cleanRole : "Pick role & squad",
        state: step2Done ? "done" : step1Done ? "active" : "idle",
      },
      {
        num: 3,
        label: "Sign In in Chrome",
        caption: _loginBusy
          ? "Awaiting Google OAuth\u2026"
          : needsVerify
            ? "Verification needed"
            : step3Done
              ? "Signed in"
              : "Launch Chrome flow",
        state: step3Done ? "done" : needsVerify ? "warning" : _loginBusy ? "active-busy" : step2Done ? "active" : "idle",
      },
      {
        num: 4,
        label: "Verified & Ready",
        caption: isVerifiedReady ? "Account active" : "Ready for squads",
        state: isVerifiedReady ? "done" : "idle",
      },
    ];
  }

  function buildStepperChildren() {
    const steps = computeStepperState();
    return steps.map((st) => {
      let cls = "login-step";
      if (st.state === "done") cls += " is-done";
      else if (st.state === "active") cls += " is-active";
      else if (st.state === "active-busy") cls += " is-active is-busy";
      else if (st.state === "warning") cls += " is-warning";

      const badgeNode = mk(
        "span",
        { class: "login-step-num", "aria-hidden": "true" },
        st.state === "done" ? [strokeIcon("check", 13)] : [String(st.num)]
      );

      return mk("div", { class: cls }, [
        badgeNode,
        mk("div", { class: "login-step-text" }, [
          mk("span", { class: "login-step-label", text: st.label }),
          mk("span", { class: "login-step-caption", text: st.caption, dir: "auto" }),
        ]),
      ]);
    });
  }

  function patchStepper() {
    if (!_loginRefs || !_loginRefs.stepperEl || !_loginRefs.stepperEl.isConnected) return;
    replaceChildrenNodes(_loginRefs.stepperEl, buildStepperChildren());
  }

  function buildVerifyBannerChildren() {
    const items = getActiveVerificationItems();
    return items.map((item) =>
      mk("div", { class: "login-verify-card", role: "alert" }, [
        mk("div", { class: "login-verify-main" }, [
          mk("div", { class: "login-verify-icon" }, [strokeIcon("alert", 18)]),
          mk("div", { class: "login-verify-body" }, [
            mk("div", { class: "login-verify-head" }, [
              mk("h2", { class: "login-verify-title", text: "Google Verification Required" }),
              mk("span", { class: "badge badge-warning", text: item.role }),
              item.email
                ? mk("span", { class: "badge badge-muted", dir: "ltr", text: item.email })
                : null,
            ]),
            mk("p", {
              class: "login-verify-desc",
              text: "Google requested confirmation on your browser/phone. Open verification in Chrome, approve the security prompt, then click Retry Sign-In.",
            }),
            item.url
              ? mk("span", {
                  class: "login-verify-url",
                  dir: "ltr",
                  text: item.url,
                  title: item.url,
                })
              : null,
          ]),
        ]),
        mk("div", { class: "login-verify-actions" }, [
          item.url
            ? mk(
                "button",
                {
                  type: "button",
                  class: "btn btn-warning-solid btn-sm",
                  onClick: async () => {
                    if (typeof api().verifyInChrome !== "function") {
                      toast("Verification opener API unavailable", "error");
                      return;
                    }
                    try {
                      await api().verifyInChrome(item.url, item.chromeDir);
                      pushConsoleLog(
                        `Opened Google verification URL in Chrome '${item.chromeDir}' for ${item.role}.`,
                        "info"
                      );
                      toast("Opened verification page in Chrome", "success");
                    } catch (err) {
                      pushConsoleLog(`Chrome verification open failed: ${err.message || err}`, "error");
                      toast(`Chrome open failed: ${err.message || err}`, "error");
                    }
                  },
                },
                [strokeIcon("external", 14), "Open Verification in Chrome"]
              )
            : null,
          mk(
            "button",
            {
              type: "button",
              class: "btn btn-secondary btn-sm",
              disabled: _loginBusy,
              onClick: async () => {
                if (typeof api().retryLogin !== "function") {
                  toast("Retry sign-in API unavailable", "error");
                  return;
                }
                try {
                  _loginBusy = true;
                  _activeLoginRole = item.role;
                  pushConsoleLog(`Retrying Google Chrome sign-in for '${item.role}' (${item.chromeDir})\u2026`, "info");
                  patchLoginActionStates();
                  patchStepper();
                  await api().retryLogin(item.role, item.chromeDir);
                } catch (err) {
                  _loginBusy = false;
                  pushConsoleLog(`Retry sign-in failed: ${err.message || err}`, "error");
                  toast(`Retry failed: ${err.message || err}`, "error");
                  patchLoginActionStates();
                  patchStepper();
                }
              },
            },
            [strokeIcon("refresh", 14), "I Approved \u2014 Retry Sign-In"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "btn btn-ghost btn-sm",
              onClick: () => {
                _dismissedVerifyKeys.add(item.key);
                const cur = store().get("verificationBanner");
                if (cur && (!cur.role || cur.role === item.role)) {
                  store().set({ verificationBanner: null });
                }
                patchVerifySlot();
                patchStepper();
              },
            },
            ["Dismiss"]
          ),
        ]),
      ])
    );
  }

  function patchVerifySlot() {
    if (!_loginRefs || !_loginRefs.verifySlot || !_loginRefs.verifySlot.isConnected) return;
    replaceChildrenNodes(_loginRefs.verifySlot, buildVerifyBannerChildren());
  }

  function selectChromeProfile(cp) {
    if (!cp) return;
    _selectedChromeDir = cp.profile_dir;
    _lastVerifiedRole = "";

    if (cp.linked_role) {
      _roleValue = cp.linked_role;
      _roleManuallyEdited = false;
      const inferred = cp.linked_squad || inferSquadForRole(cp.linked_role);
      if (inferred && SQUAD_OPTIONS.includes(inferred)) {
        _squadValue = inferred;
      }
    } else if (!_roleManuallyEdited || !_roleValue.trim()) {
      const suggestion = suggestNextFreeRole(getAccountsList());
      _roleValue = suggestion.role;
      if (SQUAD_OPTIONS.includes(suggestion.squad)) {
        _squadValue = suggestion.squad;
      }
    }

    syncLoginFormFields();
    patchChromeGalleryList();
    patchSelectedProfileSummary();
    patchRolePresets();
    patchStepper();
  }

  function syncLoginFormFields() {
    if (!_loginRefs) return;
    if (_loginRefs.roleInput && document.activeElement !== _loginRefs.roleInput) {
      _loginRefs.roleInput.value = _roleValue;
    }
    if (_loginRefs.squadSelect && document.activeElement !== _loginRefs.squadSelect) {
      _loginRefs.squadSelect.value = _squadValue;
    }
  }

  function buildChromeGalleryListChildren() {
    const allProfiles = getMergedChromeProfiles();
    const q = _chromeSearch.trim().toLowerCase();

    if (_loginRefs && _loginRefs.galleryCountBadge) {
      const readyCount = allProfiles.filter((p) => !p.linked_role).length;
      _loginRefs.galleryCountBadge.textContent =
        allProfiles.length > 0 ? `${allProfiles.length} found \u00B7 ${readyCount} ready` : "0 found";
    }

    if (allProfiles.length === 0) {
      return [
        mk("div", { class: "chrome-empty-box" }, [
          googleLogoSvg(32),
          mk("h3", { class: "chrome-empty-title", text: "No Local Chrome Profiles Discovered" }),
          mk("p", {
            class: "chrome-empty-desc",
            text: "Could not read profiles from Chrome Local State. Launch Google Chrome once, click Rescan, or set your Chrome config path in Settings.",
          }),
          mk("div", { class: "flex items-center gap-2" }, [
            mk(
              "button",
              {
                type: "button",
                class: "btn btn-primary btn-sm",
                onClick: handleRescanChrome,
              },
              [strokeIcon("refresh", 14), "Rescan Chrome Profiles"]
            ),
            mk(
              "button",
              {
                type: "button",
                class: "btn btn-secondary btn-sm",
                onClick: () => navigateTo("settings", { settingsTab: "permissions", tab: "permissions" }),
              },
              ["Path Settings"]
            ),
          ]),
        ]),
      ];
    }

    const filtered = q
      ? allProfiles.filter((cp) => {
          const hay = `${cp.display_name} ${cp.email} ${cp.profile_dir} ${cp.linked_role} ${cp.ai_subscription_tier}`.toLowerCase();
          return hay.includes(q);
        })
      : allProfiles;

    if (filtered.length === 0) {
      return [
        mk("div", { class: "chrome-empty-box" }, [
          mk("h3", { class: "chrome-empty-title", text: "No Matching Chrome Profiles" }),
          mk("p", {
            class: "chrome-empty-desc",
            dir: "auto",
            text: `No profiles match "${_chromeSearch.trim()}".`,
          }),
          mk(
            "button",
            {
              type: "button",
              class: "btn btn-secondary btn-sm",
              onClick: () => {
                _chromeSearch = "";
                if (_loginRefs && _loginRefs.searchInput) _loginRefs.searchInput.value = "";
                patchChromeGalleryList();
              },
            },
            ["Clear Filter"]
          ),
        ]),
      ];
    }

    return filtered.map((cp) => {
      const isSelected = _selectedChromeDir === cp.profile_dir;
      const isLinked = Boolean(cp.linked_role);
      const isNeedsVerify = String(cp.linked_state || "").toLowerCase() === "needs_verification";

      const statusPill = isLinked
        ? mk("span", {
            class: isNeedsVerify ? "badge badge-warning" : "badge badge-success",
            text: isNeedsVerify ? `Verify: ${cp.linked_role}` : `Linked to ${cp.linked_role}`,
          })
        : mk("span", {
            class: "badge badge-info",
            text: "Ready to Sign In",
          });

      return mk(
        "button",
        {
          type: "button",
          class: `chrome-card${isSelected ? " is-selected" : ""}`,
          "aria-pressed": isSelected ? "true" : "false",
          onClick: () => selectChromeProfile(cp),
        },
        [
          mk(
            "span",
            {
              class: "chrome-avatar",
              style: `background:${avatarColor(cp.email || cp.display_name || cp.profile_dir)}`,
              "aria-hidden": "true",
            },
            [avatarInitial(cp.display_name, cp.email, cp.profile_dir)]
          ),
          mk("div", { class: "chrome-card-body" }, [
            mk("div", { class: "chrome-card-top" }, [
              mk("span", {
                class: "chrome-card-name",
                dir: "auto",
                text: cp.display_name || cp.profile_dir,
                title: cp.display_name || cp.profile_dir,
              }),
              statusPill,
            ]),
            mk("span", {
              class: "chrome-card-email",
              dir: "ltr",
              text: cp.email || cp.gaia_name || "Local Chrome profile (no Gmail cached)",
              title: cp.email || "",
            }),
            mk("div", { class: "chrome-card-badges" }, [
              mk("span", { class: "chrome-dir-badge", dir: "ltr", text: cp.profile_dir }),
              cp.ai_subscription_tier
                ? mk("span", { class: "badge badge-purple", text: cp.ai_subscription_tier })
                : null,
            ]),
          ]),
          mk("span", { class: "chrome-card-check", "aria-hidden": "true" }, [strokeIcon("check", 12)]),
        ]
      );
    });
  }

  function patchChromeGalleryList() {
    if (!_loginRefs || !_loginRefs.galleryList || !_loginRefs.galleryList.isConnected) return;
    const prevScroll = _loginRefs.galleryList.scrollTop;
    replaceChildrenNodes(_loginRefs.galleryList, buildChromeGalleryListChildren());
    _loginRefs.galleryList.scrollTop = prevScroll;
  }

  function buildSelectedProfileSummaryChildren() {
    const profiles = getMergedChromeProfiles();
    const cp = profiles.find((p) => p.profile_dir === _selectedChromeDir) || null;
    if (!cp) {
      return [
        mk("span", { class: "login-title-badge", style: "width:34px;height:34px;" }, [googleLogoSvg(18)]),
        mk("div", { class: "login-selected-info" }, [
          mk("span", { class: "login-selected-name", text: "No Chrome profile selected" }),
          mk("span", {
            class: "login-selected-email",
            text: "Click any Chrome profile card on the left to bind and sign in.",
          }),
        ]),
      ];
    }

    return [
      mk(
        "span",
        {
          class: "chrome-avatar",
          style: `width:34px;height:34px;font-size:13px;background:${avatarColor(cp.email || cp.display_name || cp.profile_dir)}`,
          "aria-hidden": "true",
        },
        [avatarInitial(cp.display_name, cp.email, cp.profile_dir)]
      ),
      mk("div", { class: "login-selected-info" }, [
        mk("span", {
          class: "login-selected-name",
          dir: "auto",
          text: cp.display_name || cp.profile_dir,
        }),
        mk("span", {
          class: "login-selected-email",
          dir: "ltr",
          text: cp.email || cp.gaia_name || "Local Chrome profile",
        }),
      ]),
      mk("span", { class: "chrome-dir-badge", dir: "ltr", text: cp.profile_dir }),
    ];
  }

  function patchSelectedProfileSummary() {
    if (!_loginRefs || !_loginRefs.selectedSummary || !_loginRefs.selectedSummary.isConnected) return;
    const profiles = getMergedChromeProfiles();
    const hasProfile = profiles.some((p) => p.profile_dir === _selectedChromeDir);
    _loginRefs.selectedSummary.classList.toggle("has-profile", hasProfile);
    replaceChildrenNodes(_loginRefs.selectedSummary, buildSelectedProfileSummaryChildren());
  }

  function buildRolePresetChildren() {
    const linkedRoles = new Set(getAccountsList().map((a) => String(a.role || "").toLowerCase()));
    const current = _roleValue.trim().toLowerCase();
    return PRESET_ROLES.map((item) => {
      const isAct = current === item.role;
      const isLnk = linkedRoles.has(item.role);
      return mk(
        "button",
        {
          type: "button",
          class: `role-preset-chip${isAct ? " is-active" : ""}${isLnk ? " is-linked" : ""}`,
          title: isLnk ? `${item.role} (linked)` : `${item.role} (${item.squad})`,
          onClick: () => {
            _roleValue = item.role;
            _roleManuallyEdited = true;
            _squadValue = item.squad;
            if (_loginRefs && _loginRefs.roleInput) _loginRefs.roleInput.value = item.role;
            if (_loginRefs && _loginRefs.squadSelect) _loginRefs.squadSelect.value = item.squad;
            patchRolePresets();
            patchStepper();
          },
        },
        [item.role]
      );
    });
  }

  function patchRolePresets() {
    if (!_loginRefs || !_loginRefs.presetsWrap || !_loginRefs.presetsWrap.isConnected) return;
    replaceChildrenNodes(_loginRefs.presetsWrap, buildRolePresetChildren());
  }

  function patchLoginActionStates() {
    if (!_loginRefs) return;
    if (_loginRefs.signInBtn) {
      _loginRefs.signInBtn.disabled = _loginBusy;
      const lbl = _loginRefs.signInBtn.querySelector("[data-signin-label='1']");
      if (lbl) lbl.textContent = _loginBusy ? "Signing In via Chrome\u2026" : "Sign In with Google Chrome";
    }
    if (_loginRefs.addOnlyBtn) {
      _loginRefs.addOnlyBtn.disabled = _loginBusy;
    }
    if (_loginRefs.cancelBtn) {
      _loginRefs.cancelBtn.classList.toggle("is-hidden", !_loginBusy);
      _loginRefs.cancelBtn.disabled = !_loginBusy;
    }
    if (_loginRefs.consoleDot) {
      _loginRefs.consoleDot.className = _loginBusy ? "dot dot-info dot-pulse" : "dot dot-success";
    }
  }

  function buildQuickRemoveChildren() {
    const removable = getAccountsList().filter(
      (a) => a && a.role && String(a.role).toLowerCase() !== "altoy"
    );

    if (removable.length > 0 && !removable.some((a) => a.role === _removeRole)) {
      _removeRole = removable[0].role;
    } else if (removable.length === 0) {
      _removeRole = "";
    }

    const sel = mk("select", {
      id: "login-remove-role",
      name: "remove_role",
      class: "select",
      disabled: removable.length === 0,
      "aria-label": "Select connected account to remove",
      onChange: (e) => {
        _removeRole = e.target.value;
      },
    });

    if (removable.length === 0) {
      sel.appendChild(mk("option", { value: "", text: "No removable squad accounts linked" }));
    } else {
      removable.forEach((acc) => {
        const label = `${acc.role}${acc.email ? ` \u2014 ${acc.email}` : ""}`;
        const opt = mk("option", { value: acc.role, text: label });
        if (acc.role === _removeRole) opt.selected = true;
        sel.appendChild(opt);
      });
    }

    const removeBtn = mk(
      "button",
      {
        type: "button",
        class: "btn btn-danger btn-sm",
        disabled: removable.length === 0,
        onClick: handleQuickRemoveAccount,
      },
      [strokeIcon("trash", 14), "Remove Account"]
    );

    return [
      mk("div", { class: "login-remove-head" }, [
        mk("h3", { class: "login-remove-title", text: "Connected Accounts Quick Remove" }),
        mk("p", {
          class: "login-remove-desc",
          text: "Safely disconnect a linked squad account from Control Center. Local Chrome profiles and host account altoy are protected.",
        }),
      ]),
      mk("div", { class: "login-remove-controls" }, [sel, removeBtn]),
    ];
  }

  function patchQuickRemoveCard() {
    if (!_loginRefs || !_loginRefs.removeCard || !_loginRefs.removeCard.isConnected) return;
    replaceChildrenNodes(_loginRefs.removeCard, buildQuickRemoveChildren());
  }

  async function handleRescanChrome() {
    if (_rescanning || typeof api().getChromeProfiles !== "function") return;
    _rescanning = true;
    if (_loginRefs && _loginRefs.rescanBtn) _loginRefs.rescanBtn.disabled = true;
    try {
      const res = await api().getChromeProfiles();
      const profiles = Array.isArray(res) ? res : (res && (res.profiles || res.chrome_profiles)) || [];
      const unlinked = Array.isArray(res && res.unlinked)
        ? res.unlinked
        : profiles.filter((p) => !p.linked_role);
      store().set({ chromeProfiles: profiles, unlinkedChrome: unlinked });
      pushConsoleLog(
        `Rescanned Chrome Local State: ${profiles.length} profile(s), ${unlinked.length} ready to sign in.`,
        "success"
      );
      toast(`Found ${profiles.length} Chrome profile(s)`, "success");
      patchChromeGalleryList();
      patchSelectedProfileSummary();
      patchLandingPreview();
    } catch (err) {
      pushConsoleLog(`Chrome profile rescan failed: ${err.message || err}`, "error");
      toast(`Rescan failed: ${err.message || err}`, "error");
    } finally {
      _rescanning = false;
      if (_loginRefs && _loginRefs.rescanBtn) _loginRefs.rescanBtn.disabled = false;
    }
  }

  function validateRoleAndProfile(requireProfile) {
    const cleanRole = _roleValue.trim().toLowerCase().replace(/\s+/g, "_");
    if (!cleanRole) {
      toast("Enter or select a role name (e.g. worker_12, frontend)", "warning");
      if (_loginRefs && _loginRefs.roleInput) _loginRefs.roleInput.focus();
      return null;
    }
    if (!/^[a-z0-9][a-z0-9_-]{0,47}$/.test(cleanRole)) {
      toast("Role name must start with a letter/digit and use only a-z, 0-9, _ or -", "warning");
      if (_loginRefs && _loginRefs.roleInput) _loginRefs.roleInput.focus();
      return null;
    }
    const profiles = getMergedChromeProfiles();
    let chromeDir = _selectedChromeDir;
    if (!chromeDir && requireProfile) {
      if (profiles.length > 0) {
        toast("Select a Google Chrome profile on the left first", "warning");
        return null;
      }
      chromeDir = "Default";
    }
    _roleValue = cleanRole;
    if (_loginRefs && _loginRefs.roleInput) _loginRefs.roleInput.value = cleanRole;
    return { role: cleanRole, squad: _squadValue || "Other / System", chromeDir: chromeDir || "Default" };
  }

  async function handleStartSignIn(startLogin) {
    const validated = validateRoleAndProfile(true);
    if (!validated) return;
    const { role, squad, chromeDir } = validated;

    const payload = {
      role,
      squad,
      chrome_profile_dir: chromeDir,
      start_login: Boolean(startLogin),
    };

    if (startLogin) {
      _loginBusy = true;
      _activeLoginRole = role;
      _lastVerifiedRole = "";
      pushConsoleLog(`Starting Chrome sign-in for '${role}' (${squad}) via '${chromeDir}'\u2026`, "info");
      patchLoginActionStates();
      patchStepper();
    } else {
      pushConsoleLog(`Adding role '${role}' (${squad}) linked to '${chromeDir}' without sign-in\u2026`, "info");
    }

    try {
      let res = null;
      if (typeof api().addAccount === "function") {
        res = await api().addAccount(payload);
      } else if (!startLogin && typeof api().request === "function") {
        try {
          res = await api().request("POST", "/api/accounts/add", payload);
        } catch (_fallbackErr) {
          if (typeof api().linkAccount === "function") {
            res = await api().linkAccount(payload);
          } else {
            throw _fallbackErr;
          }
        }
      } else if (typeof api().linkAccount === "function") {
        res = await api().linkAccount(payload);
      } else {
        throw new Error("Account sign-in API is not loaded");
      }

      if (res && (res.verification_url || res.needs_verification)) {
        const key = `${role}|${res.verification_url || "verify"}`;
        _dismissedVerifyKeys.delete(key);
        store().set({
          verificationBanner: {
            role,
            email: res.email || "",
            chrome_profile_dir: chromeDir,
            verification_url: res.verification_url || "",
            message:
              res.message ||
              "Google requested confirmation on your browser/phone. Approve in Chrome, then click Retry Sign-In.",
          },
        });
        pushConsoleLog(`Google verification requested for '${role}'.`, "warn");
        patchVerifySlot();
        patchStepper();
      }

      if (startLogin) {
        if (res && res.done === true && res.ok !== false && !res.needs_verification) {
          _loginBusy = false;
          _activeLoginRole = "";
          _lastVerifiedRole = role;
          pushConsoleLog(`Signed in '${role}' cleanly.`, "success");
          toast(`Signed in ${role}`, "success");
          await reloadAccountsAndChrome();
          patchLoginActionStates();
          patchChromeGalleryList();
          patchQuickRemoveCard();
          patchRolePresets();
          patchStepper();
          patchLandingPreview();
          patchLandingStatusStrip();
        } else {
          toast(`Google Chrome sign-in started for ${role}`, "info");
        }
      } else {
        pushConsoleLog(`Added account '${role}' linked to Chrome '${chromeDir}'.`, "success");
        toast(`Added ${role} without sign-in`, "success");
        await reloadAccountsAndChrome();
        patchChromeGalleryList();
        patchQuickRemoveCard();
        patchRolePresets();
        patchLandingPreview();
        patchStepper();
      }
    } catch (err) {
      if (startLogin) _loginBusy = false;
      pushConsoleLog(`Action failed for '${role}': ${err.message || err}`, "error");
      toast(`Failed: ${err.message || err}`, "error");
      patchLoginActionStates();
      patchStepper();
    }
  }

  async function handleCancelSignIn() {
    try {
      if (typeof api().cancelLogin === "function") {
        await api().cancelLogin();
      }
    } catch (_err) {
      /* ignore cancel race */
    }
    _loginBusy = false;
    _activeLoginRole = "";
    pushConsoleLog("Google Chrome sign-in cancelled by user.", "warn");
    toast("Sign-in cancelled", "info");
    patchLoginActionStates();
    patchStepper();
  }

  async function handleQuickRemoveAccount() {
    const role = _removeRole;
    if (!role || role.toLowerCase() === "altoy") return;

    const ok = dom().confirmModal
      ? await dom().confirmModal({
          title: `Remove account "${role}"?`,
          message: `This disconnects "${role}" from Control Center and models.conf without deleting your local Google Chrome profile.`,
          confirmText: "Remove Account",
          cancelText: "Cancel",
          danger: true,
        })
      : window.confirm(`Remove connected account "${role}"?`);

    if (!ok) return;

    try {
      if (typeof api().deleteAccount === "function") {
        await api().deleteAccount(role, false);
      } else if (typeof api().unlinkAccount === "function") {
        await api().unlinkAccount(role, false);
      } else {
        throw new Error("Account removal API unavailable");
      }

      pushConsoleLog(`Removed connected account '${role}' (Chrome profile untouched).`, "warn");
      toast(`Removed ${role}`, "success");
      if (_lastVerifiedRole === role) _lastVerifiedRole = "";
      await reloadAccountsAndChrome();
      patchChromeGalleryList();
      patchQuickRemoveCard();
      patchRolePresets();
      patchSelectedProfileSummary();
      patchStepper();
      patchLandingPreview();
      patchLandingStatusStrip();
    } catch (err) {
      pushConsoleLog(`Remove failed for '${role}': ${err.message || err}`, "error");
      toast(`Remove failed: ${err.message || err}`, "error");
    }
  }

  function renderChromeLogin() {
    const target = _containers.login || document.getElementById("view-login");
    if (!target) return;
    _containers.login = target;

    // Pre-select first unlinked profile (or first profile) if nothing chosen yet
    const profiles = getMergedChromeProfiles();
    if (!_selectedChromeDir && profiles.length > 0) {
      const firstReady = profiles.find((p) => !p.linked_role) || profiles[0];
      _selectedChromeDir = firstReady.profile_dir;
      if (firstReady.linked_role) {
        _roleValue = firstReady.linked_role;
        const sq = firstReady.linked_squad || inferSquadForRole(firstReady.linked_role);
        if (sq && SQUAD_OPTIONS.includes(sq)) _squadValue = sq;
      } else if (!_roleValue) {
        const sug = suggestNextFreeRole(getAccountsList());
        _roleValue = sug.role;
        if (SQUAD_OPTIONS.includes(sug.squad)) _squadValue = sug.squad;
      }
    }

    clearNode(target);

    // 1. Header
    const header = mk("header", { class: "login-header" }, [
      mk("div", { class: "login-title-wrap" }, [
        mk("div", { class: "login-title-badge" }, [googleLogoSvg(22)]),
        mk("div", {}, [
          mk("h1", { class: "login-title", text: "Sign In with Google Chrome" }),
          mk("p", {
            class: "login-subtitle",
            text: "Pick a local Chrome profile, assign its squad role, and complete Google OAuth or phone verification cleanly.",
          }),
        ]),
      ]),
      mk("div", { class: "login-header-actions" }, [
        mk(
          "button",
          {
            type: "button",
            class: "btn btn-ghost btn-sm",
            onClick: () => navigateTo("landing"),
          },
          [strokeIcon("arrowLeft", 14), "Welcome"]
        ),
        mk(
          "button",
          {
            type: "button",
            class: "btn btn-secondary btn-sm",
            onClick: () => navigateTo("settings", { settingsTab: "accounts", tab: "accounts" }),
          },
          [strokeIcon("users", 14), "Manage Accounts"]
        ),
      ]),
    ]);

    // 2. 4-Step Visual Progress Stepper
    const stepperEl = mk(
      "div",
      { class: "login-stepper", role: "list", "aria-label": "Sign-in steps" },
      buildStepperChildren()
    );

    // 3. Verification Banner Slot
    const verifySlot = mk("div", { class: "login-verify-slot" }, buildVerifyBannerChildren());

    // 4. Left Column: Discovered Chrome Profiles Gallery
    const readyCount = profiles.filter((p) => !p.linked_role).length;
    const galleryCountBadge = mk("span", {
      class: "badge badge-info",
      text: profiles.length > 0 ? `${profiles.length} found \u00B7 ${readyCount} ready` : "0 found",
    });

    const rescanBtn = mk(
      "button",
      {
        type: "button",
        class: "btn btn-secondary btn-xs",
        disabled: _rescanning,
        onClick: handleRescanChrome,
      },
      [strokeIcon("refresh", 12), "Rescan Chrome Profiles"]
    );

    const searchInput = mk("input", {
      id: "chrome-profile-search",
      name: "chrome_search",
      type: "search",
      class: "chrome-search-input",
      placeholder: "Filter by name, Gmail, or profile dir\u2026",
      "aria-label": "Filter Chrome profiles",
      value: _chromeSearch,
      autocomplete: "off",
      spellcheck: "false",
      onInput: (e) => {
        _chromeSearch = e.target.value;
        patchChromeGalleryList();
      },
    });

    const galleryList = mk("div", { class: "chrome-cards-list" });

    const galleryCol = mk("section", { class: "chrome-gallery", "aria-label": "Local Google Chrome profiles" }, [
      mk("div", { class: "chrome-gallery-header" }, [
        mk("div", { class: "chrome-gallery-title-row" }, [
          mk("h2", { class: "chrome-gallery-title", text: "Chrome Profiles" }),
          galleryCountBadge,
        ]),
        rescanBtn,
      ]),
      mk("div", { class: "chrome-search-bar" }, [
        mk("div", { class: "chrome-search-wrap" }, [
          mk("span", { class: "chrome-search-icon", "aria-hidden": "true" }, [strokeIcon("search", 14)]),
          searchInput,
        ]),
      ]),
      galleryList,
    ]);

    // 5. Right Column: Account Assignment, Live Console & Quick Remove
    const selectedSummary = mk(
      "div",
      {
        class: `login-selected-summary${profiles.some((p) => p.profile_dir === _selectedChromeDir) ? " has-profile" : ""}`,
      },
      buildSelectedProfileSummaryChildren()
    );

    const roleInput = mk("input", {
      id: "login-role-input",
      name: "role",
      type: "text",
      class: "input mono",
      dir: "ltr",
      placeholder: "e.g. worker_12, reviewer, frontend",
      value: _roleValue,
      autocomplete: "off",
      spellcheck: "false",
      onInput: (e) => {
        _roleValue = e.target.value;
        _roleManuallyEdited = true;
        const inferred = inferSquadForRole(_roleValue);
        if (inferred && SQUAD_OPTIONS.includes(inferred)) {
          _squadValue = inferred;
          squadSelect.value = inferred;
        }
        patchRolePresets();
        patchStepper();
      },
    });

    const presetsWrap = mk("div", { class: "login-role-presets" }, buildRolePresetChildren());

    const squadSelect = mk("select", {
      id: "login-squad-select",
      name: "squad",
      class: "select",
      onChange: (e) => {
        _squadValue = e.target.value;
        patchStepper();
      },
    });
    SQUAD_OPTIONS.forEach((sq) => {
      const opt = mk("option", { value: sq, text: sq });
      if (sq === _squadValue) opt.selected = true;
      squadSelect.appendChild(opt);
    });

    const signInBtn = mk(
      "button",
      {
        type: "button",
        class: "btn-google-chrome w-full",
        disabled: _loginBusy,
        onClick: () => handleStartSignIn(true),
      },
      [
        mk("span", { class: "google-icon-badge" }, [googleLogoSvg(15)]),
        mk("span", {
          dataset: { signinLabel: "1" },
          text: _loginBusy ? "Signing In via Chrome\u2026" : "Sign In with Google Chrome",
        }),
      ]
    );

    const addOnlyBtn = mk(
      "button",
      {
        type: "button",
        class: "btn btn-secondary btn-sm",
        disabled: _loginBusy,
        onClick: () => handleStartSignIn(false),
      },
      [strokeIcon("plus", 14), "Add Without Sign-In"]
    );

    const cancelBtn = mk(
      "button",
      {
        type: "button",
        class: `btn btn-danger btn-sm${_loginBusy ? "" : " is-hidden"}`,
        disabled: !_loginBusy,
        onClick: handleCancelSignIn,
      },
      ["Cancel Sign-In"]
    );

    const setupCard = mk("section", { class: "login-panel-card", "aria-label": "Account assignment" }, [
      mk("div", { class: "login-panel-head" }, [
        mk("div", {}, [
          mk("h2", { class: "login-panel-title", text: "Account Assignment & Launch" }),
          mk("p", {
            class: "login-panel-sub",
            text: "Bind the selected Chrome profile to any preset or custom squad role.",
          }),
        ]),
      ]),
      selectedSummary,
      mk("div", { class: "login-form-stack" }, [
        mk("div", { class: "field" }, [
          mk("label", { class: "field-label", for: "login-role-input", text: "Role Name" }),
          roleInput,
          presetsWrap,
          mk("span", {
            class: "field-hint",
            text: "Pick a preset role above or type any new role name (e.g. worker_12, reviewer).",
          }),
        ]),
        mk("div", { class: "field" }, [
          mk("label", { class: "field-label", for: "login-squad-select", text: "Squad" }),
          squadSelect,
        ]),
      ]),
      mk("div", { class: "login-cta-stack" }, [
        signInBtn,
        mk("div", { class: "login-cta-secondary-row" }, [addOnlyBtn, cancelBtn]),
      ]),
    ]);

    // Live Sign-In Activity Console
    const consoleDot = mk("span", {
      class: _loginBusy ? "dot dot-info dot-pulse" : "dot dot-success",
      "aria-hidden": "true",
    });
    const consoleEl = mk("div", {
      id: "login-activity-console",
      class: "login-console",
      dir: "ltr",
      role: "log",
      "aria-live": "polite",
    });

    if (_logLines.length === 0) {
      consoleEl.appendChild(
        mk("div", { class: "login-console-line is-muted", dataset: { placeholder: "1" } }, [
          mk("span", { class: "login-console-ts", text: "[ready]" }),
          mk("span", {
            class: "login-console-msg",
            text: "Redacted Google Chrome sign-in console. OAuth tokens and secrets are stripped automatically.",
          }),
        ])
      );
    } else {
      _logLines.forEach((entry) => {
        const lvlCls =
          entry.level === "error"
            ? " is-error"
            : entry.level === "warn"
              ? " is-warn"
              : entry.level === "success"
                ? " is-success"
                : "";
        consoleEl.appendChild(
          mk("div", { class: `login-console-line${lvlCls}` }, [
            mk("span", { class: "login-console-ts", text: `[${entry.ts}]` }),
            mk("span", { class: "login-console-msg", text: entry.text }),
          ])
        );
      });
    }

    const consoleCard = mk("section", { class: "login-panel-card", "aria-label": "Live sign-in activity" }, [
      mk("div", { class: "login-panel-head" }, [
        mk("div", { class: "flex items-center gap-2" }, [
          consoleDot,
          mk("h2", { class: "login-panel-title", text: "Live Sign-In Activity" }),
        ]),
        mk(
          "button",
          {
            type: "button",
            class: "btn btn-ghost btn-xs",
            onClick: () => {
              _logLines = [];
              clearNode(consoleEl);
              consoleEl.appendChild(
                mk("div", { class: "login-console-line is-muted", dataset: { placeholder: "1" } }, [
                  mk("span", { class: "login-console-ts", text: "[cleared]" }),
                  mk("span", { class: "login-console-msg", text: "Activity console cleared." }),
                ])
              );
            },
          },
          ["Clear"]
        ),
      ]),
      consoleEl,
    ]);

    // Connected Accounts Quick Remove Card
    const removeCard = mk(
      "section",
      { class: "login-remove-card", "aria-label": "Quick remove connected account" },
      buildQuickRemoveChildren()
    );

    const panelCol = mk("div", { class: "login-panel" }, [setupCard, consoleCard, removeCard]);

    _loginRefs = {
      stepperEl,
      verifySlot,
      galleryCountBadge,
      rescanBtn,
      searchInput,
      galleryList,
      selectedSummary,
      roleInput,
      squadSelect,
      presetsWrap,
      signInBtn,
      addOnlyBtn,
      cancelBtn,
      consoleDot,
      consoleEl,
      removeCard,
    };

    target.appendChild(
      mk("div", { class: "login-shell" }, [
        header,
        stepperEl,
        verifySlot,
        mk("div", { class: "login-grid" }, [galleryCol, panelCol]),
      ])
    );

    patchChromeGalleryList();

    consoleEl.scrollTop = consoleEl.scrollHeight;
  }

  /* ======================================================================
   * 3. REAL-TIME WS & STORE HANDLERS (Focus- & Scroll-Preserving)
   * ====================================================================== */

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    const d = evt.data || {};

    switch (evt.type) {
      case "server_health": {
        if (d && typeof d === "object") {
          store().set({ serverHealth: d });
        }
        if (String(d.state || "").toLowerCase() === "ready") {
          _warmupPending = false;
        }
        patchLandingStatusStrip();
        break;
      }

      case "login_log": {
        const msg = d.line || d.message || "";
        if (msg) {
          _loginBusy = true;
          if (d.role) _activeLoginRole = d.role;
          const lvl = /error|failed|denied/i.test(msg)
            ? "error"
            : /verif|warn|confirm/i.test(msg)
              ? "warn"
              : /success|signed in|verified|complete/i.test(msg)
                ? "success"
                : "info";
          pushConsoleLog(msg, lvl);
          patchLoginActionStates();
          patchStepper();
        }
        break;
      }

      case "login_done": {
        _loginBusy = false;
        const role = d.role || _activeLoginRole || _roleValue || "account";
        const chromeDir = d.chrome_profile_dir || _selectedChromeDir || "Default";
        _activeLoginRole = "";

        if (d.needs_verification || d.verification_url) {
          const key = `${role}|${d.verification_url || "verify"}`;
          _dismissedVerifyKeys.delete(key);
          store().set({
            verificationBanner: {
              role,
              email: d.email || "",
              chrome_profile_dir: chromeDir,
              verification_url: d.verification_url || "",
              message:
                d.message ||
                "Google requested confirmation on your browser/phone. Approve in Chrome, then click Retry Sign-In.",
            },
          });
          pushConsoleLog(`Verification required in Chrome for '${role}'.`, "warn");
        } else if (d.ok === false || d.error) {
          pushConsoleLog(`Sign-in failed for '${role}': ${d.error || "Unknown error"}`, "error");
        } else {
          _lastVerifiedRole = role;
          const curBanner = store().get("verificationBanner");
          if (curBanner && curBanner.role === role) {
            store().set({ verificationBanner: null });
          }
          pushConsoleLog(`Verified & signed in '${role}' cleanly.`, "success");
        }

        patchLoginActionStates();
        patchVerifySlot();
        patchStepper();

        reloadAccountsAndChrome().then(() => {
          patchChromeGalleryList();
          patchSelectedProfileSummary();
          patchQuickRemoveCard();
          patchRolePresets();
          patchStepper();
          patchLandingStatusStrip();
          patchLandingPreview();
        });
        break;
      }

      case "refresh_done": {
        reloadAccountsAndChrome().then(() => {
          patchLandingStatusStrip();
          patchLandingPreview();
          patchChromeGalleryList();
          patchSelectedProfileSummary();
          patchQuickRemoveCard();
          patchVerifySlot();
          patchStepper();
        });
        break;
      }

      case "settings_updated": {
        if (d && typeof d === "object" && (d.settings || "show_landing" in d)) {
          const merged = Object.assign({}, store().get("settings") || {}, d.settings || d);
          store().set({ settings: merged });
        }
        patchLandingStartupToggle();
        break;
      }

      default:
        break;
    }
  }

  function bindStoreSubscription() {
    if (_subscribed || typeof store().subscribe !== "function") return;
    _subscribed = true;
    store().subscribe((_state, changedKeys) => {
      if (!Array.isArray(changedKeys) || changedKeys.length === 0) return;
      const keys = new Set(changedKeys);

      if (keys.has("serverHealth") || keys.has("accounts") || keys.has("kpis") || keys.has("tokenSummary")) {
        patchLandingStatusStrip();
      }
      if (keys.has("accounts") || keys.has("unlinkedChrome") || keys.has("chromeProfiles")) {
        if (!_selectedChromeDir) {
          const profiles = getMergedChromeProfiles();
          if (profiles.length > 0) {
            const firstReady = profiles.find((p) => !p.linked_role) || profiles[0];
            _selectedChromeDir = firstReady.profile_dir;
            if (!_roleManuallyEdited && document.activeElement !== (_loginRefs && _loginRefs.roleInput)) {
              if (firstReady.linked_role) {
                _roleValue = firstReady.linked_role;
                const sq = firstReady.linked_squad || inferSquadForRole(firstReady.linked_role);
                if (sq && SQUAD_OPTIONS.includes(sq)) _squadValue = sq;
              } else if (!_roleValue) {
                const sug = suggestNextFreeRole(getAccountsList());
                _roleValue = sug.role;
                if (SQUAD_OPTIONS.includes(sug.squad)) _squadValue = sug.squad;
              }
              syncLoginFormFields();
            }
          }
        }
        patchLandingPreview();
        patchChromeGalleryList();
        patchSelectedProfileSummary();
        patchQuickRemoveCard();
        patchRolePresets();
        patchStepper();
      }
      if (keys.has("verificationBanner") || keys.has("accounts")) {
        patchVerifySlot();
        patchStepper();
      }
      if (keys.has("settings")) {
        patchLandingStartupToggle();
      }
    });
  }

  function init(containers) {
    const c = containers || {};
    _containers = {
      landing: c.landing || document.getElementById("view-landing"),
      login: c.login || document.getElementById("view-login"),
    };
    bindStoreSubscription();
    if (_containers.landing) renderLanding();
    if (_containers.login) renderChromeLogin();
  }

  TCC.landing = {
    init,
    renderLanding,
    renderChromeLogin,
    handleWsEvent,
  };
})();
