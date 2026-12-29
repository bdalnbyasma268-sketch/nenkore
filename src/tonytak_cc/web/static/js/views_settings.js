/* tonytak Control Center — Models & Usage, Accounts & Onboarding, Settings
 * Exposed API:
 *   window.TCC.settings = { init, renderModels, renderAccounts, renderSettings, handleWsEvent }
 * Strict XSS safety: DOM APIs + textContent + createElementNS only (zero innerHTML).
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TCC = (window.TCC = window.TCC || {});

  const DEFAULT_CANONICAL_MODELS = [
    "Gemini Neon",
    "Gemini Carbon",
    "Gemini Hydrogen",
    "Gemini Helium",
    "Orchestrator (Neon)",
    "Orchestrator (Carbon)",
    "Claude Sonnet 5.5",
    "Claude Opus 5.5",
  ];
  const FREE_BASE_MODELS = new Set(["Gemini Hydrogen", "Gemini Helium"]);
  const PAID_ONLY_BASE_MODELS = new Set([
    "Gemini Neon",
    "Gemini Carbon",
    "Orchestrator (Neon)",
    "Orchestrator (Carbon)",
    "Claude Sonnet 5.5",
    "Claude Opus 5.5",
  ]);
  const DEFAULT_EFFORTS = ["Low", "Medium", "High", "XHigh"];
  const DEFAULT_EFFORT_HINTS = {
    Low: "Fastest response, minimal reasoning tokens",
    Medium: "Balanced speed and reasoning depth",
    High: "Deep reasoning for complex engineering tasks",
    XHigh: "Maximum thinking budget (slowest, highest accuracy)",
  };
  const SQUAD_ORDER = [
    "Supreme Commander",
    "Squad 1: Architecture & Docs",
    "Squad 2: Engineering & Build",
    "Squad 3: Media & QA",
    "Other / System",
  ];
  const SUGGESTED_ROLES = [
    "altoy",
    "architect",
    "docs",
    "worker_1",
    "frontend",
    "worker_2",
    "worker_3",
    "worker_7",
    "media_qa",
    "worker_9",
    "worker_10",
    "worker_4",
    "worker_5",
    "worker_6",
    "worker_8",
    "worker_11",
    "worker_12",
  ];
  const ROLE_COLORS = {
    admin: "#34d399",
    altoy: "#34d399",
    owner: "#34d399",
    user: "#34d399",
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
    server: "#f472b6",
    system: "#94a3b8",
  };
  const STATE_LABELS = {
    active: "Connected (Active)",
    needs_verification: "Needs Verification",
    not_signed_in: "Not Signed In",
    unlinked_chrome: "Unlinked Chrome Account",
    error: "Error",
    not_checked: "Not Checked",
  };

  let _containers = { models: null, accounts: null, settings: null };
  let _settingsTab = "appearance";
  let _tokenChartMode = "account"; // "account" | "model"
  let _tokenWindow = "all_time"; // "all_time" | "7d" | "24h" | "5h"
  let _analyticsDays = 14;
  let _analyticsData = null;
  let _analyticsLoading = false;
  let _automationsLoading = false;
  let _pbTopic = "";
  let _pbWorkDir = "";
  let _pbUseWorktree = true;
  let _ruleEditMode = false;
  let _ruleEditDraft = "";
  let _showAddMcpForm = false;
  let _matrixSquadFilter = "All";
  let _matrixQuery = "";
  let _highlightRole = "";
  let _dirtyModels = new Map(); // role -> { model, effort }
  let _selectedRefreshRoles = new Set();
  let _refreshBusy = false;
  let _refreshProgress = null; // { done, total, role, message }
  let _loginBusy = false;
  let _wizardSquad = "Squad 2: Engineering & Build";
  let _wizardRole = "";
  let _wizardChromeDir = "";
  let _unlinkRole = "";
  let _dismissedVerifyKeys = new Set();
  let _consoleLines = [];
  let _mcpData = null;
  let _mcpLoading = false;
  let _activeRuleIdx = 0;
  let _tooltipEl = null;
  let _countdownTimer = null;

  function store() {
    return TCC.store || { get: () => undefined, set: () => {} };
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
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === undefined || v === null || v === false) return;
        if (k === "class" || k === "className") node.className = String(v);
        else if (k === "text") node.textContent = String(v);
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
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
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

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => node.setAttribute(k, String(attrs[k])));
    }
    return node;
  }

  function icon(name, size) {
    const s = size || 14;
    const svg = svgEl("svg", {
      width: s,
      height: s,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": 1.85,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    });
    const map = {
      refresh: [
        ["path", { d: "M21 12a9 9 0 1 1-2.64-6.36" }],
        ["polyline", { points: "21 3 21 9 15 9" }],
      ],
      alert: [
        ["path", { d: "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" }],
        ["line", { x1: 12, y1: 9, x2: 12, y2: 13 }],
        ["line", { x1: 12, y1: 17, x2: 12.01, y2: 17 }],
      ],
      check: [["polyline", { points: "20 6 9 17 4 12" }]],
      save: [
        ["path", { d: "M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" }],
        ["polyline", { points: "17 21 17 13 7 13 7 21" }],
        ["polyline", { points: "7 3 7 8 15 8" }],
      ],
      sliders: [
        ["line", { x1: 4, y1: 21, x2: 4, y2: 14 }],
        ["line", { x1: 4, y1: 10, x2: 4, y2: 3 }],
        ["line", { x1: 12, y1: 21, x2: 12, y2: 12 }],
        ["line", { x1: 12, y1: 8, x2: 12, y2: 3 }],
        ["line", { x1: 20, y1: 21, x2: 20, y2: 16 }],
        ["line", { x1: 20, y1: 12, x2: 20, y2: 3 }],
        ["line", { x1: 1, y1: 14, x2: 7, y2: 14 }],
        ["line", { x1: 9, y1: 8, x2: 15, y2: 8 }],
        ["line", { x1: 17, y1: 16, x2: 23, y2: 16 }],
      ],
      users: [
        ["path", { d: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" }],
        ["circle", { cx: 9, cy: 7, r: 4 }],
        ["path", { d: "M22 21v-2a4 4 0 0 0-3-3.87" }],
        ["path", { d: "M16 3.13a4 4 0 0 1 0 7.75" }],
      ],
      folder: [["path", { d: "M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" }]],
      server: [
        ["rect", { x: 2, y: 2, width: 20, height: 8, rx: 2 }],
        ["rect", { x: 2, y: 14, width: 20, height: 8, rx: 2 }],
        ["line", { x1: 6, y1: 6, x2: 6.01, y2: 6 }],
        ["line", { x1: 6, y1: 18, x2: 6.01, y2: 18 }],
      ],
      palette: [
        ["circle", { cx: 13.5, cy: 6.5, r: 0.8 }],
        ["circle", { cx: 17.5, cy: 10.5, r: 0.8 }],
        ["circle", { cx: 8.5, cy: 7.5, r: 0.8 }],
        ["circle", { cx: 6.5, cy: 12.5, r: 0.8 }],
        ["path", { d: "M12 2a10 10 0 1 0 0 20 2 2 0 0 0 2-2v-1a2 2 0 0 1 2-2h2a4 4 0 0 0 4-4A10 10 0 0 0 12 2Z" }],
      ],
      external: [
        ["path", { d: "M15 3h6v6" }],
        ["path", { d: "M10 14 21 3" }],
        ["path", { d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" }],
      ],
      trash: [
        ["polyline", { points: "3 6 5 6 21 6" }],
        ["path", { d: "M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" }],
        ["path", { d: "M10 11v6" }],
        ["path", { d: "M14 11v6" }],
      ],
      link: [
        ["path", { d: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" }],
        ["path", { d: "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" }],
      ],
      chart: [
        ["line", { x1: 18, y1: 20, x2: 18, y2: 10 }],
        ["line", { x1: 12, y1: 20, x2: 12, y2: 4 }],
        ["line", { x1: 6, y1: 20, x2: 6, y2: 14 }],
      ],
      close: [
        ["line", { x1: 18, y1: 6, x2: 6, y2: 18 }],
        ["line", { x1: 6, y1: 6, x2: 18, y2: 18 }],
      ],
      plus: [
        ["line", { x1: 12, y1: 5, x2: 12, y2: 19 }],
        ["line", { x1: 5, y1: 12, x2: 19, y2: 12 }],
      ],
      userPlus: [
        ["path", { d: "M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" }],
        ["circle", { cx: 8.5, cy: 7, r: 4 }],
        ["line", { x1: 20, y1: 8, x2: 20, y2: 14 }],
        ["line", { x1: 17, y1: 11, x2: 23, y2: 11 }],
      ],
    };
    const spec = map[name] || map.chart;
    spec.forEach(([tag, attrs]) => svg.appendChild(svgEl(tag, attrs)));
    return svg;
  }

  function toast(msg, kind) {
    if (dom().toast) dom().toast(msg, kind || "info");
  }

  function fmtTokens(n) {
    if (dom().formatTokens) return dom().formatTokens(n);
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
    const num = Number(n);
    if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
    if (num >= 1_000) return `${(num / 1_000).toFixed(1)}k`;
    return String(Math.round(num));
  }

  function fmtCountdown(iso) {
    if (dom().formatCountdown) return dom().formatCountdown(iso);
    if (!iso) return "";
    const ms = Date.parse(iso);
    if (!ms || Number.isNaN(ms)) return String(iso);
    const diff = Math.floor((ms - Date.now()) / 1000);
    if (diff <= 0) return "Resetting";
    const d = Math.floor(diff / 86400);
    const h = Math.floor((diff % 86400) / 3600);
    const m = Math.floor((diff % 3600) / 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
  }

  function roleColor(role) {
    return ROLE_COLORS[(role || "").toLowerCase()] || "#94a3b8";
  }

  function shortSquad(squad) {
    const s = String(squad || "Other / System");
    if (s.startsWith("Supreme")) return "Supreme";
    if (s.startsWith("Squad 1")) return "Squad 1";
    if (s.startsWith("Squad 2")) return "Squad 2";
    if (s.startsWith("Squad 3")) return "Squad 3";
    return "Other";
  }

  function stripEffort(label) {
    return String(label || "")
      .replace(/\s+\((Low|Medium|High|XHigh|Max)\)\s*$/i, "")
      .trim();
  }

  function parseSlot(raw) {
    if (!raw || typeof raw !== "object") {
      return { available: false, disabled: false, pct: null, exact: null, usedPct: null, text: "—", reset: "" };
    }
    if (raw.disabled === true || String(raw.pct || raw.text || "").trim().toLowerCase() === "disabled") {
      return { available: false, disabled: true, pct: null, exact: null, usedPct: null, text: "disabled", reset: raw.reset || "" };
    }
    if (typeof raw.remaining_exact === "number" && Number.isFinite(raw.remaining_exact)) {
      const ex = Math.max(0, Math.min(100, raw.remaining_exact));
      const p = Math.round(ex);
      const u = typeof raw.used_pct === "number" ? Math.max(0, Math.min(100, raw.used_pct)) : Math.round((100 - ex) * 10) / 10;
      return { available: true, disabled: false, pct: p, exact: ex, usedPct: u, text: `${p}%`, reset: raw.reset || "" };
    }
    if (typeof raw.percent === "number" && raw.available !== false) {
      const p = Math.max(0, Math.min(100, raw.percent));
      return { available: true, disabled: false, pct: p, exact: p, usedPct: 100 - p, text: `${p}%`, reset: raw.reset || "" };
    }
    const rawPct = String(raw.pct || raw.text || "").trim();
    const match = rawPct.match(/(\d+)/);
    if (!match) {
      return { available: false, disabled: false, pct: null, exact: null, usedPct: null, text: rawPct || "—", reset: raw.reset || "" };
    }
    const p = Math.max(0, Math.min(100, Number(match[1])));
    return { available: true, disabled: false, pct: p, exact: p, usedPct: 100 - p, text: `${p}%`, reset: raw.reset || "" };
  }

  function fmtReportAge(ageSec) {
    if (ageSec === null || ageSec === undefined || !Number.isFinite(Number(ageSec))) return "never synced";
    const s = Math.max(0, Math.floor(Number(ageSec)));
    if (s < 30) return "just now";
    if (s < 60) return `${s}s ago`;
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  }

  function normalizeAccount(raw) {
    const a = raw || {};
    const u = a.usage || {};
    return {
      role: a.role || "",
      squad: a.squad || "Other / System",
      email: a.email || "",
      profile_dir: a.profile_dir || "",
      chrome_profile_dir: a.chrome_profile_dir || "",
      state: a.state || "not_checked",
      status: a.status || "",
      tier: a.tier || "Not Checked",
      tier_reason: a.tier_reason || "",
      model_families: Array.isArray(a.model_families) ? a.model_families : [],
      models: Array.isArray(a.models) ? a.models : [],
      model_count: Number(a.model_count || 0),
      gemini_weekly: parseSlot(a.gemini_weekly || u.gemini_weekly),
      gemini_5h: parseSlot(a.gemini_5h || u.gemini_5h),
      claude_weekly: parseSlot(a.claude_weekly || u.claude_weekly),
      shared_email_with: a.shared_email_with || "",
      error: a.error || a.usage_error || a.models_error || "",
      verification_url: a.verification_url || "",
      checked_at: a.checked_at || 0,
    };
  }

  function isPaidTier(tier) {
    const t = String(tier || "").toLowerCase();
    return t.includes("paid") || t.includes("pro") || t.includes("ultra");
  }

  function statePillClass(state) {
    if (state === "active") return "v-pill v-pill-success";
    if (state === "needs_verification") return "v-pill v-pill-warning";
    if (state === "error") return "v-pill v-pill-danger";
    if (state === "unlinked_chrome") return "v-pill v-pill-purple";
    return "v-pill";
  }

  function tierPillClass(tier) {
    if (isPaidTier(tier)) return "v-pill v-pill-purple";
    const t = String(tier || "").toLowerCase();
    if (t.includes("free") || t.includes("plus")) return "v-pill v-pill-accent";
    return "v-pill";
  }

  function quotaColor(pct) {
    if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "var(--text-muted)";
    if (pct >= 50) return "var(--success)";
    if (pct >= 20) return "var(--warning)";
    return "var(--danger)";
  }

  function quotaFillClass(pct) {
    if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "quota-slot-fill is-na";
    if (pct >= 50) return "quota-slot-fill is-good";
    if (pct >= 20) return "quota-slot-fill is-warn";
    return "quota-slot-fill is-low";
  }

  function getModelsConfMap() {
    const raw = store().get("modelsConf") || {};
    if (raw && raw.assignments && typeof raw.assignments === "object") return raw.assignments;
    return raw;
  }

  function getAssigned(role) {
    const conf = getModelsConfMap();
    const entry = conf[role];
    if (!entry) return { model: "Gemini Hydrogen", effort: "High" };
    if (Array.isArray(entry)) {
      return { model: stripEffort(entry[0] || "Gemini Hydrogen"), effort: entry[1] || "High" };
    }
    if (typeof entry === "string") {
      const parts = entry.split("|");
      return { model: stripEffort(parts[0] || "Gemini Hydrogen"), effort: (parts[1] || "High").trim() };
    }
    return {
      model: stripEffort(entry.model || "Gemini Hydrogen"),
      effort: entry.effort || "High",
    };
  }

  function getAccountModelOptions(acc, currentModel) {
    const canonical = store().get("canonicalModels") || DEFAULT_CANONICAL_MODELS;
    const availSet = new Set();
    acc.models.forEach((m) => {
      const label = typeof m === "string" ? m : m.label || m.name || m.id || "";
      const base = stripEffort(label);
      if (base) availSet.add(base);
    });
    const hasReport = availSet.size > 0;
    const paid = isPaidTier(acc.tier);

    const ordered = [];
    const seen = new Set();
    const push = (name) => {
      const clean = stripEffort(name);
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        ordered.push(clean);
      }
    };
    canonical.forEach(push);
    Array.from(availSet).sort().forEach(push);
    if (currentModel) push(currentModel);

    return ordered.map((name) => {
      const unlocked = hasReport
        ? availSet.has(name)
        : paid || FREE_BASE_MODELS.has(name) || !PAID_ONLY_BASE_MODELS.has(name);
      return {
        name,
        unlocked,
        locked: !unlocked,
        reason: unlocked ? "" : "Requires Pro/Ultra",
      };
    });
  }

  /* ---- Floating Chart Tooltip ---- */
  function ensureTooltip() {
    if (!_tooltipEl) {
      _tooltipEl = mk("div", { class: "chart-tooltip", role: "tooltip" });
      document.body.appendChild(_tooltipEl);
    }
    return _tooltipEl;
  }

  function showTooltip(evt, lines) {
    const tip = ensureTooltip();
    clearNode(tip);
    lines.forEach((ln, idx) => {
      tip.appendChild(
        mk("div", {
          class: idx === 0 ? "chart-tooltip-title" : ln.mono ? "chart-tooltip-mono" : "",
          text: typeof ln === "string" ? ln : ln.text,
        })
      );
    });
    const pad = 14;
    const x = Math.min(window.innerWidth - 295, Math.max(8, evt.clientX + pad));
    const y = Math.min(window.innerHeight - 130, Math.max(8, evt.clientY + pad));
    tip.style.left = `${x}px`;
    tip.style.top = `${y}px`;
    tip.classList.add("visible");
  }

  function hideTooltip() {
    if (_tooltipEl) _tooltipEl.classList.remove("visible");
  }

  /* ---- Reusable Modal Dialog ---- */
  function openConfirmModal(opts) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);

    let checkboxEl = null;
    const close = () => clearNode(root);

    const onKey = (e) => {
      if (e.key === "Escape") {
        document.removeEventListener("keydown", onKey);
        close();
      }
    };
    document.addEventListener("keydown", onKey);

    const bodyKids = [mk("div", { text: opts.message || "" })];
    if (opts.checkboxLabel) {
      const cbId = opts.checkboxId || "tcc-modal-confirm-checkbox";
      const cbName = opts.checkboxName || "delete_files";
      checkboxEl = mk("input", {
        type: "checkbox",
        id: cbId,
        name: cbName,
        checked: Boolean(opts.checkboxDefault),
      });
      bodyKids.push(mk("label", { class: "tcc-modal-check", for: cbId }, [checkboxEl, mk("span", { text: opts.checkboxLabel })]));
    }

    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop) {
            document.removeEventListener("keydown", onKey);
            close();
          }
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog", role: "dialog", "aria-modal": "true" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: opts.title || "Confirm" }),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs v-btn-ghost",
                "aria-label": "Close",
                onClick: () => {
                  document.removeEventListener("keydown", onKey);
                  close();
                },
              },
              [icon("close", 13)]
            ),
          ]),
          mk("div", { class: "tcc-modal-body" }, bodyKids),
          mk("div", { class: "tcc-modal-footer" }, [
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                onClick: () => {
                  document.removeEventListener("keydown", onKey);
                  close();
                },
              },
              ["Cancel"]
            ),
            mk(
              "button",
              {
                type: "button",
                class: `v-btn v-btn-sm ${opts.danger ? "v-btn-danger" : "v-btn-primary"}`,
                onClick: async () => {
                  document.removeEventListener("keydown", onKey);
                  const checked = checkboxEl ? checkboxEl.checked : false;
                  close();
                  if (opts.onConfirm) await opts.onConfirm(checked);
                },
              },
              [opts.confirmLabel || "Confirm"]
            ),
          ]),
        ]),
      ]
    );
    root.appendChild(backdrop);
  }

  /* ---- Reusable SVG Ring Gauge ---- */
  function buildRingGauge(label, pct, subText, size) {
    const s = size || 54;
    const stroke = 6;
    const r = (s - stroke) / 2;
    const c = 2 * Math.PI * r;
    const valid = pct !== null && pct !== undefined && !Number.isNaN(Number(pct));
    const clamped = valid ? Math.max(0, Math.min(100, Number(pct))) : 0;
    const offset = c - (clamped / 100) * c;

    const svg = svgEl("svg", {
      width: s,
      height: s,
      viewBox: `0 0 ${s} ${s}`,
      class: "quota-ring-svg",
      "aria-hidden": "true",
    });
    svg.appendChild(
      svgEl("circle", { cx: s / 2, cy: s / 2, r, fill: "none", stroke: "var(--bg-hover)", "stroke-width": stroke })
    );
    svg.appendChild(
      svgEl("circle", {
        cx: s / 2,
        cy: s / 2,
        r,
        fill: "none",
        stroke: valid ? quotaColor(clamped) : "var(--border-strong)",
        "stroke-width": stroke,
        "stroke-dasharray": `${c.toFixed(2)} ${c.toFixed(2)}`,
        "stroke-dashoffset": offset.toFixed(2),
        "stroke-linecap": "round",
        transform: `rotate(-90 ${s / 2} ${s / 2})`,
      })
    );
    const valTxt = svgEl("text", {
      x: s / 2,
      y: s / 2 + 4,
      "text-anchor": "middle",
      fill: "var(--text-primary)",
      "font-size": "11",
      "font-weight": "650",
    });
    valTxt.textContent = valid ? `${Math.round(clamped)}%` : "—";
    svg.appendChild(valTxt);

    return mk("div", { class: "quota-ring-card" }, [
      svg,
      mk("div", { class: "quota-ring-meta" }, [
        mk("span", { class: "quota-ring-label", text: label }),
        mk("span", { class: "quota-ring-value", text: valid ? `${clamped.toFixed(1)}%` : "—" }),
        mk("span", { class: "quota-ring-sub", text: subText || "" }),
      ]),
    ]);
  }

  /* ---- Live Countdown Refresh ---- */
  function ensureCountdownTimer() {
    if (_countdownTimer) return;
    _countdownTimer = window.setInterval(() => {
      document.querySelectorAll("[data-reset-iso]").forEach((el) => {
        const iso = el.getAttribute("data-reset-iso");
        if (iso) {
          const prefix = el.getAttribute("data-reset-prefix") || "";
          el.textContent = `${prefix}${fmtCountdown(iso)}`;
        }
      });
    }, 30000);
  }

  function resetSpan(iso, prefix) {
    if (!iso) return mk("span", { class: "quota-slot-reset", text: "—" });
    return mk("span", {
      class: "quota-slot-reset",
      "data-reset-iso": iso,
      "data-reset-prefix": prefix || "",
      text: `${prefix || ""}${fmtCountdown(iso)}`,
      title: iso,
    });
  }

  /* ======================================================================
   * 1. MODELS & USAGE VIEW
   * ====================================================================== */
  function buildQuotaBarChartSvg(accounts) {
    const rowH = 26;
    const padTop = 10;
    const padBottom = 22;
    const labelW = 104;
    const valW = 48;
    const chartW = 540;
    const barAreaW = chartW - labelW - valW;
    const height = Math.max(120, padTop + padBottom + accounts.length * rowH);

    const svg = svgEl("svg", {
      viewBox: `0 0 ${chartW} ${height}`,
      role: "img",
      "aria-label": "Per-account Gemini Weekly quota remaining percentage",
    });

    [0, 25, 50, 75, 100].forEach((tick) => {
      const x = labelW + (tick / 100) * barAreaW;
      svg.appendChild(
        svgEl("line", {
          x1: x,
          y1: padTop - 2,
          x2: x,
          y2: height - padBottom + 2,
          stroke: "var(--border-subtle)",
          "stroke-dasharray": tick === 0 || tick === 100 ? "none" : "2 3",
        })
      );
      const t = svgEl("text", {
        x,
        y: height - 6,
        "text-anchor": "middle",
        fill: "var(--text-muted)",
        "font-size": "10",
      });
      t.textContent = `${tick}%`;
      svg.appendChild(t);
    });

    accounts.forEach((acc, i) => {
      const y = padTop + i * rowH;
      const weekly = acc.gemini_weekly;
      const pct = weekly.available ? weekly.pct : 0;
      const g = svgEl("g", { class: "chart-bar-hit" });

      const bgHit = svgEl("rect", {
        x: 0,
        y,
        width: chartW,
        height: rowH,
        fill: "transparent",
      });
      g.appendChild(bgHit);

      const dot = svgEl("circle", {
        cx: 7,
        cy: y + rowH / 2,
        r: 3.5,
        fill: roleColor(acc.role),
      });
      g.appendChild(dot);

      const nameTxt = svgEl("text", {
        x: 16,
        y: y + rowH / 2 + 4,
        fill: "var(--text-primary)",
        "font-size": "11.5",
        "font-weight": "500",
      });
      nameTxt.textContent = acc.role.length > 12 ? `${acc.role.slice(0, 11)}…` : acc.role;
      g.appendChild(nameTxt);

      // Track
      g.appendChild(
        svgEl("rect", {
          x: labelW,
          y: y + 7,
          width: barAreaW,
          height: 12,
          rx: 6,
          fill: "var(--bg-hover)",
        })
      );

      if (weekly.available) {
        g.appendChild(
          svgEl("rect", {
            class: "chart-bar-rect",
            x: labelW,
            y: y + 7,
            width: Math.max(4, (pct / 100) * barAreaW),
            height: 12,
            rx: 6,
            fill: quotaColor(pct),
          })
        );
      } else {
        g.appendChild(
          svgEl("rect", {
            x: labelW + 1,
            y: y + 7.5,
            width: barAreaW - 2,
            height: 11,
            rx: 5.5,
            fill: "none",
            stroke: "var(--border-strong)",
            "stroke-dasharray": "4 3",
          })
        );
      }

      const vTxt = svgEl("text", {
        x: chartW - 2,
        y: y + rowH / 2 + 4,
        "text-anchor": "end",
        fill: weekly.available ? "var(--text-primary)" : "var(--text-muted)",
        "font-size": "11",
        "font-weight": "600",
      });
      vTxt.textContent = weekly.available ? `${pct}%` : "—";
      g.appendChild(vTxt);

      const lines = [
        { text: `${acc.role} (${shortSquad(acc.squad)})` },
        { text: acc.email || "No Gmail recorded", mono: true },
        { text: `Tier: ${acc.tier}` },
        { text: `Gemini Weekly: ${weekly.available ? `${pct}%` : weekly.text}${weekly.reset ? ` · resets ${fmtCountdown(weekly.reset)}` : ""}` },
        { text: `Gemini 5h: ${acc.gemini_5h.available ? `${acc.gemini_5h.pct}%` : "—"} · Claude Weekly: ${acc.claude_weekly.available ? `${acc.claude_weekly.pct}%` : "—"}` },
      ];
      g.addEventListener("mouseenter", (e) => showTooltip(e, lines));
      g.addEventListener("mousemove", (e) => showTooltip(e, lines));
      g.addEventListener("mouseleave", hideTooltip);
      svg.appendChild(g);
    });

    return svg;
  }

  function buildTokenBreakdownSvg(items) {
    const rowH = 28;
    const padTop = 8;
    const padBottom = 10;
    const labelW = 148;
    const valW = 68;
    const chartW = 420;
    const barAreaW = chartW - labelW - valW;
    const maxVal = Math.max(1, ...items.map((x) => Number(x.total_tokens || 0)));
    const height = Math.max(110, padTop + padBottom + items.length * rowH);

    const svg = svgEl("svg", {
      viewBox: `0 0 ${chartW} ${height}`,
      role: "img",
      "aria-label": "Measured CLI token counts breakdown",
    });

    items.forEach((item, i) => {
      const y = padTop + i * rowH;
      const total = Number(item.total_tokens || 0);
      const label = String(item.label || "unknown");
      const g = svgEl("g", { class: "chart-bar-hit" });

      g.appendChild(svgEl("rect", { x: 0, y, width: chartW, height: rowH, fill: "transparent" }));
      const lbl = svgEl("text", {
        x: 2,
        y: y + rowH / 2 + 4,
        fill: "var(--text-primary)",
        "font-size": "11",
        "font-weight": "500",
      });
      lbl.textContent = label.length > 20 ? `${label.slice(0, 19)}…` : label;
      g.appendChild(lbl);

      g.appendChild(
        svgEl("rect", {
          x: labelW,
          y: y + 8,
          width: barAreaW,
          height: 11,
          rx: 5.5,
          fill: "var(--bg-hover)",
        })
      );
      g.appendChild(
        svgEl("rect", {
          class: "chart-bar-rect",
          x: labelW,
          y: y + 8,
          width: Math.max(3, (total / maxVal) * barAreaW),
          height: 11,
          rx: 5.5,
          fill: "var(--accent)",
        })
      );

      const vt = svgEl("text", {
        x: chartW - 2,
        y: y + rowH / 2 + 4,
        "text-anchor": "end",
        fill: "var(--text-secondary)",
        "font-size": "11",
        "font-weight": "600",
      });
      vt.textContent = fmtTokens(total);
      g.appendChild(vt);

      const tipLines = [
        { text: label },
        { text: `Total Processed: ${fmtTokens(total)} tokens (Measured)`, mono: true },
        { text: `Uncached (In+Out): ${fmtTokens(item.non_cached_tokens ?? ((item.uncached_input_tokens || 0) + (item.output_tokens || 0)))} · Cached: ${fmtTokens(item.cached_tokens)}`, mono: true },
        { text: `Prompt: ${fmtTokens(item.input_tokens)} · Output: ${fmtTokens(item.output_tokens)}${item.conversations_count ? ` · ${item.conversations_count} convs` : ""}`, mono: true },
      ];
      g.addEventListener("mouseenter", (e) => showTooltip(e, tipLines));
      g.addEventListener("mousemove", (e) => showTooltip(e, tipLines));
      g.addEventListener("mouseleave", hideTooltip);
      svg.appendChild(g);
    });

    return svg;
  }

  function renderModelsContent(target, embedded) {
    if (!target) return;
    clearNode(target);
    ensureCountdownTimer();

    const accounts = (store().get("accounts") || []).map(normalizeAccount);
    const summary = store().get("tokenSummary") || {};
    const windows = summary.windows || {};
    const activeWin = windows[_tokenWindow] || {
      grand_total: summary.grand_total || {},
      by_account: summary.by_account || [],
      by_model: summary.by_model || [],
    };
    const gt = activeWin.grand_total || summary.grand_total || {};
    const qs = summary.quota_summary || {};
    const efforts = store().get("efforts") || DEFAULT_EFFORTS;
    const effortHints = store().get("effortHints") || DEFAULT_EFFORT_HINTS;

    const WINDOW_LABELS = {
      all_time: "All Time",
      "7d": "Last 7 Days",
      "24h": "Last 24h",
      "5h": "Last 5h",
    };
    const activeWinLabel = WINDOW_LABELS[_tokenWindow] || "All Time";

    const avgWeekly = qs.avg_gemini_weekly_pct !== undefined && qs.avg_gemini_weekly_pct !== null
      ? Number(qs.avg_gemini_weekly_pct)
      : null;
    const avgWeeklyUsed = avgWeekly !== null ? Math.round((100 - avgWeekly) * 10) / 10 : null;
    const avg5h = qs.avg_gemini_5h_pct !== undefined && qs.avg_gemini_5h_pct !== null
      ? Number(qs.avg_gemini_5h_pct)
      : null;
    const avg5hUsed = avg5h !== null ? Math.round((100 - avg5h) * 10) / 10 : null;
    const avgClaude = qs.avg_claude_weekly_pct !== undefined && qs.avg_claude_weekly_pct !== null
      ? Number(qs.avg_claude_weekly_pct)
      : null;
    const minWeekly = qs.min_gemini_weekly_pct !== undefined && qs.min_gemini_weekly_pct !== null
      ? Number(qs.min_gemini_weekly_pct)
      : null;
    const combinedPts = qs.combined_gemini_weekly_pct_points ?? 0;
    const totalPts = qs.total_gemini_weekly_capacity_points ?? 0;
    const paidCount = qs.paid_accounts ?? accounts.filter((a) => isPaidTier(a.tier)).length;
    const freeCount = qs.free_accounts ?? accounts.filter((a) => a.state === "active" && !isPaidTier(a.tier)).length;
    const connectedCount = qs.connected_accounts ?? accounts.filter((a) => a.state === "active").length;
    const totalAccCount = qs.total_accounts ?? accounts.length;

    const reportAgeSec = qs.report_age_seconds;
    const isStale = Boolean(qs.is_stale);
    const freshnessText = qs.report_updated_at
      ? `${isStale ? "Stale" : "Live"} · synced ${fmtReportAge(reportAgeSec)}`
      : "Not synced yet";

    const measuredTurns = Number(gt.measured_turns ?? 0);
    const unavailableTurns = Number(gt.unavailable_turns ?? 0);
    const convCount = Number(gt.conversations_count ?? 0);
    const hasMeasured = measuredTurns > 0 && gt.total_tokens !== null && gt.total_tokens !== undefined;
    const sourceBadge = gt.source_label || (hasMeasured ? "Measured" : "Unavailable");
    const nonCachedTotal = gt.non_cached_tokens ?? ((gt.uncached_input_tokens ?? gt.input_tokens ?? 0) + (gt.output_tokens ?? 0));

    // Per-account token map for active window
    const accTokMap = new Map();
    const winByAcc = Array.isArray(activeWin.by_account) ? activeWin.by_account : [];
    winByAcc.forEach((row) => {
      if (row && row.account_role) accTokMap.set(row.account_role, row);
    });

    const wrap = mk("div", { class: embedded ? "view-inner-embedded" : "view-inner" });

    // Header
    wrap.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title" }, [
            mk("span", { text: "Models & Usage" }),
            mk("span", {
              class: `v-pill ${qs.report_updated_at ? (isStale ? "v-pill-warning" : "v-pill-success") : ""}`,
              text: freshnessText,
              title: qs.report_updated_at_iso ? `Last quota sync: ${qs.report_updated_at_iso}` : "Click Refresh Live Quotas to fetch live provider data",
            }),
          ]),
          mk("p", {
            class: "view-subtitle",
            text: "Live provider remaining/used quotas across all accounts, real measured tokens from all Antigravity profile logs, and per-role model assignments.",
          }),
        ]),
        mk("div", { class: "view-actions" }, [
          mk("div", { class: "segmented-control", role: "group", "aria-label": "Token time window" }, [
            ...["all_time", "7d", "24h", "5h"].map((wKey) =>
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${_tokenWindow === wKey ? " active" : ""}`,
                  onClick: () => {
                    _tokenWindow = wKey;
                    renderAllActive();
                  },
                },
                [wKey === "all_time" ? "All Time" : wKey === "7d" ? "7d" : wKey === "24h" ? "24h" : "5h"]
              )
            ),
          ]),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-sm",
              onClick: async () => {
                try {
                  if (api().getTokenSummary) {
                    const ts = await api().getTokenSummary();
                    store().set({ tokenSummary: ts });
                  }
                  if (api().getModels) {
                    const md = await api().getModels();
                    store().set({ modelsConf: md.assignments || md });
                  }
                  renderAllActive();
                  toast("Usage and models reloaded", "success");
                } catch (err) {
                  toast(`Reload failed: ${err.message || err}`, "error");
                }
              },
            },
            [icon("refresh", 13), "Reload"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-primary v-btn-sm",
              disabled: _refreshBusy,
              onClick: () => triggerRefresh(),
            },
            [icon("refresh", 13), _refreshBusy ? "Syncing Live…" : "Refresh Live Quotas"]
          ),
        ]),
      ])
    );

    if (_refreshBusy && _refreshProgress) {
      const done = Number(_refreshProgress.done || 0);
      const total = Math.max(1, Number(_refreshProgress.total || accounts.length || 1));
      const pct = Math.min(100, Math.round((done / total) * 100));
      wrap.appendChild(
        mk("div", { class: "refresh-progress-bar" }, [
          mk("span", { text: _refreshProgress.message || `Syncing ${_refreshProgress.role || ""}…` }),
          mk("div", { class: "refresh-progress-track" }, [
            mk("div", { class: "refresh-progress-fill", style: `width:${pct}%` }),
          ]),
          mk("span", { class: "quota-slot-val", text: _refreshProgress.total ? `${done}/${total}` : "…" }),
        ])
      );
    }

    // Grand Total Hero Strip
    wrap.appendChild(
      mk("div", { class: "kpi-grid" }, [
        mk("div", { class: "kpi-card kpi-card-hero" }, [
          mk("div", { class: "kpi-label-row" }, [
            mk("span", { class: "kpi-label", text: "Combined Gemini Weekly" }),
            mk("span", { class: "v-pill v-pill-accent", text: "Official % Quota" }),
          ]),
          mk("div", { class: "kpi-value-row" }, [
            mk("span", { class: "kpi-value", text: avgWeekly === null ? "—" : `${avgWeekly.toFixed(1)}% left` }),
            avgWeeklyUsed !== null
              ? mk("span", { class: "kpi-meta", text: `(${avgWeeklyUsed.toFixed(1)}% used)` })
              : null,
          ]),
          mk("div", { class: "kpi-mini-bar" }, [
            mk("div", {
              class: "kpi-mini-bar-fill",
              style: `width:${avgWeekly !== null ? Math.max(0, Math.min(100, avgWeekly)) : 0}%;background:${quotaColor(avgWeekly)}`,
            }),
          ]),
          mk("div", { class: "kpi-meta" }, [
            mk("span", { text: `${combinedPts} / ${totalPts} capacity pts` }),
            mk("span", { text: "·" }),
            mk("span", { text: `${connectedCount}/${totalAccCount} active` }),
          ]),
          mk("div", { class: "kpi-split" }, [
            mk("span", { class: "v-pill v-pill-purple", text: `${paidCount} Paid Pro/Ultra` }),
            mk("span", { class: "v-pill v-pill-accent", text: `${freeCount} Free / Plus` }),
          ]),
        ]),

        mk("div", { class: "kpi-card" }, [
          mk("div", { class: "kpi-label-row" }, [
            mk("span", { class: "kpi-label", text: "5h Window & Claude Weekly" }),
            mk("span", { class: "v-pill v-pill-accent", text: "Official % Quota" }),
          ]),
          mk("div", { class: "kpi-value-row" }, [
            mk("span", { class: "kpi-value", text: avg5h === null ? "—" : `${avg5h.toFixed(1)}% left` }),
            avg5hUsed !== null
              ? mk("span", { class: "kpi-meta", text: `(${avg5hUsed.toFixed(1)}% used)` })
              : null,
          ]),
          mk("div", {
            class: "kpi-meta",
            text: `Claude Weekly: ${avgClaude === null ? "—" : `${avgClaude.toFixed(1)}% left`} · Min Gemini: ${minWeekly === null ? "—" : `${minWeekly}%`}`,
          }),
        ]),

        mk("div", { class: "kpi-card" }, [
          mk("div", { class: "kpi-label-row" }, [
            mk("span", { class: "kpi-label", text: `Real Tokens (${activeWinLabel})` }),
            mk("span", {
              class: hasMeasured ? "v-pill v-pill-success" : "v-pill v-pill-warning",
              text: sourceBadge,
            }),
          ]),
          mk("div", { class: "kpi-value-row" }, [
            mk("span", { class: "kpi-value", text: hasMeasured ? fmtTokens(gt.total_tokens) : "0" }),
            hasMeasured
              ? mk("span", { class: "kpi-meta", text: `${fmtTokens(nonCachedTotal)} uncached` })
              : null,
          ]),
          mk("div", {
            class: "kpi-meta",
            text: `${convCount} convs · ${measuredTurns.toLocaleString()} measured steps${unavailableTurns ? ` · ${unavailableTurns} n/a` : ""}`,
          }),
        ]),

        mk("div", { class: "kpi-card" }, [
          mk("div", { class: "kpi-label-row" }, [
            mk("span", { class: "kpi-label", text: `Token Breakdown (${activeWinLabel})` }),
            mk("span", {
              class: hasMeasured ? "v-pill v-pill-success" : "v-pill",
              text: hasMeasured ? "Measured" : "No activity",
            }),
          ]),
          mk("div", { class: "kpi-split" }, [
            mk("span", { class: "v-pill", text: `New In: ${hasMeasured ? fmtTokens(gt.uncached_input_tokens ?? gt.input_tokens) : "0"}` }),
            mk("span", { class: "v-pill", text: `Cached: ${hasMeasured ? fmtTokens(gt.cached_tokens) : "0"}` }),
            mk("span", { class: "v-pill", text: `Out: ${hasMeasured ? fmtTokens(gt.output_tokens) : "0"}` }),
          ]),
          mk("div", {
            class: "kpi-meta",
            text: "Summed directly from all accounts' real Antigravity transcript logs + CLI turns (deduplicated).",
          }),
        ]),
      ])
    );

    // Compact SVG Ring Row
    wrap.appendChild(
      mk("div", { class: "quota-ring-grid" }, [
        buildRingGauge("Gemini Weekly Left", avgWeekly, `${combinedPts} / ${totalPts} pts`),
        buildRingGauge("Gemini 5h Left", avg5h, avg5hUsed !== null ? `${avg5hUsed.toFixed(1)}% used` : "Rolling 5-hour cap"),
        buildRingGauge("Claude/GPT Left", avgClaude, "Cross-family weekly"),
        buildRingGauge(
          "Connected Ratio",
          totalAccCount > 0 ? (connectedCount / totalAccCount) * 100 : null,
          `${connectedCount} of ${totalAccCount} roles`
        ),
      ])
    );

    // Inline SVG Charts Grid
    const rawByModel = activeWin.by_model || summary.by_model || [];
    const rawByAccount = activeWin.by_account || summary.by_account || [];
    const normalizeTokItems = (src, keyName) => {
      if (Array.isArray(src)) {
        return src
          .filter((x) => Number(x.total_tokens || 0) > 0)
          .map((x) => ({
            label: x[keyName] || x.label || x.model || x.account_role || x.role || "unknown",
            total_tokens: Number(x.total_tokens || 0),
            input_tokens: x.input_tokens,
            uncached_input_tokens: x.uncached_input_tokens,
            non_cached_tokens: x.non_cached_tokens,
            output_tokens: x.output_tokens,
            cached_tokens: x.cached_tokens,
            conversations_count: x.conversations_count,
          }));
      }
      if (src && typeof src === "object") {
        return Object.keys(src)
          .map((k) => {
            const v = src[k] || {};
            return {
              label: k,
              total_tokens: Number(v.total_tokens || 0),
              input_tokens: v.input_tokens,
              uncached_input_tokens: v.uncached_input_tokens,
              non_cached_tokens: v.non_cached_tokens,
              output_tokens: v.output_tokens,
              cached_tokens: v.cached_tokens,
              conversations_count: v.conversations_count,
            };
          })
          .filter((x) => x.total_tokens > 0);
      }
      return [];
    };

    const tokItems = (_tokenChartMode === "model"
      ? normalizeTokItems(rawByModel, "model")
      : normalizeTokItems(rawByAccount, "account_role")
    ).sort((a, b) => b.total_tokens - a.total_tokens);

    const quotaChartCard = mk("div", { class: "chart-card" }, [
      mk("div", { class: "chart-header" }, [
        mk("div", {}, [
          mk("h2", { class: "chart-title", text: "Per-Account Gemini Weekly % Remaining" }),
          mk("p", { class: "chart-subtitle", text: "Hover any bar for email, tier, 5h/Claude quotas, and reset countdown." }),
        ]),
        mk("span", { class: "v-pill v-pill-accent", text: "Official % Quota" }),
      ]),
      accounts.length
        ? mk("div", { class: "chart-svg-wrap" }, [buildQuotaBarChartSvg(accounts)])
        : mk("div", { class: "chart-empty", text: "No accounts discovered yet. Link an account in Accounts & Onboarding." }),
    ]);

    const tokChartCard = mk("div", { class: "chart-card" }, [
      mk("div", { class: "chart-header" }, [
        mk("div", {}, [
          mk("h2", { class: "chart-title", text: `Real Token Consumption (${activeWinLabel})` }),
          mk("p", { class: "chart-subtitle", text: "Total tokens processed (new input + cache read + output) across all local accounts." }),
        ]),
        mk("div", { class: "segmented-control" }, [
          mk(
            "button",
            {
              type: "button",
              class: `seg-btn${_tokenChartMode === "account" ? " active" : ""}`,
              onClick: () => {
                _tokenChartMode = "account";
                renderAllActive();
              },
            },
            ["By Account"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: `seg-btn${_tokenChartMode === "model" ? " active" : ""}`,
              onClick: () => {
                _tokenChartMode = "model";
                renderAllActive();
              },
            },
            ["By Model"]
          ),
        ]),
      ]),
      tokItems.length
        ? mk("div", { class: "chart-svg-wrap" }, [buildTokenBreakdownSvg(tokItems)])
        : mk("div", {
            class: "chart-empty",
            text: `No measured token activity in ${activeWinLabel}. Switch to All Time or run a turn.`,
          }),
    ]);

    wrap.appendChild(mk("div", { class: "charts-grid" }, [quotaChartCard, tokChartCard]));

    // Daily Usage Analytics Trend Chart (7d / 14d / 30d)
    if (!_analyticsData && !_analyticsLoading && api().getTokenAnalytics) {
      _analyticsLoading = true;
      api()
        .getTokenAnalytics(_analyticsDays)
        .then((res) => {
          _analyticsData = res;
        })
        .catch(() => {
          _analyticsData = { days: [], total_window_tokens: 0 };
        })
        .finally(() => {
          _analyticsLoading = false;
          renderAllActive();
        });
    }
    const buildDailyAnalyticsSvg = (daysList) => {
      const w = 680;
      const h = 150;
      const padL = 16;
      const padR = 16;
      const padT = 14;
      const padB = 26;
      const plotW = w - padL - padR;
      const plotH = h - padT - padB;
      const maxTok = Math.max(1, ...daysList.map((d) => Number(d.total_tokens || 0)));
      const svg = svgEl("svg", {
        viewBox: `0 0 ${w} ${h}`,
        role: "img",
        "aria-label": "Daily measured token consumption trend",
      });
      const step = plotW / Math.max(1, daysList.length);
      const barW = Math.max(6, Math.min(28, step * 0.62));
      daysList.forEach((d, idx) => {
        const val = Number(d.total_tokens || 0);
        const bh = val > 0 ? Math.max(4, (val / maxTok) * plotH) : 2;
        const x = padL + idx * step + (step - barW) / 2;
        const y = padT + (plotH - bh);
        const g = svgEl("g", { class: "chart-bar-hit" });
        g.appendChild(
          svgEl("rect", {
            x,
            y,
            width: barW,
            height: bh,
            rx: 4,
            fill: val > 0 ? "var(--accent)" : "var(--bg-hover)",
          })
        );
        if (daysList.length <= 14 || idx % 3 === 0 || idx === daysList.length - 1) {
          const lbl = svgEl("text", {
            x: x + barW / 2,
            y: h - 7,
            "text-anchor": "middle",
            fill: "var(--text-muted)",
            "font-size": "9.5",
          });
          lbl.textContent = String(d.date || "").slice(5);
          g.appendChild(lbl);
        }
        const tipLines = [
          { text: String(d.date || "") },
          { text: `Total: ${fmtTokens(val)} tokens`, mono: true },
          { text: `Uncached: ${fmtTokens(d.non_cached_tokens)} · Cached: ${fmtTokens(d.cached_tokens)} · ${d.turns || 0} steps`, mono: true },
        ];
        g.addEventListener("mouseenter", (e) => showTooltip(e, tipLines));
        g.addEventListener("mousemove", (e) => showTooltip(e, tipLines));
        g.addEventListener("mouseleave", hideTooltip);
        svg.appendChild(g);
      });
      return svg;
    };

    const daysArr = (_analyticsData && Array.isArray(_analyticsData.days)) ? _analyticsData.days : [];
    wrap.appendChild(
      mk("div", { class: "analytics-card" }, [
        mk("div", { class: "chart-header" }, [
          mk("div", {}, [
            mk("h2", { class: "chart-title", text: `Daily Usage Analytics (${_analyticsDays}d)` }),
            mk("p", {
              class: "chart-subtitle",
              text: _analyticsData
                ? `${fmtTokens(_analyticsData.total_window_tokens || 0)} measured tokens across the last ${_analyticsDays} days`
                : "Loading daily real usage timeline…",
            }),
          ]),
          mk(
            "div",
            { class: "segmented-control" },
            [7, 14, 30].map((dVal) =>
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${_analyticsDays === dVal ? " active" : ""}`,
                  onClick: () => {
                    _analyticsDays = dVal;
                    _analyticsData = null;
                    renderAllActive();
                  },
                },
                [`${dVal}d`]
              )
            )
          ),
        ]),
        daysArr.length
          ? mk("div", { class: "chart-svg-wrap" }, [buildDailyAnalyticsSvg(daysArr)])
          : mk("div", { class: "chart-empty", text: _analyticsLoading ? "Loading analytics…" : "No daily analytics available yet." }),
      ])
    );

    // Per-Account Official Quota & Real Consumption Table
    const qTableBody = mk("tbody");
    accounts.forEach((acc) => {
      const accTok = accTokMap.get(acc.role) || null;
      const renderInlineSlot = (slot) =>
        mk("td", { class: "quota-inline-cell" }, [
          mk("div", { class: "quota-inline-top" }, [
            mk("span", {
              class: "quota-slot-val",
              text: slot.available ? `${slot.pct}% left` : slot.text,
              title: slot.available && slot.usedPct !== null ? `${slot.usedPct}% used · ${slot.exact ?? slot.pct}% remaining` : "",
            }),
            slot.available && slot.usedPct !== null
              ? mk("span", { class: "quota-slot-reset", text: `${Math.round(slot.usedPct)}% used` })
              : slot.reset
                ? resetSpan(slot.reset, "")
                : mk("span", { class: "quota-slot-reset", text: "" }),
          ]),
          mk("div", { class: "quota-slot-bar" }, [
            mk("div", {
              class: quotaFillClass(slot.pct),
              style: `width:${slot.available ? slot.pct : 0}%`,
            }),
          ]),
          slot.reset ? resetSpan(slot.reset, "resets ") : null,
        ]);

      const tokCellTitle = accTok
        ? `Total: ${fmtTokens(accTok.total_tokens)} · Uncached (In+Out): ${fmtTokens(accTok.non_cached_tokens)} · Cached: ${fmtTokens(accTok.cached_tokens)} · Output: ${fmtTokens(accTok.output_tokens)} · ${accTok.conversations_count || 0} convs / ${accTok.measured_turns || 0} steps`
        : "No recorded Antigravity transcript or CLI usage in this window";

      qTableBody.appendChild(
        mk("tr", {}, [
          mk("td", {}, [
            mk("div", { class: "matrix-role-cell" }, [
              mk("div", { class: "account-role-row" }, [
                mk("span", { class: "account-role-dot", style: `background:${roleColor(acc.role)}` }),
                mk("strong", { text: acc.role }),
                mk("span", { class: "v-pill", text: shortSquad(acc.squad) }),
              ]),
              mk("span", { class: "matrix-email", text: acc.email || "—" }),
            ]),
          ]),
          mk("td", {}, [mk("span", { class: tierPillClass(acc.tier), text: acc.tier })]),
          renderInlineSlot(acc.gemini_weekly),
          renderInlineSlot(acc.gemini_5h),
          renderInlineSlot(acc.claude_weekly),
          mk("td", { title: tokCellTitle }, [
            mk("div", { class: "matrix-role-cell" }, [
              mk("strong", { text: accTok && accTok.total_tokens > 0 ? fmtTokens(accTok.total_tokens) : "0" }),
              mk("span", {
                class: "quota-slot-reset",
                text: accTok && accTok.total_tokens > 0
                  ? `${fmtTokens(accTok.non_cached_tokens)} new · ${accTok.conversations_count || 0}c`
                  : "idle",
              }),
            ]),
          ]),
          mk("td", {}, [
            mk("div", { style: "display:flex;align-items:center;gap:6px;" }, [
              mk("span", { class: statePillClass(acc.state), text: STATE_LABELS[acc.state] || acc.state }),
              mk(
                "button",
                {
                  type: "button",
                  class: "v-btn v-btn-xs v-btn-ghost",
                  disabled: _refreshBusy,
                  title: `Refresh live quota for ${acc.role}`,
                  onClick: () => triggerRefresh(acc.role),
                },
                [icon("refresh", 11)]
              ),
            ]),
          ]),
        ])
      );
    });

    wrap.appendChild(
      mk("div", { class: "section-card" }, [
        mk("div", { class: "section-card-head" }, [
          mk("div", {}, [
            mk("h2", { class: "section-card-title", text: "Per-Account Official Quota & Real Token Usage" }),
            mk("p", {
              class: "section-card-sub",
              text: `Live provider remaining/used percentages paired with measured ${activeWinLabel} tokens from each account's local Antigravity logs.`,
            }),
          ]),
          mk("span", { class: "v-pill", text: `${accounts.length} accounts` }),
        ]),
        mk("div", { class: "matrix-table-wrap" }, [
          mk("table", { class: "quota-table" }, [
            mk("thead", {}, [
              mk("tr", {}, [
                mk("th", { text: "Role / Gmail" }),
                mk("th", { text: "Tier" }),
                mk("th", { text: "Gemini Weekly" }),
                mk("th", { text: "Gemini 5h" }),
                mk("th", { text: "Claude / GPT Weekly" }),
                mk("th", { text: `Tokens (${activeWinLabel})` }),
                mk("th", { text: "State" }),
              ]),
            ]),
            qTableBody,
          ]),
        ]),
      ])
    );

    // Per-Account Model & Thinking Level Matrix
    const dirtyCount = _dirtyModels.size;
    const squads = ["All", "Supreme", "Squad 1", "Squad 2", "Squad 3", "Other"];
    const filteredAccounts = accounts.filter((acc) => {
      if (_matrixSquadFilter !== "All" && shortSquad(acc.squad) !== _matrixSquadFilter) return false;
      if (_matrixQuery) {
        const q = _matrixQuery.toLowerCase();
        if (!acc.role.toLowerCase().includes(q) && !acc.email.toLowerCase().includes(q)) return false;
      }
      return true;
    });

    const mBody = mk("tbody");
    filteredAccounts.forEach((acc) => {
      const saved = getAssigned(acc.role);
      const draft = _dirtyModels.get(acc.role) || saved;
      const isDirty = draft.model !== saved.model || draft.effort !== saved.effort;
      const options = getAccountModelOptions(acc, draft.model);
      const unlockedOpts = options.filter((o) => o.unlocked);
      const lockedOpts = options.filter((o) => o.locked);
      const selectedOpt = options.find((o) => o.name === draft.model);

      const modelSel = mk("select", { class: "v-select model-select", "aria-label": `Model for ${acc.role}` });
      if (unlockedOpts.length) {
        const og = mk("optgroup", { label: "Unlocked on this account" });
        unlockedOpts.forEach((o) => {
          const opt = mk("option", { value: o.name, text: `● ${o.name}` });
          if (o.name === draft.model) opt.selected = true;
          og.appendChild(opt);
        });
        modelSel.appendChild(og);
      }
      if (lockedOpts.length) {
        const og = mk("optgroup", { label: "Locked — Requires Pro/Ultra" });
        lockedOpts.forEach((o) => {
          const opt = mk("option", {
            class: "locked-option",
            value: o.name,
            text: `🔒 ${o.name} — Requires Pro/Ultra`,
          });
          if (o.name === draft.model) opt.selected = true;
          og.appendChild(opt);
        });
        modelSel.appendChild(og);
      }

      const effortSel = mk("select", { class: "v-select effort-select", "aria-label": `Thinking level for ${acc.role}` });
      efforts.forEach((ef) => {
        const opt = mk("option", { value: ef, text: ef });
        if (ef === draft.effort) opt.selected = true;
        effortSel.appendChild(opt);
      });

      const hintEl = mk("span", { class: "effort-hint", text: effortHints[draft.effort] || "" });
      const lockNotice = selectedOpt && selectedOpt.locked
        ? mk("span", { class: "locked-warning-hint", text: "⚠ Locked on this tier — Requires Pro/Ultra" })
        : null;

      const saveBtn = mk(
        "button",
        {
          type: "button",
          class: `v-btn v-btn-sm${isDirty ? " v-btn-primary" : ""}`,
          disabled: !isDirty,
          onClick: async () => {
            await saveModelUpdates([{ role: acc.role, model: modelSel.value, effort: effortSel.value }], [acc.role]);
          },
        },
        [icon("save", 12), "Save"]
      );

      const onRowChange = () => {
        const nextModel = modelSel.value;
        const nextEffort = effortSel.value;
        if (nextModel === saved.model && nextEffort === saved.effort) {
          _dirtyModels.delete(acc.role);
        } else {
          _dirtyModels.set(acc.role, { model: nextModel, effort: nextEffort });
        }
        hintEl.textContent = effortHints[nextEffort] || "";
        renderAllActive();
      };
      modelSel.addEventListener("change", onRowChange);
      effortSel.addEventListener("change", onRowChange);

      const tr = mk(
        "tr",
        {
          class: `model-matrix-row${isDirty ? " is-dirty" : ""}${_highlightRole === acc.role ? " is-highlight" : ""}`,
          "data-role-row": acc.role,
        },
        [
          mk("td", {}, [
            mk("div", { class: "matrix-role-cell" }, [
              mk("div", { class: "account-role-row" }, [
                mk("span", { class: "account-role-dot", style: `background:${roleColor(acc.role)}` }),
                mk("strong", { text: acc.role }),
                mk("span", { class: "v-pill", text: shortSquad(acc.squad) }),
              ]),
              mk("span", { class: "matrix-email", text: acc.email || "—" }),
            ]),
          ]),
          mk("td", {}, [mk("span", { class: tierPillClass(acc.tier), text: acc.tier })]),
          mk("td", {}, [
            mk("div", { class: "matrix-select-cell" }, [modelSel, lockNotice]),
          ]),
          mk("td", {}, [
            mk("div", { class: "effort-cell" }, [effortSel, hintEl]),
          ]),
          mk("td", {}, [saveBtn]),
        ]
      );
      mBody.appendChild(tr);
    });

    wrap.appendChild(
      mk("div", { class: "section-card" }, [
        mk("div", { class: "section-card-head" }, [
          mk("div", {}, [
            mk("h2", { class: "section-card-title", text: "Per-Account Model & Thinking Level Matrix" }),
            mk("p", {
              class: "section-card-sub",
              text: "Writes atomically to models.conf with flock protection. Unlocked models match each account's live tier.",
            }),
          ]),
          mk("div", { class: "view-actions" }, [
            dirtyCount > 0
              ? mk("span", { class: "v-pill v-pill-warning", text: `${dirtyCount} unsaved` })
              : mk("span", { class: "v-pill v-pill-success", text: "All saved" }),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                disabled: dirtyCount === 0,
                onClick: () => {
                  _dirtyModels.clear();
                  renderAllActive();
                },
              },
              ["Revert"]
            ),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-primary v-btn-sm",
                disabled: dirtyCount === 0,
                onClick: async () => {
                  const updates = [];
                  const roles = [];
                  _dirtyModels.forEach((v, role) => {
                    updates.push({ role, model: v.model, effort: v.effort });
                    roles.push(role);
                  });
                  await saveModelUpdates(updates, roles);
                },
              },
              [icon("save", 12), "Save All"]
            ),
          ]),
        ]),
        mk("div", { class: "matrix-toolbar" }, [
          mk(
            "div",
            { class: "matrix-filters" },
            squads.map((sq) =>
              mk(
                "button",
                {
                  type: "button",
                  class: `v-btn v-btn-xs${_matrixSquadFilter === sq ? " v-btn-primary" : " v-btn-ghost"}`,
                  onClick: () => {
                    _matrixSquadFilter = sq;
                    renderAllActive();
                  },
                },
                [sq]
              )
            )
          ),
          mk("input", {
            type: "search",
            class: "v-input",
            style: "height:28px;width:210px;",
            placeholder: "Filter role or email…",
            value: _matrixQuery,
            onInput: (e) => {
              _matrixQuery = e.target.value;
              renderAllActive();
            },
          }),
        ]),
        mk("div", { class: "matrix-table-wrap" }, [
          mk("table", { class: "matrix-table" }, [
            mk("thead", {}, [
              mk("tr", {}, [
                mk("th", { text: "Role / Squad" }),
                mk("th", { text: "Tier" }),
                mk("th", { text: "Model (Unlocked vs Locked)" }),
                mk("th", { text: "Thinking Level" }),
                mk("th", { text: "Action" }),
              ]),
            ]),
            mBody,
          ]),
        ]),
      ])
    );

    target.appendChild(wrap);

    if (_highlightRole) {
      const targetRow = target.querySelector(`[data-role-row="${_highlightRole}"]`);
      if (targetRow && typeof targetRow.scrollIntoView === "function") {
        window.setTimeout(() => targetRow.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
      }
    }
  }

  async function saveModelUpdates(updates, roles) {
    if (!api().saveModels) return;
    try {
      const res = await api().saveModels(updates);
      const nextConf = Object.assign({}, getModelsConfMap());
      updates.forEach((u) => {
        nextConf[u.role] = { model: u.model, effort: u.effort, raw: `${u.model}|${u.effort}` };
      });
      store().set({ modelsConf: nextConf });
      roles.forEach((r) => _dirtyModels.delete(r));
      renderAllActive();
      const count = res && res.count ? res.count : updates.length;
      toast(`Saved ${count} model assignment${count === 1 ? "" : "s"}`, "success");
    } catch (err) {
      toast(`Failed to save models: ${err.message || err}`, "error");
    }
  }

  /* ======================================================================
   * 2. ACCOUNTS & ONBOARDING VIEW
   * ====================================================================== */
  function appendConsoleLine(text, level) {
    const now = new Date();
    const ts = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}:${String(now.getSeconds()).padStart(2, "0")}`;
    _consoleLines.push({ ts, text: String(text || ""), level: level || "info" });
    if (_consoleLines.length > 260) _consoleLines = _consoleLines.slice(-260);
  }

  async function triggerRefresh(role) {
    if (!api().refreshAccounts) return;
    _refreshBusy = true;
    _refreshProgress = { done: 0, total: role ? 1 : 0, role: role || "all", message: "Starting live account refresh…" };
    appendConsoleLine(`Starting refresh for ${role || "all accounts"}…`, "info");
    renderAllActive();
    try {
      await api().refreshAccounts(role || undefined);
    } catch (err) {
      _refreshBusy = false;
      _refreshProgress = null;
      appendConsoleLine(`Refresh failed: ${err.message || err}`, "error");
      toast(`Refresh failed: ${err.message || err}`, "error");
      renderAllActive();
    }
  }

  async function reloadAccountsData() {
    if (!api().getAccounts) return;
    try {
      const res = await api().getAccounts();
      store().set({
        accounts: res.accounts || [],
        kpis: res.kpis || {},
        unlinkedChrome: res.unlinked_chrome || [],
        chromeProfiles: res.chrome_profiles || store().get("chromeProfiles") || [],
      });
      if (api().getTokenSummary) {
        const ts = await api().getTokenSummary();
        store().set({ tokenSummary: ts });
      }
      renderAllActive();
    } catch (err) {
      toast(`Failed to reload accounts: ${err.message || err}`, "error");
    }
  }

  function applyAccountMutationResponse(res) {
    if (!res || typeof res !== "object") return;
    const patch = {};
    if (Array.isArray(res.accounts)) patch.accounts = res.accounts;
    if (res.kpis && typeof res.kpis === "object") patch.kpis = res.kpis;
    if (Array.isArray(res.chrome_profiles)) patch.chromeProfiles = res.chrome_profiles;
    if (Array.isArray(res.unlinked_chrome)) patch.unlinkedChrome = res.unlinked_chrome;
    if (Object.keys(patch).length) store().set(patch);
  }

  async function syncSecondaryAccountState(hasAccountsInRes) {
    const jobs = [];
    if (!hasAccountsInRes && api().getAccounts) {
      jobs.push(reloadAccountsData());
    } else if (api().getTokenSummary) {
      jobs.push(
        api()
          .getTokenSummary()
          .then((ts) => store().set({ tokenSummary: ts }))
          .catch(() => {})
      );
    }
    if (api().getModels) {
      jobs.push(
        api()
          .getModels()
          .then((md) => store().set({ modelsConf: (md && md.assignments) || md || {} }))
          .catch(() => {})
      );
    }
    if (jobs.length) await Promise.all(jobs);
    renderAllActive();
  }

  async function performDeleteAccount(role, deleteFiles) {
    if (!role) return;
    if (role === "altoy") {
      toast('Host account "altoy" is protected and cannot be deleted.', "warning");
      return;
    }
    let res = null;
    if (typeof api().deleteAccount === "function") {
      try {
        res = await api().deleteAccount(role, Boolean(deleteFiles));
      } catch (err) {
        if (err && (err.status === 404 || err.status === 405) && typeof api().unlinkAccount === "function") {
          res = await api().unlinkAccount(role, Boolean(deleteFiles));
        } else {
          throw err;
        }
      }
    } else if (typeof api().unlinkAccount === "function") {
      res = await api().unlinkAccount(role, Boolean(deleteFiles));
    } else {
      throw new Error("Delete account API is unavailable");
    }

    _selectedRefreshRoles.delete(role);
    _dirtyModels.delete(role);
    if (_unlinkRole === role) _unlinkRole = "";

    applyAccountMutationResponse(res);
    appendConsoleLine(`Deleted account '${role}' (delete_files=${Boolean(deleteFiles)}).`, "warn");
    toast(`Deleted account "${role}"`, "success");
    await syncSecondaryAccountState(Boolean(res && Array.isArray(res.accounts)));
  }

  function openDeleteAccountModal(accOrRole) {
    const role = typeof accOrRole === "string" ? accOrRole : accOrRole && accOrRole.role;
    const email = typeof accOrRole === "object" && accOrRole ? accOrRole.email : "";
    if (!role || role === "altoy") {
      toast('Host account "altoy" cannot be deleted.', "warning");
      return;
    }
    openConfirmModal({
      title: `Delete account "${role}"?`,
      message: `Removes "${role}"${email ? ` (${email})` : ""} from models.conf, Chrome role links, and Control Center. Host Chrome profiles and host home are never touched.`,
      checkboxLabel: "Also archive/delete profile files inside profiles_dir (never touches host home)",
      checkboxId: "tcc-delete-account-files",
      checkboxName: "delete_files",
      checkboxDefault: false,
      danger: true,
      confirmLabel: "Delete Account",
      onConfirm: async (deleteFiles) => {
        try {
          await performDeleteAccount(role, deleteFiles);
        } catch (err) {
          toast(`Delete failed: ${err.message || err}`, "error");
        }
      },
    });
  }

  function openAddAccountModal() {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);

    let submitting = false;
    const close = () => {
      document.removeEventListener("keydown", onKey);
      clearNode(root);
    };
    const onKey = (e) => {
      if (e.key === "Escape" && !submitting) {
        close();
      }
    };
    document.addEventListener("keydown", onKey);

    const existingRoles = new Set((store().get("accounts") || []).map((a) => String(a.role || "").toLowerCase()));
    const roleDatalist = mk("datalist", { id: "tcc-add-account-role-list" });
    SUGGESTED_ROLES.forEach((r) => {
      if (r !== "altoy" && !existingRoles.has(r.toLowerCase())) {
        roleDatalist.appendChild(mk("option", { value: r }));
      }
    });

    const roleInput = mk("input", {
      type: "text",
      id: "tcc-add-account-role",
      name: "role",
      class: "v-input v-input-mono",
      list: "tcc-add-account-role-list",
      placeholder: "e.g. worker_4",
      autocomplete: "off",
      spellcheck: "false",
    });

    const squadSel = mk("select", {
      id: "tcc-add-account-squad",
      name: "squad",
      class: "v-select",
    });
    SQUAD_ORDER.slice(0, 4).forEach((sq) => {
      const opt = mk("option", { value: sq, text: sq });
      if (sq === _wizardSquad) opt.selected = true;
      squadSel.appendChild(opt);
    });

    const chromeSel = mk("select", {
      id: "tcc-add-account-chrome",
      name: "chrome_profile_dir",
      class: "v-select",
    });

    const populateChromeSelect = (selectedDir) => {
      clearNode(chromeSel);
      const profiles = store().get("chromeProfiles") || [];
      const unlinked = store().get("unlinkedChrome") || [];
      const list = profiles.length ? profiles : unlinked;
      chromeSel.appendChild(mk("option", { value: "", text: "(None — create profile without Chrome link)" }));
      let picked = selectedDir !== undefined ? selectedDir : "";
      if (!picked && unlinked.length && unlinked[0].profile_dir) {
        picked = unlinked[0].profile_dir;
      }
      list.forEach((cp) => {
        const dir = cp.profile_dir || "";
        if (!dir) return;
        const namePart = cp.display_name && cp.display_name !== dir ? `${cp.display_name} (${dir})` : dir;
        const emailPart = cp.email ? ` · ${cp.email}` : "";
        const linkPart = cp.linked_role ? ` [Linked: ${cp.linked_role}]` : " [Unlinked]";
        const opt = mk("option", { value: dir, text: `${namePart}${emailPart}${linkPart}` });
        if (dir === picked) opt.selected = true;
        chromeSel.appendChild(opt);
      });
    };
    populateChromeSelect();

    const errorEl = mk("div", {
      class: "account-alert-note is-error",
      style: "display:none;",
      role: "alert",
    });
    const setError = (msg) => {
      if (msg) {
        errorEl.textContent = msg;
        errorEl.style.display = "";
      } else {
        errorEl.textContent = "";
        errorEl.style.display = "none";
      }
    };

    const rescanBtn = mk(
      "button",
      {
        type: "button",
        class: "v-btn v-btn-xs v-btn-ghost",
        onClick: async () => {
          if (!api().getChromeProfiles) return;
          rescanBtn.disabled = true;
          try {
            const res = await api().getChromeProfiles();
            const profiles = Array.isArray(res) ? res : res.profiles || res.chrome_profiles || [];
            const unlinked = Array.isArray(res && res.unlinked)
              ? res.unlinked
              : profiles.filter((p) => !p.linked_role);
            store().set({ chromeProfiles: profiles, unlinkedChrome: unlinked });
            populateChromeSelect(chromeSel.value);
            toast(`Found ${profiles.length} Chrome profile(s)`, "success");
          } catch (err) {
            toast(`Chrome rescan failed: ${err.message || err}`, "error");
          } finally {
            rescanBtn.disabled = false;
          }
        },
      },
      [icon("refresh", 11), "Rescan"]
    );

    const cancelBtn = mk(
      "button",
      {
        type: "button",
        class: "v-btn v-btn-sm v-btn-ghost",
        onClick: () => {
          if (!submitting) close();
        },
      },
      ["Cancel"]
    );
    const addOnlyBtn = mk("button", { type: "button", class: "v-btn v-btn-sm" }, ["Add Profile Only"]);
    const addLoginBtn = mk(
      "button",
      { type: "button", class: "v-btn v-btn-primary v-btn-sm" },
      [icon("userPlus", 12), "Add & Sign In with Chrome"]
    );

    const submitAdd = async (startLogin) => {
      if (submitting) return;
      setError("");
      const role = roleInput.value.trim();
      const squad = squadSel.value;
      const chromeDir = chromeSel.value;
      if (!role) {
        setError("Enter a role name (e.g. worker_4, designer, analyst).");
        roleInput.focus();
        return;
      }
      if (!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$/.test(role)) {
        setError("Role name must start with a letter or digit and use only letters, digits, '_' or '-'.");
        roleInput.focus();
        return;
      }
      if (role.toLowerCase() === "altoy") {
        setError('Role "altoy" is reserved for the host account.');
        roleInput.focus();
        return;
      }
      if (typeof api().addAccount !== "function") {
        setError("Add account API is unavailable.");
        return;
      }

      submitting = true;
      cancelBtn.disabled = true;
      addOnlyBtn.disabled = true;
      addLoginBtn.disabled = true;
      rescanBtn.disabled = true;

      try {
        const payload = {
          role,
          squad,
          chrome_profile_dir: chromeDir || "",
          start_login: Boolean(startLogin),
        };
        const res = await api().addAccount(payload);
        applyAccountMutationResponse(res);
        _wizardSquad = squad;
        _wizardRole = role;
        if (chromeDir) _wizardChromeDir = chromeDir;

        if (res && res.verification_url) {
          store().set({
            verificationBanner: {
              role,
              chrome_profile_dir: chromeDir || "",
              verification_url: res.verification_url,
              message: "Complete Google verification in Chrome, then click Retry Sign-In.",
            },
          });
        }
        if (res && res.login_started) {
          _loginBusy = true;
          appendConsoleLine(`Added '${role}' (${squad}) and started Chrome sign-in.`, "info");
          toast(`Added "${role}" — Chrome sign-in started`, "success");
        } else {
          appendConsoleLine(`Added account profile '${role}' (${squad}).`, "success");
          toast(`Added account "${role}"`, "success");
        }
        close();
        await syncSecondaryAccountState(Boolean(res && Array.isArray(res.accounts)));
      } catch (err) {
        submitting = false;
        cancelBtn.disabled = false;
        addOnlyBtn.disabled = false;
        addLoginBtn.disabled = false;
        rescanBtn.disabled = false;
        setError(err && err.message ? err.message : String(err));
      }
    };

    addOnlyBtn.addEventListener("click", () => submitAdd(false));
    addLoginBtn.addEventListener("click", () => submitAdd(true));
    roleInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitAdd(true);
      }
    });

    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop && !submitting) close();
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog", style: "max-width:500px;", role: "dialog", "aria-modal": "true", "aria-label": "Add Account" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: "Add Account" }),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs v-btn-ghost",
                "aria-label": "Close",
                onClick: () => {
                  if (!submitting) close();
                },
              },
              [icon("close", 13)]
            ),
          ]),
          mk("div", { class: "tcc-modal-body" }, [
            mk("div", {
              text: "Create a new role profile in your isolated profiles directory, assign a squad, and optionally connect a local Google Chrome profile.",
            }),
            errorEl,
            mk("div", { class: "form-grid" }, [
              mk("div", { class: "form-field" }, [
                mk("label", { class: "form-label", for: "tcc-add-account-role", text: "Role Name" }),
                roleInput,
                roleDatalist,
              ]),
              mk("div", { class: "form-field" }, [
                mk("label", { class: "form-label", for: "tcc-add-account-squad", text: "Squad" }),
                squadSel,
              ]),
            ]),
            mk("div", { class: "form-field" }, [
              mk("div", { style: "display:flex;align-items:center;justify-content:space-between;gap:8px;" }, [
                mk("label", { class: "form-label", for: "tcc-add-account-chrome", text: "Local Chrome Profile" }),
                rescanBtn,
              ]),
              chromeSel,
            ]),
          ]),
          mk("div", { class: "tcc-modal-footer", style: "flex-wrap:wrap;" }, [
            cancelBtn,
            addOnlyBtn,
            addLoginBtn,
          ]),
        ]),
      ]
    );
    root.appendChild(backdrop);
    window.setTimeout(() => roleInput.focus(), 20);
  }

  function renderAccountsContent(target, embedded) {
    if (!target) return;
    clearNode(target);
    ensureCountdownTimer();

    const accounts = (store().get("accounts") || []).map(normalizeAccount);
    const kpis = store().get("kpis") || {};
    const unlinkedChrome = store().get("unlinkedChrome") || [];
    const chromeProfiles = store().get("chromeProfiles") || [];
    const verifyBanner = store().get("verificationBanner") || null;

    const removableAccounts = accounts.filter((a) => a.role !== "altoy");
    if (!_unlinkRole || !removableAccounts.some((a) => a.role === _unlinkRole)) {
      _unlinkRole = removableAccounts.length ? removableAccounts[0].role : "";
    }
    if (!_wizardChromeDir && unlinkedChrome.length) _wizardChromeDir = unlinkedChrome[0].profile_dir || "";

    const idPrefix = embedded ? "settings-acct-" : "view-acct-";
    const wrap = mk("div", { class: embedded ? "view-inner-embedded" : "view-inner" });

    // Header
    wrap.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title", text: "Accounts & Onboarding" }),
          mk("p", {
            class: "view-subtitle",
            text: "Monitor multi-account auth state, verify Google sessions in Chrome, discover local Chrome profiles, and add or safely remove squad roles.",
          }),
        ]),
        mk("div", { class: "view-actions" }, [
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-primary v-btn-sm",
              onClick: () => openAddAccountModal(),
            },
            ["+ Add Account"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-sm",
              onClick: () => {
                if (TCC.app && typeof TCC.app.navigate === "function") {
                  TCC.app.navigate("login");
                }
              },
            },
            [icon("userPlus", 13), "Chrome Sign-In Page"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-sm",
              disabled: _refreshBusy || _selectedRefreshRoles.size === 0,
              onClick: async () => {
                const roles = Array.from(_selectedRefreshRoles);
                for (const r of roles) {
                  await triggerRefresh(r);
                }
              },
            },
            [`Refresh Selected (${_selectedRefreshRoles.size})`]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-sm",
              disabled: _refreshBusy,
              onClick: () => triggerRefresh(),
            },
            [icon("refresh", 13), _refreshBusy ? "Refreshing…" : "Refresh All"]
          ),
          _refreshBusy
            ? mk(
                "button",
                {
                  type: "button",
                  class: "v-btn v-btn-danger v-btn-sm",
                  onClick: async () => {
                    if (api().cancelRefresh) await api().cancelRefresh();
                    _refreshBusy = false;
                    _refreshProgress = null;
                    appendConsoleLine("Refresh cancelled by user.", "warn");
                    renderAllActive();
                  },
                },
                ["Cancel"]
              )
            : null,
        ]),
      ])
    );

    // Guided Google Verification Banner(s)
    const bannerItems = [];
    if (verifyBanner && verifyBanner.verification_url) {
      const key = `${verifyBanner.role}|${verifyBanner.verification_url}`;
      if (!_dismissedVerifyKeys.has(key)) {
        bannerItems.push({
          key,
          role: verifyBanner.role || "account",
          email: verifyBanner.email || "",
          url: verifyBanner.verification_url,
          chromeDir: verifyBanner.chrome_profile_dir || "",
          message: verifyBanner.message || "Google requires interactive verification in Chrome before this role can sign in.",
        });
      }
    }
    accounts.forEach((acc) => {
      if (acc.state === "needs_verification") {
        const key = `${acc.role}|${acc.verification_url || "verify"}`;
        if (!_dismissedVerifyKeys.has(key) && !bannerItems.some((b) => b.role === acc.role)) {
          bannerItems.push({
            key,
            role: acc.role,
            email: acc.email,
            url: acc.verification_url || "",
            chromeDir: acc.chrome_profile_dir || "",
            message: acc.error || "Sign-in paused pending Google account verification.",
          });
        }
      }
    });

    bannerItems.forEach((b) => {
      wrap.appendChild(
        mk("div", { class: "verify-banner" }, [
          mk("div", { class: "verify-banner-main" }, [
            mk("span", { class: "verify-banner-icon" }, [icon("alert", 18)]),
            mk("div", {}, [
              mk("h3", {
                class: "verify-banner-title",
                text: `Verification Required: ${b.role}${b.email ? ` (${b.email})` : ""}`,
              }),
              mk("p", { class: "verify-banner-text", text: b.message }),
              b.url ? mk("span", { class: "verify-banner-url", text: b.url, title: b.url }) : null,
            ]),
          ]),
          mk("div", { class: "verify-banner-actions" }, [
            b.url
              ? mk(
                  "button",
                  {
                    type: "button",
                    class: "v-btn v-btn-warning v-btn-sm",
                    onClick: async () => {
                      if (!api().verifyInChrome) return;
                      try {
                        await api().verifyInChrome(b.url, b.chromeDir);
                        toast("Opened verification page in Chrome", "success");
                      } catch (err) {
                        toast(`Chrome open failed: ${err.message || err}`, "error");
                      }
                    },
                  },
                  [icon("external", 12), "Open Verification in Chrome"]
                )
              : null,
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                onClick: async () => {
                  if (!api().retryLogin) return;
                  try {
                    _loginBusy = true;
                    appendConsoleLine(`Retrying sign-in for ${b.role}…`, "info");
                    await api().retryLogin(b.role, b.chromeDir);
                    renderAllActive();
                  } catch (err) {
                    _loginBusy = false;
                    toast(`Retry failed: ${err.message || err}`, "error");
                  }
                },
              },
              [icon("refresh", 12), "Retry Sign-In"]
            ),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs v-btn-ghost",
                onClick: () => {
                  _dismissedVerifyKeys.add(b.key);
                  if (verifyBanner && verifyBanner.role === b.role) {
                    store().set({ verificationBanner: null });
                  }
                  renderAllActive();
                },
              },
              ["Dismiss"]
            ),
          ]),
        ])
      );
    });

    // Refresh Progress Strip
    if (_refreshBusy && _refreshProgress) {
      const done = Number(_refreshProgress.done || 0);
      const total = Math.max(1, Number(_refreshProgress.total || accounts.length || 1));
      const pct = Math.min(100, Math.round((done / total) * 100));
      wrap.appendChild(
        mk("div", { class: "refresh-progress-bar" }, [
          mk("span", { text: _refreshProgress.message || `Refreshing ${_refreshProgress.role || ""}…` }),
          mk("div", { class: "refresh-progress-track" }, [
            mk("div", { class: "refresh-progress-fill", style: `width:${pct}%` }),
          ]),
          mk("span", { class: "quota-slot-val", text: _refreshProgress.total ? `${done}/${total}` : "…" }),
        ])
      );
    }

    // KPI Strip
    const totalVal = kpis.total ?? accounts.length;
    const activeVal = kpis.active ?? accounts.filter((a) => a.state === "active").length;
    const paidVal = kpis.paid ?? accounts.filter((a) => a.state === "active" && isPaidTier(a.tier)).length;
    const freeVal = kpis.free ?? accounts.filter((a) => a.state === "active" && !isPaidTier(a.tier)).length;
    const verifyVal = kpis.needs_verification ?? accounts.filter((a) => a.state === "needs_verification").length;
    const unlinkedVal = kpis.unlinked_chrome ?? unlinkedChrome.length;

    const kpiCard = (label, val, pillClass) =>
      mk("div", { class: "kpi-card kpi-card-sm" }, [
        mk("span", { class: "kpi-label", text: label }),
        mk("div", { class: "kpi-value-row" }, [
          mk("span", { class: "kpi-value", text: String(val) }),
          pillClass ? mk("span", { class: pillClass, text: "•" }) : null,
        ]),
      ]);

    wrap.appendChild(
      mk("div", { class: "kpi-grid kpi-grid-compact" }, [
        kpiCard("Total", totalVal, ""),
        kpiCard("Active", activeVal, "v-pill v-pill-success"),
        kpiCard("Paid Pro/Ultra", paidVal, "v-pill v-pill-purple"),
        kpiCard("Free / Plus", freeVal, "v-pill v-pill-accent"),
        kpiCard("Verify", verifyVal, verifyVal > 0 ? "v-pill v-pill-warning" : ""),
        kpiCard("Unlinked", unlinkedVal, unlinkedVal > 0 ? "v-pill v-pill-purple" : ""),
      ])
    );

    // Squad-grouped Account Cards
    const grouped = new Map();
    accounts.forEach((acc) => {
      const sq = acc.squad || "Other / System";
      if (!grouped.has(sq)) grouped.set(sq, []);
      grouped.get(sq).push(acc);
    });
    const orderedSquads = SQUAD_ORDER.filter((s) => grouped.has(s)).concat(
      Array.from(grouped.keys()).filter((s) => !SQUAD_ORDER.includes(s))
    );

    orderedSquads.forEach((squadName) => {
      const list = grouped.get(squadName) || [];
      const grid = mk("div", { class: "account-grid" });

      list.forEach((acc) => {
        const chk = mk("input", {
          type: "checkbox",
          class: "account-check",
          checked: _selectedRefreshRoles.has(acc.role),
          "aria-label": `Select ${acc.role} for refresh`,
          onChange: (e) => {
            if (e.target.checked) _selectedRefreshRoles.add(acc.role);
            else _selectedRefreshRoles.delete(acc.role);
            renderAllActive();
          },
        });

        const renderSlot = (label, slot) =>
          mk("div", { class: "quota-slot" }, [
            mk("div", { class: "quota-slot-head" }, [
              mk("span", { text: label }),
              mk("span", { class: "quota-slot-val", text: slot.available ? `${slot.pct}%` : slot.text }),
            ]),
            mk("div", { class: "quota-slot-bar" }, [
              mk("div", {
                class: quotaFillClass(slot.pct),
                style: `width:${slot.available ? slot.pct : 0}%`,
              }),
            ]),
            slot.reset ? resetSpan(slot.reset, "Resets in ") : null,
          ]);

        const cardCls = `account-card${acc.state === "needs_verification" ? " is-warning" : acc.state === "error" ? " is-danger" : ""}`;
        const card = mk("div", { class: cardCls }, [
          mk("div", { class: "account-card-head" }, [
            mk("div", { class: "account-identity" }, [
              chk,
              mk("div", {}, [
                mk("div", { class: "account-role-row" }, [
                  mk("span", { class: "account-role-dot", style: `background:${roleColor(acc.role)}` }),
                  mk("span", { class: "account-role", text: acc.role }),
                ]),
                mk("div", { class: "account-email", text: acc.email || "No Gmail bound", title: acc.email || "" }),
              ]),
            ]),
          ]),
          mk("div", { class: "account-badges" }, [
            mk("span", { class: statePillClass(acc.state), text: STATE_LABELS[acc.state] || acc.state }),
            acc.tier &&
            String(acc.tier).trim().toLowerCase() !==
              String(STATE_LABELS[acc.state] || acc.state).trim().toLowerCase()
              ? mk("span", { class: tierPillClass(acc.tier), text: acc.tier })
              : null,
            acc.shared_email_with
              ? mk("span", { class: "v-pill v-pill-warning", text: `Shared w/ ${acc.shared_email_with}` })
              : null,
          ]),
          acc.model_families.length
            ? mk(
                "div",
                { class: "family-chips" },
                acc.model_families.map((fam) => mk("span", { class: "family-chip", text: fam }))
              )
            : null,
          mk("div", { class: "quota-slots" }, [
            renderSlot("Gemini Weekly", acc.gemini_weekly),
            renderSlot("Gemini 5h", acc.gemini_5h),
            renderSlot("Claude / GPT Weekly", acc.claude_weekly),
          ]),
          acc.error
            ? mk("div", {
                class: `account-alert-note${acc.state === "error" ? " is-error" : ""}`,
                text: acc.error.slice(0, 220),
              })
            : null,
          mk("div", { class: "account-card-actions" }, [
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs",
                disabled: _refreshBusy,
                onClick: () => triggerRefresh(acc.role),
              },
              [icon("refresh", 11), "Refresh"]
            ),
            acc.state === "needs_verification" || acc.verification_url
              ? mk(
                  "button",
                  {
                    type: "button",
                    class: "v-btn v-btn-xs v-btn-warning",
                    onClick: async () => {
                      if (acc.verification_url && api().verifyInChrome) {
                        await api().verifyInChrome(acc.verification_url, acc.chrome_profile_dir);
                        toast("Opened verification in Chrome", "success");
                      } else if (api().retryLogin) {
                        _loginBusy = true;
                        await api().retryLogin(acc.role, acc.chrome_profile_dir);
                      }
                    },
                  },
                  [icon("external", 11), "Verify in Chrome"]
                )
              : null,
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs v-btn-ghost",
                onClick: () => {
                  _highlightRole = acc.role;
                  if (TCC.app) TCC.app.navigate("models", { role: acc.role });
                },
              },
              ["Models"]
            ),
            acc.role !== "altoy"
              ? mk(
                  "button",
                  {
                    type: "button",
                    class: "v-btn v-btn-xs v-btn-danger",
                    title: `Delete account ${acc.role}`,
                    onClick: () => openDeleteAccountModal(acc),
                  },
                  [icon("trash", 11), "Delete"]
                )
              : null,
          ]),
        ]);
        grid.appendChild(card);
      });

      wrap.appendChild(
        mk("div", { class: "squad-group" }, [
          mk("div", { class: "squad-group-header" }, [
            mk("span", { class: "squad-group-title", text: `${squadName} (${list.length})` }),
          ]),
          grid,
        ])
      );
    });

    // Unlinked Local Chrome Accounts Section
    wrap.appendChild(
      mk("div", { class: "section-card" }, [
        mk("div", { class: "section-card-head" }, [
          mk("div", {}, [
            mk("h2", { class: "section-card-title", text: `Unlinked Local Chrome Accounts (${unlinkedChrome.length})` }),
            mk("p", {
              class: "section-card-sub",
              text: "Discovered from Google Chrome Local State. Click Link to prefill the onboarding wizard.",
            }),
          ]),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs",
              onClick: rescanChrome,
            },
            [icon("refresh", 11), "Rescan"]
          ),
        ]),
        unlinkedChrome.length
          ? mk(
              "div",
              { class: "chrome-profile-list", style: "padding:12px 16px;" },
              unlinkedChrome.map((cp) =>
                mk("div", { class: "chrome-profile-row" }, [
                  mk("div", { class: "chrome-profile-meta" }, [
                    mk("div", { class: "chrome-profile-title" }, [
                      mk("span", { text: cp.display_name || cp.profile_dir }),
                      mk("span", { class: "v-pill", text: cp.profile_dir }),
                      cp.ai_subscription_tier
                        ? mk("span", { class: "v-pill v-pill-purple", text: cp.ai_subscription_tier })
                        : null,
                    ]),
                    mk("span", { class: "chrome-profile-sub", text: cp.email || cp.gaia_name || "No Gmail metadata" }),
                  ]),
                  mk(
                    "button",
                    {
                      type: "button",
                      class: "v-btn v-btn-xs v-btn-primary",
                      onClick: () => {
                        _wizardChromeDir = cp.profile_dir;
                        renderAllActive();
                        const wiz = target.querySelector("#tcc-onboard-wizard");
                        if (wiz) wiz.scrollIntoView({ behavior: "smooth", block: "start" });
                      },
                    },
                    [icon("link", 11), "Link"]
                  ),
                ])
              )
            )
          : mk("div", {
              style: "padding:16px;font-size:12.5px;color:var(--text-muted);",
              text: "All discovered Chrome accounts are already linked (or Chrome Local State has no extra profiles).",
            }),
      ])
    );

    // 2-Column Onboarding Wizard + Redacted Console
    const squadSel = mk("select", {
      class: "v-select",
      onChange: (e) => {
        _wizardSquad = e.target.value;
      },
    });
    SQUAD_ORDER.slice(0, 4).forEach((sq) => {
      const opt = mk("option", { value: sq, text: sq });
      if (sq === _wizardSquad) opt.selected = true;
      squadSel.appendChild(opt);
    });

    const roleDatalist = mk("datalist", { id: "tcc-suggested-roles" });
    SUGGESTED_ROLES.forEach((r) => roleDatalist.appendChild(mk("option", { value: r })));
    const roleInput = mk("input", {
      type: "text",
      class: "v-input v-input-mono",
      list: "tcc-suggested-roles",
      placeholder: "e.g. worker_4",
      value: _wizardRole,
      onInput: (e) => {
        _wizardRole = e.target.value.trim();
      },
    });

    const pickerProfiles = chromeProfiles.length ? chromeProfiles : unlinkedChrome;
    const pickerList = mk("div", { class: "chrome-profile-list" });
    if (!pickerProfiles.length) {
      pickerList.appendChild(
        mk("div", {
          class: "aux-empty",
          text: "No Chrome profiles found. Click Rescan or check Chrome config path in Settings.",
        })
      );
    } else {
      pickerProfiles.forEach((cp) => {
        const isSel = _wizardChromeDir === cp.profile_dir;
        pickerList.appendChild(
          mk(
            "div",
            {
              class: `chrome-profile-row${isSel ? " is-selected" : ""}`,
              onClick: () => {
                _wizardChromeDir = cp.profile_dir;
                renderAllActive();
              },
            },
            [
              mk("div", { class: "chrome-profile-meta" }, [
                mk("div", { class: "chrome-profile-title" }, [
                  mk("span", { text: cp.display_name || cp.profile_dir }),
                  mk("span", { class: "v-pill", text: cp.profile_dir }),
                  cp.linked_role
                    ? mk("span", { class: "v-pill v-pill-success", text: `Linked: ${cp.linked_role}` })
                    : mk("span", { class: "v-pill v-pill-purple", text: "Unlinked" }),
                ]),
                mk("span", { class: "chrome-profile-sub", text: cp.email || cp.gaia_name || "Local Chrome profile" }),
              ]),
            ]
          )
        );
      });
    }

    const unlinkSel = mk("select", {
      id: `${idPrefix}unlink-role`,
      name: "unlink_role",
      class: "v-select",
      "aria-label": "Select role to remove",
      onChange: (e) => {
        _unlinkRole = e.target.value;
      },
    });
    if (!removableAccounts.length) {
      unlinkSel.appendChild(mk("option", { value: "", text: "No removable roles" }));
      unlinkSel.disabled = true;
    } else {
      removableAccounts.forEach((a) => {
        const opt = mk("option", { value: a.role, text: `${a.role}${a.email ? ` (${a.email})` : ""}` });
        if (a.role === _unlinkRole) opt.selected = true;
        unlinkSel.appendChild(opt);
      });
    }

    const wizardPanel = mk("div", { id: "tcc-onboard-wizard", class: "onboard-panel" }, [
      mk("div", { class: "section-card-head", style: "padding:0 0 8px;border-bottom:1px solid var(--border-subtle);" }, [
        mk("div", {}, [
          mk("h2", { class: "section-card-title", text: "Add / Link Account Wizard" }),
          mk("p", { class: "section-card-sub", text: "Bind a Chrome profile to a squad role and launch guided sign-in." }),
        ]),
        mk("button", { type: "button", class: "v-btn v-btn-xs", onClick: rescanChrome }, [icon("refresh", 11), "Rescan"]),
      ]),
      mk("div", { class: "form-grid" }, [
        mk("div", { class: "form-field" }, [mk("label", { class: "form-label", text: "Squad" }), squadSel]),
        mk("div", { class: "form-field" }, [mk("label", { class: "form-label", text: "Role Slug" }), roleInput, roleDatalist]),
      ]),
      mk("div", { class: "form-field" }, [
        mk("label", { class: "form-label", text: "Discovered Chrome Profile" }),
        pickerList,
      ]),
      mk("div", { class: "view-actions" }, [
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-primary v-btn-sm",
            disabled: _loginBusy,
            onClick: async () => {
              if (!_wizardRole) {
                toast("Enter a role slug (e.g. worker_4)", "warning");
                return;
              }
              if (!_wizardChromeDir) {
                toast("Select a Chrome profile from the list", "warning");
                return;
              }
              if (!api().linkAccount) return;
              try {
                _loginBusy = true;
                appendConsoleLine(`Linking role '${_wizardRole}' to ${_wizardChromeDir} (${_wizardSquad})…`, "info");
                renderAllActive();
                const res = await api().linkAccount({
                  role: _wizardRole,
                  squad: _wizardSquad,
                  chrome_profile_dir: _wizardChromeDir,
                });
                if (res && res.verification_url) {
                  store().set({
                    verificationBanner: {
                      role: _wizardRole,
                      chrome_profile_dir: _wizardChromeDir,
                      verification_url: res.verification_url,
                      message: "Complete Google verification in Chrome, then click Retry Sign-In.",
                    },
                  });
                }
                toast(`Started onboarding for ${_wizardRole}`, "info");
              } catch (err) {
                _loginBusy = false;
                appendConsoleLine(`Link error: ${err.message || err}`, "error");
                toast(`Link failed: ${err.message || err}`, "error");
                renderAllActive();
              }
            },
          },
          [icon("link", 12), _loginBusy ? "Sign-In Active…" : "Link & Sign In with Chrome"]
        ),
        _loginBusy
          ? mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-danger v-btn-sm",
                onClick: async () => {
                  if (api().cancelLogin) await api().cancelLogin();
                  _loginBusy = false;
                  appendConsoleLine("Sign-in cancelled by user.", "warn");
                  renderAllActive();
                },
              },
              ["Cancel Sign-In"]
            )
          : null,
      ]),

      // Safe Remove / Unlink
      mk("div", { class: "danger-zone-card", style: "margin-top:6px;" }, [
        mk("div", { style: "min-width:170px;flex:1;" }, [
          mk("div", { class: "settings-row-label", text: "Safe Remove / Unlink Role" }),
          mk("div", { class: "settings-row-desc", text: "Cleans models.conf & Chrome role links; archives or removes only inside profiles_dir (never host Chrome)." }),
        ]),
        mk("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap;" }, [
          unlinkSel,
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-danger v-btn-sm",
              disabled: !removableAccounts.length,
              onClick: () => {
                const role = _unlinkRole;
                if (!role) return;
                const matchAcc = removableAccounts.find((a) => a.role === role) || role;
                openDeleteAccountModal(matchAcc);
              },
            },
            [icon("trash", 12), "Remove / Delete"]
          ),
        ]),
      ]),
    ]);

    const consoleEl = mk("div", { class: "console-log", id: "tcc-onboard-console" });
    if (!_consoleLines.length) {
      consoleEl.appendChild(
        mk("span", {
          class: "console-line",
          text: "[ready] Redacted live onboarding & refresh console. OAuth tokens and secrets are stripped automatically.",
        })
      );
    } else {
      _consoleLines.forEach((ln) => {
        const cls = ln.level === "error" ? " is-error" : ln.level === "warn" ? " is-warn" : ln.level === "success" ? " is-success" : "";
        consoleEl.appendChild(
          mk("span", { class: `console-line${cls}` }, [
            mk("span", { class: "console-line-ts", text: `[${ln.ts}]` }),
            ln.text,
          ])
        );
      });
    }

    const consolePanel = mk("div", { class: "onboard-panel" }, [
      mk("div", { class: "section-card-head", style: "padding:0 0 8px;border-bottom:1px solid var(--border-subtle);" }, [
        mk("div", {}, [
          mk("h2", { class: "section-card-title", text: "Live Redacted Onboarding Console" }),
          mk("p", { class: "section-card-sub", text: "Streams sign-in, Chrome verification, and refresh logs." }),
        ]),
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-xs v-btn-ghost",
            onClick: () => {
              _consoleLines = [];
              renderAllActive();
            },
          },
          ["Clear"]
        ),
      ]),
      consoleEl,
    ]);

    wrap.appendChild(mk("div", { class: "onboard-grid" }, [wizardPanel, consolePanel]));
    target.appendChild(wrap);
    consoleEl.scrollTop = consoleEl.scrollHeight;
  }

  async function rescanChrome() {
    if (!api().getChromeProfiles) return;
    try {
      const res = await api().getChromeProfiles();
      const profiles = Array.isArray(res) ? res : res.profiles || res.chrome_profiles || [];
      const unlinked = Array.isArray(res && res.unlinked)
        ? res.unlinked
        : profiles.filter((p) => !p.linked_role);
      store().set({ chromeProfiles: profiles, unlinkedChrome: unlinked });
      appendConsoleLine(`Scanned Chrome Local State: ${profiles.length} total, ${unlinked.length} unlinked.`, "success");
      renderAllActive();
      toast(`Found ${profiles.length} Chrome profile(s)`, "success");
    } catch (err) {
      toast(`Chrome rescan failed: ${err.message || err}`, "error");
    }
  }

  /* ======================================================================
   * 3. ANTIGRAVITY-STYLE SETTINGS VIEW
   * ====================================================================== */
  async function loadMcpAndRules() {
    if (_mcpLoading || !api().getMcpAndRules) return;
    _mcpLoading = true;
    try {
      const res = await api().getMcpAndRules();
      _mcpData = res;
      if (res && res.bridge_status) store().set({ bridgeStatus: res.bridge_status });
      if (res && res.mcp_config) store().set({ mcpConfig: res.mcp_config });
      if (res && res.rules) store().set({ rules: res.rules });
    } catch (err) {
      toast(`Failed to load MCP/Rules: ${err.message || err}`, "error");
    } finally {
      _mcpLoading = false;
      renderSettings(_containers.settings);
    }
  }

  function renderPermissionsPanel(parent) {
    const s = Object.assign({}, store().get("settings") || {});
    const draft = {
      profiles_dir: s.profiles_dir || "",
      agy_bin: s.agy_bin || "",
      chrome_config_dir: s.chrome_config_dir || "",
      chrome_bin: s.chrome_bin || "",
      group_bin: s.group_bin || "",
      execution_policy: s.execution_policy || "auto",
      max_concurrent_workers: String(Math.max(1, Math.min(12, Number(s.max_concurrent_workers || 1)))),
      adaptive_concurrency: s.adaptive_concurrency ? "true" : "false",
      auto_failover: s.auto_failover === false ? "false" : "true",
      desktop_notifications: s.desktop_notifications === false ? "false" : "true",
      sound_notifications: s.sound_notifications ? "true" : "false",
      poll_interval_ms: String(s.poll_interval_ms || 2500),
      default_chat_sender: s.default_chat_sender || "admin",
      default_ai_model: s.default_ai_model || "Gemini Hydrogen",
      default_ai_effort: s.default_ai_effort || "High",
    };

    const inputs = {};
    const makeInputRow = (key, label, desc, opts) => {
      const o = opts || {};
      let ctrl;
      if (o.type === "select") {
        ctrl = mk("select", { class: "v-select" });
        o.options.forEach(([val, lbl]) => {
          const opt = mk("option", { value: val, text: lbl });
          if (String(draft[key]) === String(val)) opt.selected = true;
          ctrl.appendChild(opt);
        });
      } else {
        ctrl = mk("input", {
          type: o.type || "text",
          class: `v-input${o.mono ? " v-input-mono" : ""}${o.readOnly ? " v-input-readonly" : ""}`,
          value: o.value !== undefined ? o.value : draft[key],
          readonly: Boolean(o.readOnly),
        });
      }
      if (!o.readOnly) inputs[key] = ctrl;
      return mk("div", { class: "settings-row" }, [
        mk("div", { class: "settings-row-info" }, [
          mk("span", { class: "settings-row-label", text: label }),
          mk("span", { class: "settings-row-desc", text: desc }),
        ]),
        mk("div", { class: "settings-row-control" }, [ctrl]),
      ]);
    };

    const canonical = store().get("canonicalModels") || DEFAULT_CANONICAL_MODELS;
    const efforts = store().get("efforts") || DEFAULT_EFFORTS;
    const dataDir = s.data_dir || "";

    parent.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title", text: "Permissions & Paths" }),
          mk("p", { class: "view-subtitle", text: "Portable XDG storage, executable discovery, and AI execution policies." }),
        ]),
        mk("div", { class: "view-actions" }, [
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-sm",
              onClick: async () => {
                if (!api().autoDetectBins) return;
                try {
                  const res = await api().autoDetectBins();
                  const detected = res.detected || res;
                  ["agy_bin", "chrome_bin", "group_bin"].forEach((k) => {
                    if (detected[k] && inputs[k]) inputs[k].value = detected[k];
                  });
                  toast("Auto-detected local executables", "success");
                } catch (err) {
                  toast(`Auto-detect failed: ${err.message || err}`, "error");
                }
              },
            },
            [icon("refresh", 12), "Auto-Detect Binaries"]
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-primary v-btn-sm",
              onClick: async () => {
                if (!api().saveSettings) return;
                const patch = {};
                Object.keys(inputs).forEach((k) => {
                  if (k === "poll_interval_ms") {
                    patch[k] = Number(inputs[k].value) || 2500;
                  } else if (k === "max_concurrent_workers") {
                    patch[k] = Math.max(1, Math.min(12, Number(inputs[k].value) || 1));
                  } else if (
                    k === "adaptive_concurrency" ||
                    k === "auto_failover" ||
                    k === "desktop_notifications" ||
                    k === "sound_notifications"
                  ) {
                    patch[k] = inputs[k].value === "true";
                  } else {
                    patch[k] = inputs[k].value.trim();
                  }
                });
                try {
                  const saved = await api().saveSettings(patch);
                  store().set({ settings: Object.assign({}, s, saved.settings || saved || patch) });
                  toast("Settings saved", "success");
                } catch (err) {
                  toast(`Save failed: ${err.message || err}`, "error");
                }
              },
            },
            [icon("save", 12), "Save Settings"]
          ),
        ]),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Execution & Defaults" }));
    parent.appendChild(
      mk("div", { class: "settings-group" }, [
        makeInputRow("execution_policy", "Execution Policy", "Default approval policy for AI Commander turns, tools, and multi-account worker dispatch.", {
          type: "select",
          options: [
            ["auto", "Full Auto — All models, team workers & tools unlocked (Recommended)"],
            ["confirm", "Confirm before sensitive actions"],
            ["plan", "Plan only (read-only analysis)"],
            ["readonly", "Read-only"],
          ],
        }),
        makeInputRow(
          "max_concurrent_workers",
          "Parallel Workers (Concurrency)",
          "Default is 1x sequential (CPU-safe). Increase on powerful PCs to run multiple distinct team accounts simultaneously; Commander can also override on demand.",
          {
            type: "select",
            options: [
              ["1", "1x — Sequential (1 worker at a time, CPU-safe default)"],
              ["2", "2x — Parallel (up to 2 distinct accounts simultaneously)"],
              ["3", "3x — Parallel (up to 3 distinct accounts simultaneously)"],
              ["4", "4x — Parallel (up to 4 distinct accounts simultaneously)"],
              ["6", "6x — Parallel (high-end PC, up to 6 distinct accounts)"],
              ["8", "8x — Parallel (workstation, up to 8 distinct accounts)"],
              ["12", "12x — Max Parallel (all distinct worker accounts)"],
            ],
          }
        ),
        makeInputRow(
          "adaptive_concurrency",
          "Adaptive CPU/RAM Guard",
          "Automatically throttle parallel worker slots down when host CPU or RAM pressure rises above 70–85%.",
          {
            type: "select",
            options: [
              ["false", "Off — Use fixed concurrency slots"],
              ["true", "On — Auto-throttle parallel workers under heavy load"],
            ],
          }
        ),
        makeInputRow(
          "auto_failover",
          "Smart Quota Auto-Failover",
          "If an account hits a quota or 429 rate-limit error, automatically switch to the next highest-quota active account.",
          {
            type: "select",
            options: [
              ["true", "On — Auto-failover to next available account (Recommended)"],
              ["false", "Off — Stay on selected account"],
            ],
          }
        ),
        makeInputRow(
          "desktop_notifications",
          "Linux Desktop Notifications",
          "Trigger `notify-send` alerts when long-running workers finish, fail, or auto-failover.",
          {
            type: "select",
            options: [
              ["true", "On — Send desktop alerts"],
              ["false", "Off — Quiet mode"],
            ],
          }
        ),
        makeInputRow(
          "sound_notifications",
          "Completion Sound Chime",
          "Play a gentle built-in Web Audio chime when background workers complete.",
          {
            type: "select",
            options: [
              ["false", "Off (Silent)"],
              ["true", "On — Play gentle chime"],
            ],
          }
        ),
        makeInputRow("default_ai_model", "Default AI Model", "Base model pre-selected for new conversations.", {
          type: "select",
          options: canonical.map((m) => [m, m]),
        }),
        makeInputRow("default_ai_effort", "Default Thinking Level", "Reasoning depth for new conversations.", {
          type: "select",
          options: efforts.map((e) => [e, e]),
        }),
        makeInputRow("default_chat_sender", "Default Team Sender", "Identity used when posting to Team Feed.", { mono: true }),
        makeInputRow("poll_interval_ms", "Poll Interval (ms)", "Fallback sync interval when WebSocket reconnects.", {
          type: "number",
          mono: true,
        }),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Directories & Binaries" }));
    parent.appendChild(
      mk("div", { class: "settings-group" }, [
        makeInputRow("profiles_dir", "Profiles Directory", "Contains role folders, models.conf, accounts_report.json.", { mono: true }),
        makeInputRow("agy_bin", "agy CLI Binary", "Leave blank to auto-detect on PATH or ~/.local/bin/agy.", { mono: true }),
        makeInputRow("chrome_config_dir", "Chrome Config Directory", "Scanned read-only for Local State profiles.", { mono: true }),
        makeInputRow("chrome_bin", "Chrome / Chromium Binary", "Used for interactive verification & onboarding.", { mono: true }),
        makeInputRow("group_bin", "Team group Binary", "Optional CLI helper synced with Team Feed.", { mono: true }),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Read-Only XDG Locations" }));
    parent.appendChild(
      mk("div", { class: "settings-group" }, [
        makeInputRow("config_dir", "XDG Config Directory", "Stores settings.json with 0600 permissions.", {
          mono: true,
          readOnly: true,
          value: s.config_dir || "",
        }),
        makeInputRow("data_dir", "XDG Data Directory", "Stores team_bus.db and studio_history.db.", {
          mono: true,
          readOnly: true,
          value: dataDir,
        }),
        makeInputRow("studio_history_db", "History & Token Database", "Local SQLite WAL store for conversations and measured tokens.", {
          mono: true,
          readOnly: true,
          value: dataDir ? `${dataDir.replace(/\/$/, "")}/studio_history.db` : "",
        }),
      ])
    );

    // Portable Redacted Backup (Export / Import Settings, Models & Automations — ZERO OAuth tokens)
    const importInput = mk("input", {
      type: "file",
      accept: "application/json,.json",
      style: "display:none",
      onChange: async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file || !api().importSettingsBundle) return;
        try {
          const text = await file.text();
          const parsed = JSON.parse(text);
          const bundle = parsed.bundle || parsed;
          const res = await api().importSettingsBundle(bundle);
          toast(`Imported backup (models: ${res.imported?.models || 0}, automations: ${res.imported?.automations || 0})`, "success");
          if (TCC.app && TCC.app.refreshBootstrap) TCC.app.refreshBootstrap();
        } catch (err) {
          toast(`Import failed: ${err.message || err}`, "error");
        } finally {
          importInput.value = "";
        }
      },
    });
    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Portable Configuration Backup" }));
    parent.appendChild(
      mk("div", { class: "settings-group" }, [
        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("span", { class: "settings-row-label", text: "Export / Import Settings Bundle" }),
            mk("span", {
              class: "settings-row-desc",
              text: "Exports preferences, models.conf, and scheduled automations as JSON. Never includes OAuth tokens or credentials.",
            }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto", style: "display:flex;gap:8px;" }, [
            importInput,
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                onClick: async () => {
                  if (!api().exportSettingsBundle) return;
                  try {
                    const res = await api().exportSettingsBundle();
                    const blob = new Blob([JSON.stringify(res.bundle || res, null, 2)], { type: "application/json" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "tonytak-control-center-backup.json";
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    URL.revokeObjectURL(url);
                    toast("Exported portable settings bundle (0 secrets)", "success");
                  } catch (err) {
                    toast(`Export failed: ${err.message || err}`, "error");
                  }
                },
              },
              ["Export JSON"]
            ),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                onClick: () => importInput.click(),
              },
              ["Import JSON"]
            ),
          ]),
        ]),
      ])
    );
  }

  function renderAutomationsPanel(parent) {
    const playbooks = store().get("playbooks") || [];
    const autos = store().get("automations") || [];
    if (!_automationsLoading && !autos.length && api().getAutomations) {
      _automationsLoading = true;
      api()
        .getAutomations()
        .then((res) => {
          if (res && Array.isArray(res.automations)) store().set({ automations: res.automations });
        })
        .catch(() => {})
        .finally(() => {
          _automationsLoading = false;
        });
    }

    parent.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title", text: "Automations & Squad Playbooks" }),
          mk("p", {
            class: "view-subtitle",
            text: "Launch multi-agent DAG workflows with Git worktree isolation or schedule recurring tasks.",
          }),
        ]),
      ])
    );

    // Playbook controls bar
    const topicInput = mk("input", {
      type: "text",
      class: "v-input",
      dir: "auto",
      value: _pbTopic,
      placeholder: "Feature / audit topic (e.g. Payments API + security audit)…",
      onInput: (e) => { _pbTopic = e.target.value; },
    });
    const wdInput = mk("input", {
      type: "text",
      class: "v-input v-input-mono",
      value: _pbWorkDir,
      placeholder: "Optional project folder path…",
      onInput: (e) => { _pbWorkDir = e.target.value; },
    });
    const wtCb = mk("input", {
      type: "checkbox",
      checked: _pbUseWorktree,
      onChange: (e) => { _pbUseWorktree = Boolean(e.target.checked); },
    });

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "One-Click Multi-Agent Playbooks (DAG)" }));
    parent.appendChild(
      mk("div", { class: "settings-group", style: "padding:12px 14px;display:flex;flex-direction:column;gap:8px;" }, [
        mk("div", { style: "display:flex;gap:8px;flex-wrap:wrap;" }, [
          mk("div", { style: "flex:2;min-width:220px;" }, [topicInput]),
          mk("div", { style: "flex:2;min-width:220px;display:flex;gap:6px;" }, [
            wdInput,
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-sm",
                onClick: () => {
                  if (TCC.app && TCC.app.openWorkspacePicker) {
                    TCC.app.openWorkspacePicker(_pbWorkDir, (chosen) => {
                      _pbWorkDir = chosen;
                      wdInput.value = chosen;
                    });
                  }
                },
              },
              ["Browse"]
            ),
          ]),
        ]),
        mk("label", { style: "display:flex;align-items:center;gap:6px;font-size:12px;color:var(--text-secondary);cursor:pointer;" }, [
          wtCb,
          mk("span", { text: "🌿 Isolate parallel workers in separate Git worktrees for safe Diff & Merge" }),
        ]),
      ])
    );

    const isAr = TCC.i18n && TCC.i18n.getLang() === "ar";
    const pbGrid = mk("div", { class: "playbook-grid" });
    playbooks.forEach((pb) => {
      const steps = Array.isArray(pb.steps) ? pb.steps : [];
      pbGrid.appendChild(
        mk("div", { class: "playbook-card" }, [
          mk("div", { class: "mcp-file-top" }, [
            mk("strong", { dir: "auto", text: isAr ? (pb.name_ar || pb.name) : pb.name }),
            mk("span", { class: pb.parallel ? "v-pill v-pill-accent" : "v-pill", text: pb.parallel ? "Parallel DAG" : "Sequential" }),
          ]),
          mk("div", { class: "quota-slot-reset", dir: "auto", text: isAr ? (pb.description_ar || pb.description) : pb.description }),
          mk(
            "div",
            { class: "playbook-steps" },
            steps.map((st, idx) =>
              mk("span", {
                class: "family-chip",
                text: `${idx + 1}. @${st.role}${st.depends_on && st.depends_on.length ? " (after " + st.depends_on.join("+") + ")" : ""}`,
              })
            )
          ),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-primary v-btn-xs",
              onClick: async () => {
                if (!api().runPlaybook) return;
                try {
                  const res = await api().runPlaybook(pb.id, {
                    topic: (_pbTopic || "").trim() || pb.name,
                    working_dir: (_pbWorkDir || "").trim(),
                    use_worktree: _pbUseWorktree,
                  });
                  if (res && res.queue) store().set({ workerQueue: res.queue });
                  toast(`Started ${pb.name} (${(res.jobs || []).length} jobs queued)`, "success");
                  if (TCC.app && TCC.app.toggleAux) TCC.app.toggleAux("subagents");
                } catch (err) {
                  toast(`Playbook failed: ${err.message || err}`, "error");
                }
              },
            },
            ["▶ Run Playbook"]
          ),
        ])
      );
    });
    parent.appendChild(pbGrid);

    // Scheduled Automations CRUD
    parent.appendChild(mk("h2", { class: "settings-section-title", text: `Scheduled Automations (${autos.length})` }));
    const autoName = mk("input", { type: "text", class: "v-input", placeholder: "Name (e.g. Morning Quota Sync)" });
    const autoKind = mk("select", { class: "v-select" }, [
      mk("option", { value: "refresh_quotas", text: "Refresh Live Quotas" }),
      mk("option", { value: "playbook", text: "Run Playbook" }),
      mk("option", { value: "worker_job", text: "Run Single Worker Job" }),
    ]);
    const autoSched = mk("select", { class: "v-select" }, [
      mk("option", { value: "interval", text: "Every N minutes" }),
      mk("option", { value: "daily", text: "Daily at HH:MM" }),
    ]);
    const autoTiming = mk("input", { type: "text", class: "v-input v-input-mono", value: "60", placeholder: "60 (mins) or 09:00" });

    parent.appendChild(
      mk(
        "form",
        {
          class: "mcp-add-form",
          onSubmit: async (e) => {
            e.preventDefault();
            if (!autoName.value.trim() || !api().createAutomation) return;
            const sched = autoSched.value;
            const payload = {
              name: autoName.value.trim(),
              kind: autoKind.value,
              schedule_type: sched,
              interval_minutes: sched === "interval" ? Math.max(1, Number(autoTiming.value) || 60) : 60,
              daily_hhmm: sched === "daily" ? (autoTiming.value.trim() || "09:00") : "09:00",
              payload: { working_dir: _pbWorkDir || "", topic: autoName.value.trim() },
              enabled: true,
            };
            try {
              const res = await api().createAutomation(payload);
              const next = [res.automation].concat(store().get("automations") || []);
              store().set({ automations: next });
              toast(`Scheduled "${payload.name}"`, "success");
              renderSettings(_containers.settings);
            } catch (err) {
              toast(`Failed: ${err.message || err}`, "error");
            }
          },
        },
        [
          autoName,
          autoKind,
          autoSched,
          autoTiming,
          mk("button", { type: "submit", class: "v-btn v-btn-primary v-btn-sm", style: "grid-column:1 / -1;justify-self:start;" }, [
            "+ Create Automation",
          ]),
        ]
      )
    );

    if (!autos.length) {
      parent.appendChild(mk("div", { class: "aux-empty", text: "No scheduled automations yet. Create one above." }));
    } else {
      const aList = mk("div", { style: "display:flex;flex-direction:column;gap:8px;" });
      autos.forEach((au) => {
        const schedTxt = au.schedule_type === "daily" ? `Daily @ ${au.daily_hhmm}` : `Every ${au.interval_minutes}m`;
        aList.appendChild(
          mk("div", { class: "automation-row" }, [
            mk("div", {}, [
              mk("div", { style: "display:flex;align-items:center;gap:6px;" }, [
                mk("strong", { dir: "auto", text: au.name }),
                mk("span", { class: "v-pill", text: au.kind }),
                mk("span", { class: au.enabled ? "v-pill v-pill-success" : "v-pill", text: au.enabled ? schedTxt : "Paused" }),
              ]),
              mk("div", {
                class: "quota-slot-reset",
                text: `Runs: ${au.run_count || 0} · Last status: ${au.last_status || "idle"}${au.last_error ? ` · ${au.last_error}` : ""}`,
              }),
            ]),
            mk("div", { style: "display:flex;gap:6px;" }, [
              mk(
                "button",
                {
                  type: "button",
                  class: "v-btn v-btn-xs",
                  onClick: async () => {
                    try {
                      await api().runAutomationNow(au.id);
                      const fresh = await api().getAutomations();
                      store().set({ automations: fresh.automations || [] });
                      toast(`Triggered "${au.name}"`, "success");
                      renderSettings(_containers.settings);
                    } catch (err) {
                      toast(`Trigger failed: ${err.message || err}`, "error");
                    }
                  },
                },
                ["Run Now"]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: "v-btn v-btn-xs",
                  onClick: async () => {
                    await api().updateAutomation(au.id, { enabled: !au.enabled });
                    const fresh = await api().getAutomations();
                    store().set({ automations: fresh.automations || [] });
                    renderSettings(_containers.settings);
                  },
                },
                [au.enabled ? "Pause" : "Enable"]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: "v-btn v-btn-xs v-btn-danger",
                  onClick: async () => {
                    await api().deleteAutomation(au.id);
                    const fresh = await api().getAutomations();
                    store().set({ automations: fresh.automations || [] });
                    toast("Automation deleted", "info");
                    renderSettings(_containers.settings);
                  },
                },
                ["Delete"]
              ),
            ]),
          ])
        );
      });
      parent.appendChild(aList);
    }
  }

  function renderMcpPanel(parent) {
    if (!_mcpData && !_mcpLoading) {
      loadMcpAndRules();
    }
    const bridge = (_mcpData && _mcpData.bridge_status) || store().get("bridgeStatus") || {};
    const files = bridge.files || {};
    const worker = bridge.worker_status || store().get("workerStatus") || {};
    const mcpCfg = (_mcpData && (_mcpData.mcp_config || _mcpData.mcp_status)) || store().get("mcpConfig") || {};
    const servers = mcpCfg.servers || {};
    const serverNames = Object.keys(servers);
    const rulesRaw = (_mcpData && (_mcpData.rules_files || _mcpData.rules)) || store().get("rules") || [];
    const rulesList = Array.isArray(rulesRaw)
      ? rulesRaw
      : typeof rulesRaw === "object"
        ? Object.keys(rulesRaw).map((k) => ({ name: k, content: rulesRaw[k] }))
        : [];

    parent.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title", text: "MCP Servers & Rules" }),
          mk("p", {
            class: "view-subtitle",
            text: "Inspect team-orchestrator bridge status, redacted MCP server entries, and workspace rule documents.",
          }),
        ]),
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-sm",
            onClick: () => {
              _mcpData = null;
              loadMcpAndRules();
            },
          },
          [icon("refresh", 12), _mcpLoading ? "Loading…" : "Reload Status"]
        ),
      ])
    );

    // Bridge status cards
    const fileKeys = [
      ["team_bus_db", "team_bus.db"],
      ["group_chat_log", "group_chat.log"],
      ["models_conf", "models.conf"],
      ["team_mcp_server", "team-mcp/server.py"],
    ];
    const grid = mk("div", { class: "mcp-status-grid" });
    fileKeys.forEach(([k, label]) => {
      const info = files[k] || {};
      grid.appendChild(
        mk("div", { class: "mcp-file-row" }, [
          mk("div", { class: "mcp-file-top" }, [
            mk("span", { text: label }),
            mk("span", {
              class: info.exists ? "v-pill v-pill-success" : "v-pill v-pill-warning",
              text: info.exists ? "Present" : "Missing",
            }),
          ]),
          mk("span", { class: "mcp-file-path", text: info.path || "—" }),
        ])
      );
    });
    grid.appendChild(
      mk("div", { class: "mcp-file-row" }, [
        mk("div", { class: "mcp-file-top" }, [
          mk("span", { text: "Live Worker Lock" }),
          mk("span", {
            class: worker.busy ? "v-pill v-pill-accent" : "v-pill v-pill-success",
            text: worker.busy ? `Busy: ${worker.role || "worker"}` : "Idle",
          }),
        ]),
        mk("span", {
          class: "mcp-file-path",
          text: worker.busy ? `${worker.model || ""} PID ${worker.pid || "?"}` : "No active worker lock",
        }),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "team-orchestrator Bridge Status" }));
    parent.appendChild(grid);

    // MCP Config List (Interactive Enable/Disable + Add + Delete)
    const disabledServers = mcpCfg.disabled_servers || {};
    const allNames = Array.from(new Set(serverNames.concat(Object.keys(disabledServers))));

    parent.appendChild(
      mk("div", { style: "display:flex;align-items:center;justify-content:space-between;margin-top:16px;margin-bottom:8px;" }, [
        mk("h2", { class: "settings-section-title", style: "margin:0;", text: `Configured MCP Servers (${serverNames.length} active · ${Object.keys(disabledServers).length} disabled)` }),
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-xs v-btn-primary",
            onClick: () => {
              _showAddMcpForm = !_showAddMcpForm;
              renderSettings(_containers.settings);
            },
          },
          [_showAddMcpForm ? "Cancel" : "+ Add MCP Server"]
        ),
      ])
    );

    if (_showAddMcpForm) {
      const mName = mk("input", { type: "text", class: "v-input v-input-mono", placeholder: "server-name (e.g. my-mcp)" });
      const mCmd = mk("input", { type: "text", class: "v-input v-input-mono", placeholder: "command (e.g. npx or python3)" });
      const mArgs = mk("input", { type: "text", class: "v-input v-input-mono", placeholder: "args (space separated, e.g. -y @org/mcp)" });
      const mEnv = mk("input", { type: "text", class: "v-input v-input-mono", placeholder: "optional env KEY=VAL,KEY2=VAL2" });
      parent.appendChild(
        mk(
          "form",
          {
            class: "mcp-add-form",
            onSubmit: async (e) => {
              e.preventDefault();
              if (!mName.value.trim() || !mCmd.value.trim() || !api().upsertMcpServer) return;
              const argsArr = mArgs.value.trim() ? mArgs.value.trim().split(/\s+/) : [];
              const envObj = {};
              if (mEnv.value.trim()) {
                mEnv.value.split(",").forEach((pair) => {
                  const idx = pair.indexOf("=");
                  if (idx > 0) envObj[pair.slice(0, idx).trim()] = pair.slice(idx + 1).trim();
                });
              }
              try {
                await api().upsertMcpServer({ name: mName.value.trim(), command: mCmd.value.trim(), args: argsArr, env: envObj });
                toast(`Saved MCP server "${mName.value.trim()}"`, "success");
                _showAddMcpForm = false;
                _mcpData = null;
                loadMcpAndRules();
              } catch (err) {
                toast(`Failed: ${err.message || err}`, "error");
              }
            },
          },
          [
            mName,
            mCmd,
            mArgs,
            mEnv,
            mk("button", { type: "submit", class: "v-btn v-btn-primary v-btn-sm", style: "grid-column:1 / -1;justify-self:start;" }, ["Save MCP Server"]),
          ]
        )
      );
    }

    if (!allNames.length) {
      parent.appendChild(
        mk("div", {
          class: "aux-empty",
          text: mcpCfg.error || "No MCP servers discovered yet. Click '+ Add MCP Server' above.",
        })
      );
    } else {
      const list = mk("div", { style: "display:flex;flex-direction:column;gap:8px;" });
      allNames.forEach((name) => {
        const isEnabled = Object.prototype.hasOwnProperty.call(servers, name);
        const cfg = (isEnabled ? servers[name] : disabledServers[name]) || {};
        const envKeys = Array.isArray(cfg.env_keys) ? cfg.env_keys : Object.keys(cfg.env || {});
        list.appendChild(
          mk("div", { class: "mcp-server-card" }, [
            mk("div", { class: "mcp-file-top" }, [
              mk("strong", { text: name }),
              mk("div", { style: "display:flex;align-items:center;gap:6px;" }, [
                mk("span", {
                  class: isEnabled ? "v-pill v-pill-success" : "v-pill",
                  text: isEnabled ? "Enabled" : "Disabled",
                }),
                api().toggleMcpServer
                  ? mk(
                      "button",
                      {
                        type: "button",
                        class: "v-btn v-btn-xs",
                        onClick: async () => {
                          try {
                            await api().toggleMcpServer(name, !isEnabled);
                            toast(`${!isEnabled ? "Enabled" : "Disabled"} MCP "${name}"`, "success");
                            _mcpData = null;
                            loadMcpAndRules();
                          } catch (err) {
                            toast(`Toggle failed: ${err.message || err}`, "error");
                          }
                        },
                      },
                      [isEnabled ? "Disable" : "Enable"]
                    )
                  : null,
                api().deleteMcpServer
                  ? mk(
                      "button",
                      {
                        type: "button",
                        class: "v-btn v-btn-xs v-btn-danger",
                        onClick: async () => {
                          if (!window.confirm(`Delete MCP server "${name}" from config?`)) return;
                          try {
                            await api().deleteMcpServer(name);
                            toast(`Deleted MCP "${name}"`, "info");
                            _mcpData = null;
                            loadMcpAndRules();
                          } catch (err) {
                            toast(`Delete failed: ${err.message || err}`, "error");
                          }
                        },
                      },
                      ["Remove"]
                    )
                  : null,
              ]),
            ]),
            mk("div", {
              class: "mcp-file-path",
              text: `${cfg.command || ""} ${Array.isArray(cfg.args) ? cfg.args.join(" ") : ""}`.trim(),
            }),
            envKeys.length
              ? mk(
                  "div",
                  { class: "family-chips" },
                  envKeys.map((ek) => mk("span", { class: "family-chip", text: `${ek}=[REDACTED]` }))
                )
              : null,
          ])
        );
      });
      parent.appendChild(list);
    }

    // Interactive Rules Viewer / Editor
    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Company & Agent Rules (Interactive Editor)" }));
    if (!rulesList.length) {
      parent.appendChild(
        mk("div", {
          class: "aux-empty",
          text: "No COMPANY_RULES.md, AGENTS.md, or GEMINI.md files found yet.",
        })
      );
    } else {
      const safeIdx = Math.min(_activeRuleIdx, rulesList.length - 1);
      const current = rulesList[safeIdx] || {};
      const tabs = mk(
        "div",
        { class: "view-actions", style: "justify-content:space-between;width:100%;" },
        [
          mk(
            "div",
            { style: "display:flex;gap:6px;flex-wrap:wrap;" },
            rulesList.map((r, i) =>
              mk(
                "button",
                {
                  type: "button",
                  class: `v-btn v-btn-xs${i === safeIdx ? " v-btn-primary" : ""}`,
                  onClick: () => {
                    _activeRuleIdx = i;
                    _ruleEditMode = false;
                    renderSettings(_containers.settings);
                  },
                },
                [r.name || r.label || r.path || `Rule ${i + 1}`]
              )
            )
          ),
          mk("div", { style: "display:flex;gap:6px;" }, [
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs",
                onClick: () => {
                  _ruleEditMode = !_ruleEditMode;
                  if (_ruleEditMode) _ruleEditDraft = current.content || current.text || "";
                  renderSettings(_containers.settings);
                },
              },
              [_ruleEditMode ? "Preview" : "Edit Rule"]
            ),
            _ruleEditMode && api().saveRuleFile && current.path
              ? mk(
                  "button",
                  {
                    type: "button",
                    class: "v-btn v-btn-xs v-btn-primary",
                    onClick: async () => {
                      try {
                        await api().saveRuleFile(current.path, _ruleEditDraft);
                        toast(`Saved ${current.name}`, "success");
                        _ruleEditMode = false;
                        _mcpData = null;
                        loadMcpAndRules();
                      } catch (err) {
                        toast(`Save failed: ${err.message || err}`, "error");
                      }
                    },
                  },
                  ["Save Changes"]
                )
              : null,
          ]),
        ]
      );
      parent.appendChild(tabs);
      if (current.path) {
        parent.appendChild(mk("span", { class: "mcp-file-path", text: current.path }));
      }
      if (_ruleEditMode) {
        parent.appendChild(
          mk("textarea", {
            class: "rules-editor-textarea",
            dir: "auto",
            value: _ruleEditDraft,
            onInput: (e) => {
              _ruleEditDraft = e.target.value;
            },
          })
        );
      } else {
        parent.appendChild(
          mk("pre", {
            class: "rules-viewer",
            dir: "auto",
            text: current.content || current.text || "(empty file)",
          })
        );
      }
    }
  }

  function applyAppearancePref(patch) {
    if (patch.theme) {
      document.documentElement.setAttribute("data-theme", patch.theme);
      store().set({ theme: patch.theme });
      try {
        localStorage.setItem("tcc_theme", patch.theme);
      } catch (_) {
        /* ignore */
      }
    }
    if (patch.chat_width) {
      const wAttr = patch.chat_width <= 720 ? "narrow" : patch.chat_width >= 980 ? "wide" : "standard";
      document.documentElement.setAttribute("data-chat-width", wAttr);
      document.documentElement.style.setProperty("--chat-max-width", `${patch.chat_width}px`);
      store().set({ chatWidth: patch.chat_width });
      try {
        localStorage.setItem("tcc_chat_width", String(patch.chat_width));
      } catch (_) {
        /* ignore */
      }
    }
    if (patch.font_size) {
      const fAttr = patch.font_size === "small" ? "sm" : patch.font_size === "large" ? "lg" : "md";
      document.documentElement.setAttribute("data-font-size", fAttr);
      const pxMap = { small: "13px", medium: "14px", large: "15.5px" };
      document.documentElement.style.setProperty("--chat-font-size", pxMap[patch.font_size] || "14px");
      store().set({ fontSize: patch.font_size });
      try {
        localStorage.setItem("tcc_font_size", patch.font_size);
      } catch (_) {
        /* ignore */
      }
    }
    if (typeof patch.show_landing === "boolean") {
      const nextSettings = Object.assign({}, store().get("settings") || {}, { show_landing: patch.show_landing });
      store().set({ showLanding: patch.show_landing, settings: nextSettings });
      try {
        localStorage.setItem("tcc_show_landing", patch.show_landing ? "1" : "0");
      } catch (_) {
        /* ignore */
      }
    }
    if (api().saveSettings) {
      api()
        .saveSettings(patch)
        .catch((err) => {
          toast(`Failed to save preference: ${err && err.message ? err.message : err}`, "error");
        });
    }
    renderSettings(_containers.settings);
  }

  function renderAppearancePanel(parent) {
    const theme = store().get("theme") || document.documentElement.getAttribute("data-theme") || "dark";
    const width = Number(store().get("chatWidth") || 820);
    const fontSize = store().get("fontSize") || "medium";
    const settingsObj = store().get("settings") || {};
    const showLandingPref =
      store().get("showLanding") !== undefined
        ? Boolean(store().get("showLanding"))
        : settingsObj.show_landing !== false;

    parent.appendChild(
      mk("div", { class: "view-header" }, [
        mk("div", { class: "view-title-group" }, [
          mk("h1", { class: "view-title", text: "Appearance" }),
          mk("p", { class: "view-subtitle", text: "Customize theme, reading column width, and message typography. Changes apply live and persist." }),
        ]),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Color Theme" }));
    parent.appendChild(
      mk("div", { class: "theme-preview-grid" }, [
        mk(
          "button",
          {
            type: "button",
            class: `theme-preview-card${theme === "dark" ? " active" : ""}`,
            onClick: () => applyAppearancePref({ theme: "dark" }),
          },
          [
            mk("div", { class: "theme-preview-mock is-dark" }, [
              mk("div", { class: "mock-side" }),
              mk("div", { class: "mock-main" }, [
                mk("div", { class: "mock-accent" }),
                mk("div", { class: "mock-line" }),
                mk("div", { class: "mock-line", style: "width:70%" }),
              ]),
            ]),
            mk("div", { class: "theme-preview-label" }, [
              mk("span", { text: "Dark Obsidian" }),
              theme === "dark" ? mk("span", { class: "v-pill v-pill-accent", text: "Active" }) : null,
            ]),
          ]
        ),
        mk(
          "button",
          {
            type: "button",
            class: `theme-preview-card${theme === "light" ? " active" : ""}`,
            onClick: () => applyAppearancePref({ theme: "light" }),
          },
          [
            mk("div", { class: "theme-preview-mock is-light" }, [
              mk("div", { class: "mock-side" }),
              mk("div", { class: "mock-main" }, [
                mk("div", { class: "mock-accent" }),
                mk("div", { class: "mock-line" }),
                mk("div", { class: "mock-line", style: "width:70%" }),
              ]),
            ]),
            mk("div", { class: "theme-preview-label" }, [
              mk("span", { text: "Light Paper" }),
              theme === "light" ? mk("span", { class: "v-pill v-pill-accent", text: "Active" }) : null,
            ]),
          ]
        ),
      ])
    );

    parent.appendChild(mk("h2", { class: "settings-section-title", text: "Typography & Layout" }));
    parent.appendChild(
      mk("div", { class: "settings-group" }, [
        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("span", { class: "settings-row-label", text: "Interface Language (RTL / LTR)" }),
            mk("span", { class: "settings-row-desc", text: "Switch the entire application layout between English (LTR) and Arabic (RTL)." }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto" }, [
            mk("div", { class: "segmented-control" }, [
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${(!TCC.i18n || TCC.i18n.getLang() !== "ar") ? " active" : ""}`,
                  onClick: () => {
                    if (TCC.i18n) TCC.i18n.setLang("en", { persist: true });
                    renderSettings(_containers.settings);
                  },
                },
                ["English (LTR)"]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${TCC.i18n && TCC.i18n.getLang() === "ar" ? " active" : ""}`,
                  onClick: () => {
                    if (TCC.i18n) TCC.i18n.setLang("ar", { persist: true });
                    renderSettings(_containers.settings);
                  },
                },
                ["العربية (RTL)"]
              ),
            ]),
          ]),
        ]),

        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("span", { class: "settings-row-label", text: "Theme Mode" }),
            mk("span", { class: "settings-row-desc", text: "Quick toggle between dark and light workspaces." }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto" }, [
            mk("div", { class: "segmented-control" }, [
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${theme === "dark" ? " active" : ""}`,
                  onClick: () => applyAppearancePref({ theme: "dark" }),
                },
                ["Dark"]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: `seg-btn${theme === "light" ? " active" : ""}`,
                  onClick: () => applyAppearancePref({ theme: "light" }),
                },
                ["Light"]
              ),
            ]),
          ]),
        ]),

        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("span", { class: "settings-row-label", text: "Reading Width" }),
            mk("span", { class: "settings-row-desc", text: "Maximum width of the centered conversation column." }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto" }, [
            mk(
              "div",
              { class: "segmented-control" },
              [
                [720, "Compact 720px"],
                [820, "Balanced 820px"],
                [980, "Wide 980px"],
              ].map(([px, label]) =>
                mk(
                  "button",
                  {
                    type: "button",
                    class: `seg-btn${width === px ? " active" : ""}`,
                    onClick: () => applyAppearancePref({ chat_width: px }),
                  },
                  [label]
                )
              )
            ),
          ]),
        ]),

        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("span", { class: "settings-row-label", text: "Font Size" }),
            mk("span", { class: "settings-row-desc", text: "Base readability scale for chat prose and transcripts." }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto" }, [
            mk(
              "div",
              { class: "segmented-control" },
              [
                ["small", "Small"],
                ["medium", "Medium"],
                ["large", "Large"],
              ].map(([val, label]) =>
                mk(
                  "button",
                  {
                    type: "button",
                    class: `seg-btn${fontSize === val ? " active" : ""}`,
                    onClick: () => applyAppearancePref({ font_size: val }),
                  },
                  [label]
                )
              )
            ),
          ]),
        ]),

        mk("div", { class: "settings-row" }, [
          mk("div", { class: "settings-row-info" }, [
            mk("label", {
              class: "settings-row-label",
              for: "setting-show-landing",
              text: "Show Welcome Landing Page on Startup",
            }),
            mk("span", {
              class: "settings-row-desc",
              text: "Open the Welcome Landing Page with quick actions and fast engine status when launching tonytak Studio. Disable to jump directly into Chat.",
            }),
          ]),
          mk("div", { class: "settings-row-control settings-row-control-auto" }, [
            mk("span", {
              class: showLandingPref ? "v-pill v-pill-accent" : "v-pill",
              text: showLandingPref ? "On" : "Off",
            }),
            mk("label", { class: "toggle-switch", for: "setting-show-landing" }, [
              mk("input", {
                type: "checkbox",
                id: "setting-show-landing",
                name: "show_landing",
                checked: showLandingPref,
                "aria-label": "Show Welcome Landing Page on Startup",
                onChange: (e) => applyAppearancePref({ show_landing: Boolean(e.target.checked) }),
              }),
              mk("span", { class: "toggle-slider" }),
            ]),
          ]),
        ]),
      ])
    );
  }

  function renderModels(data) {
    if (data && typeof data === "object") {
      const patch = {};
      if (data.assignments || data.models_conf) patch.modelsConf = data.assignments || data.models_conf;
      if (data.accounts) patch.accounts = data.accounts;
      if (data.token_summary) patch.tokenSummary = data.token_summary;
      if (data.role) _highlightRole = data.role;
      if (Object.keys(patch).length) store().set(patch);
    }
    renderModelsContent(_containers.models, false);
    if (store().get("route") === "settings" && _settingsTab === "models") {
      renderSettings(_containers.settings);
    }
  }

  function renderAccounts(data) {
    if (data && typeof data === "object") {
      const patch = {};
      if (data.accounts) patch.accounts = data.accounts;
      if (data.kpis) patch.kpis = data.kpis;
      if (data.unlinked_chrome) patch.unlinkedChrome = data.unlinked_chrome;
      if (data.chrome_profiles) patch.chromeProfiles = data.chrome_profiles;
      if (Object.keys(patch).length) store().set(patch);
    }
    renderAccountsContent(_containers.accounts, false);
    if (store().get("route") === "settings" && _settingsTab === "accounts") {
      renderSettings(_containers.settings);
    }
  }

  function renderSettings(data, initialTab) {
    const target = _containers.settings;
    if (!target) return;
    if (data && typeof data === "object" && !Array.isArray(data) && (data.profiles_dir || data.theme || data.settings)) {
      store().set({ settings: data.settings || data });
    }
    if (initialTab) _settingsTab = initialTab;

    clearNode(target);

    const navItems = [
      { id: "models", label: "Models & Usage", iconName: "chart" },
      { id: "accounts", label: "Accounts & Onboarding", iconName: "users" },
      { divider: true },
      { id: "permissions", label: "Permissions & Paths", iconName: "folder" },
      { id: "automations", label: "Automations & Playbooks", iconName: "refresh" },
      { id: "mcp", label: "MCP Servers & Rules", iconName: "server" },
      { id: "appearance", label: "Appearance & Language", iconName: "palette" },
    ];

    const nav = mk("nav", { class: "settings-nav", "aria-label": "Settings sections" }, [
      mk("div", { class: "settings-nav-heading", text: "Settings" }),
    ]);
    navItems.forEach((item) => {
      if (item.divider) {
        nav.appendChild(mk("div", { class: "settings-nav-divider" }));
        return;
      }
      nav.appendChild(
        mk(
          "button",
          {
            type: "button",
            class: `settings-nav-item${_settingsTab === item.id ? " active" : ""}`,
            onClick: () => {
              _settingsTab = item.id;
              renderSettings(null, item.id);
            },
          },
          [icon(item.iconName, 15), mk("span", { text: item.label })]
        )
      );
    });

    const canvas = mk("div", { class: "settings-canvas" });
    switch (_settingsTab) {
      case "models":
        renderModelsContent(canvas, true);
        break;
      case "accounts":
        renderAccountsContent(canvas, true);
        break;
      case "permissions":
        renderPermissionsPanel(canvas);
        break;
      case "automations":
        renderAutomationsPanel(canvas);
        break;
      case "mcp":
        renderMcpPanel(canvas);
        break;
      case "appearance":
      default:
        _settingsTab = "appearance";
        renderAppearancePanel(canvas);
        break;
    }

    target.appendChild(
      mk("div", { class: "settings-shell" }, [
        nav,
        mk("div", { class: "settings-canvas-scroll" }, [canvas]),
      ])
    );
  }

  function renderAllActive() {
    const route = store().get("route") || "chat";
    if (route === "models") renderModelsContent(_containers.models, false);
    if (route === "accounts") renderAccountsContent(_containers.accounts, false);
    if (route === "settings") renderSettings(_containers.settings);
  }

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    const d = evt.data || {};
    switch (evt.type) {
      case "refresh_progress":
        _refreshBusy = true;
        _refreshProgress = {
          done: d.done ?? d.completed ?? 0,
          total: d.total ?? 0,
          role: d.role || "",
          message: d.message || (d.role ? `Syncing ${d.role}…` : "Syncing live quotas…"),
        };
        if (Array.isArray(d.accounts)) {
          const patch = { accounts: d.accounts };
          if (d.kpis && typeof d.kpis === "object") patch.kpis = d.kpis;
          if (d.token_summary && typeof d.token_summary === "object") patch.tokenSummary = d.token_summary;
          store().set(patch);
        }
        if (d.message) appendConsoleLine(d.message, "info");
        renderAllActive();
        break;

      case "refresh_done":
        _refreshBusy = false;
        _refreshProgress = null;
        appendConsoleLine(d.error ? `Refresh finished with error: ${d.error}` : "Live account refresh completed.", d.error ? "error" : "success");
        reloadAccountsData();
        break;

      case "login_log":
        if (d.line || d.message) {
          const msg = d.line || d.message;
          const lvl = /error|failed|denied/i.test(msg) ? "error" : /verif|warn/i.test(msg) ? "warn" : "info";
          appendConsoleLine(msg, lvl);
          renderAllActive();
        }
        break;

      case "login_done":
        _loginBusy = false;
        if (d.needs_verification || d.verification_url) {
          store().set({
            verificationBanner: {
              role: d.role || _wizardRole || "account",
              email: d.email || "",
              chrome_profile_dir: d.chrome_profile_dir || _wizardChromeDir || "",
              verification_url: d.verification_url || "",
              message: d.message || "Google requires verification in Chrome before completing sign-in.",
            },
          });
          appendConsoleLine(`Verification required for ${d.role || "account"}.`, "warn");
          toast(`Google verification required for ${d.role || "account"}`, "warning");
        } else if (d.ok === false || d.error) {
          appendConsoleLine(`Sign-in failed: ${d.error || "Unknown error"}`, "error");
          toast(`Sign-in failed: ${d.error || "Unknown error"}`, "error");
        } else {
          appendConsoleLine(`Sign-in succeeded for ${d.role || "account"}.`, "success");
          toast(`Signed in ${d.role || "account"}`, "success");
        }
        reloadAccountsData();
        break;

      case "token_update":
        if (store().get("route") === "models" || (store().get("route") === "settings" && _settingsTab === "models")) {
          renderAllActive();
        }
        break;

      case "settings_updated":
        renderAllActive();
        break;

      case "worker_status":
        if (store().get("route") === "settings" && _settingsTab === "mcp") {
          renderSettings(_containers.settings);
        }
        break;

      default:
        break;
    }
  }

  function init(containers) {
    const c = containers || {};
    _containers = {
      models: c.models || document.getElementById("view-models"),
      accounts: c.accounts || document.getElementById("view-accounts"),
      settings: c.settings || document.getElementById("view-settings"),
    };
  }

  TCC.settings = {
    init,
    renderModels,
    renderAccounts,
    renderSettings,
    handleWsEvent,
  };
})();
