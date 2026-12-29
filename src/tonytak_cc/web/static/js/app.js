/* tonytak Control Center — SPA Router, Sidebar History, Shortcuts & WS Fanout
 * Exposed API:
 *   window.TCC.app = { navigate, openConversation, toggleAux, toggleTheme, refreshBootstrap }
 * Strict XSS safety: DOM APIs + textContent + createElementNS only (zero innerHTML).
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TCC = (window.TCC = window.TCC || {});

  const ROUTE_META = {
    landing: { title: "Welcome", subtitle: "NenKore · Multi-Agent AI Command Studio" },
    chat: { title: "Conversations", subtitle: "Agentic desktop workspace" },
    team: { title: "Team Feed", subtitle: "Structured SQLite WAL team bus" },
    models: { title: "Models & Usage", subtitle: "Official % quotas, measured tokens & model matrix" },
    accounts: { title: "Accounts & Onboarding", subtitle: "Google verification, Chrome discovery & role linking" },
    login: { title: "Google Chrome Sign-In", subtitle: "Connect & verify Google accounts via local Chrome profiles" },
    remote: { title: "Remote Control", subtitle: "Phone PWA, Cloudflare tunnel, Live Screen & Admin Portal" },
    doctor: { title: "System Doctor", subtitle: "Smart dependency & version compatibility checker" },
    profile: { title: "Profile", subtitle: "Account info, Plans (Free / Plus / Pro), Coupons & Linked PCs" },
    settings: { title: "Settings", subtitle: "Workspace paths, MCP bridge & appearance" },
  };
  const VALID_ROUTES = Object.keys(ROUTE_META);

  let _searchQuery = "";
  let _squadFilter = "all";
  let _auxWidth = 340;
  let _warmupBusy = false;

  function ensureStore() {
    if (TCC.store && typeof TCC.store.get === "function") return TCC.store;
    // Defensive fallback store only if api.js did not initialize one.
    const state = {
      route: "chat",
      theme: "dark",
      chatWidth: 820,
      fontSize: "medium",
      auxOpen: false,
      auxTab: "subagents",
      sidebarOpen: true,
      wsConnected: false,
      settings: {},
      accounts: [],
      kpis: {},
      unlinkedChrome: [],
      chromeProfiles: [],
      modelsConf: {},
      conversations: [],
      activeConversationId: null,
      messages: [],
      activeSubagents: [],
      backgroundTasks: [],
      teamMessages: [],
      teamChannel: "all",
      channels: [],
      tokenSummary: {},
      workerStatus: {},
      bridgeStatus: {},
      rules: [],
      mcpConfig: {},
      artifacts: [],
      selectedModel: "Gemini Hydrogen",
      selectedEffort: "High",
      continueSession: true,
      streamingTurnId: null,
      verificationBanner: null,
      serverHealth: {},
      showLanding: true,
    };
    const listeners = new Set();
    TCC.store = {
      state,
      get: (k) => state[k],
      set: (patch) => {
        Object.assign(state, patch);
        listeners.forEach((fn) => {
          try {
            fn(state, patch);
          } catch (_) {
            /* ignore listener error */
          }
        });
      },
      subscribe: (fn) => {
        listeners.add(fn);
        return () => listeners.delete(fn);
      },
    };
    return TCC.store;
  }

  function store() {
    return ensureStore();
  }
  function api() {
    return TCC.api || {};
  }
  function dom() {
    return TCC.dom || {};
  }

  function lsGet(key, fallback) {
    try {
      const v = localStorage.getItem(key);
      return v === null ? fallback : v;
    } catch (_) {
      return fallback;
    }
  }

  function lsSet(key, val) {
    try {
      localStorage.setItem(key, String(val));
    } catch (_) {
      /* ignore quota / privacy errors */
    }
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
    if (attrs) Object.keys(attrs).forEach((k) => node.setAttribute(k, String(attrs[k])));
    return node;
  }

  function icon(name, size) {
    if (TCC.icons && typeof TCC.icons.svg === "function") {
      try {
        return TCC.icons.svg(name, size || 13);
      } catch (_) {
        /* fallback */
      }
    }
    const s = size || 13;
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
      pin: [
        ["path", { d: "M12 17v5" }],
        ["path", { d: "M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V17h14v-1.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1v4.76Z" }],
      ],
      edit: [
        ["path", { d: "M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" }],
      ],
      trash: [
        ["polyline", { points: "3 6 5 6 21 6" }],
        ["path", { d: "M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" }],
      ],
      close: [
        ["line", { x1: 18, y1: 6, x2: 6, y2: 18 }],
        ["line", { x1: 6, y1: 6, x2: 18, y2: 18 }],
      ],
    };
    (map[name] || map.edit).forEach(([t, a]) => svg.appendChild(svgEl(t, a)));
    return svg;
  }

  function toast(msg, kind) {
    if (dom().toast) dom().toast(msg, kind || "info");
  }

  function fmtRel(val) {
    if (dom().formatRelativeTime) return dom().formatRelativeTime(val);
    if (!val) return "";
    const ms = typeof val === "number" ? (val < 1e12 ? val * 1000 : val) : Date.parse(val);
    if (!ms || Number.isNaN(ms)) return "";
    const diff = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diff < 60) return "just now";
    if (diff < 3600) return `${Math.floor(diff / 60)}m`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
    return `${Math.floor(diff / 86400)}d`;
  }

  /* ---- Visual Preference Application ---- */
  function applyVisualPrefs(theme, chatWidth, fontSize) {
    const t = theme === "light" ? "light" : "dark";
    const w = [720, 820, 980].includes(Number(chatWidth)) ? Number(chatWidth) : 820;
    const fRaw = String(fontSize || "medium").toLowerCase();
    const f = fRaw === "sm" || fRaw === "small" ? "small" : fRaw === "lg" || fRaw === "large" ? "large" : "medium";
    const fAttr = f === "small" ? "sm" : f === "large" ? "lg" : "md";
    const wAttr = w <= 720 ? "narrow" : w >= 980 ? "wide" : "standard";
    const pxMap = { small: "13px", medium: "14px", large: "15.5px" };

    document.documentElement.setAttribute("data-theme", t);
    document.documentElement.setAttribute("data-chat-width", wAttr);
    document.documentElement.style.setProperty("--chat-max-width", `${w}px`);
    document.documentElement.setAttribute("data-font-size", fAttr);
    document.documentElement.style.setProperty("--chat-font-size", pxMap[f]);

    store().set({ theme: t, chatWidth: w, fontSize: f });
    lsSet("tcc_theme", t);
    lsSet("tcc_chat_width", w);
    lsSet("tcc_font_size", f);
  }

  function setPillContent(pillEl, label, dotClass) {
    if (!pillEl) return;
    const spans = pillEl.querySelectorAll("span");
    const dot = pillEl.querySelector(".dot");
    if (dot && spans.length >= 2) {
      dot.className = `dot ${dotClass}`;
      spans[spans.length - 1].textContent = label;
    } else {
      pillEl.textContent = label;
    }
  }

  function applyLayoutState() {
    const shell = document.getElementById("tcc-app");
    const sidebar = document.getElementById("tcc-sidebar");
    const aux = document.getElementById("tcc-aux");
    const resizer = document.getElementById("tcc-aux-resizer");
    const expandBtn = document.getElementById("btn-expand-sidebar");
    const toggleAuxBtn = document.getElementById("btn-toggle-aux");

    const sidebarOpen = store().get("sidebarOpen") !== false;
    const auxOpen = Boolean(store().get("auxOpen"));

    if (shell) {
      shell.classList.toggle("sidebar-collapsed", !sidebarOpen);
      shell.classList.toggle("aux-closed", !auxOpen);
    }
    if (sidebar) {
      sidebar.classList.toggle("collapsed", !sidebarOpen);
    }
    if (expandBtn) {
      expandBtn.style.display = sidebarOpen ? "none" : "";
    }
    if (toggleAuxBtn) {
      toggleAuxBtn.classList.toggle("active", auxOpen);
      toggleAuxBtn.setAttribute("aria-expanded", auxOpen ? "true" : "false");
    }
    if (aux) {
      aux.classList.toggle("closed", !auxOpen);
      aux.classList.toggle("open", auxOpen);
      if (auxOpen) {
        aux.style.width = `${_auxWidth}px`;
      }
    }
    if (resizer) {
      resizer.style.display = auxOpen ? "" : "none";
    }
  }

  /* ---- Engine Health Normalization & Warmup ---- */
  function extractEngine(raw) {
    if (!raw || typeof raw !== "object") return {};
    if (raw.engine && typeof raw.engine === "object") return raw.engine;
    return raw;
  }

  function getHashRoute() {
    const raw = String(window.location.hash || "").replace(/^#\/?/, "").trim().toLowerCase();
    const route = raw.split(/[/?]/)[0];
    return VALID_ROUTES.includes(route) ? route : "";
  }

  async function triggerWarmup() {
    if (_warmupBusy || !api().warmupEngine) return null;
    _warmupBusy = true;
    const prev = extractEngine(store().get("serverHealth"));
    store().set({ serverHealth: Object.assign({}, prev, { state: "warming" }) });
    updateTopbar();
    try {
      const payload = {};
      const model = store().get("selectedModel");
      const effort = store().get("selectedEffort");
      if (model) payload.model = model;
      if (effort) payload.effort = effort;
      const res = await api().warmupEngine(payload);
      const eng = extractEngine(res);
      store().set({ serverHealth: eng });
      updateTopbar();
      if (TCC.landing && typeof TCC.landing.handleWsEvent === "function") {
        try {
          TCC.landing.handleWsEvent({ type: "server_health", data: eng });
        } catch (_) {
          /* ignore */
        }
      }
      const st = String(eng.state || "").toLowerCase();
      toast(
        st === "ready"
          ? "AI engine warm session is ready for fast replies"
          : "AI engine warm-up started",
        "success"
      );
      return res;
    } catch (err) {
      store().set({ serverHealth: prev });
      updateTopbar();
      toast(`Engine warm-up failed: ${err && err.message ? err.message : err}`, "error");
      return null;
    } finally {
      _warmupBusy = false;
    }
  }

  /* ---- Topbar & Worker / Quota Indicators ---- */
  function updateTopbar() {
    const route = store().get("route") || "chat";
    const meta = ROUTE_META[route] || ROUTE_META.chat;
    const titleEl = document.getElementById("topbar-title");
    const subEl = document.getElementById("topbar-subtitle");
    const engineChip = document.getElementById("topbar-engine-chip");
    const quotaChip = document.getElementById("topbar-quota-chip");
    const workerChip = document.getElementById("topbar-worker-chip");
    const sidebarWorkerPill = document.getElementById("sidebar-worker-pill");

    if (titleEl) {
      if (route === "chat") {
        const convId = store().get("activeConversationId");
        const conv = (store().get("conversations") || []).find((c) => c.id === convId);
        titleEl.textContent = conv && conv.title ? conv.title : "New Conversation";
      } else {
        titleEl.textContent = meta.title;
      }
    }
    if (subEl) {
      subEl.textContent = meta.subtitle;
    }

    if (engineChip) {
      const eng = extractEngine(store().get("serverHealth"));
      const st = String(eng.state || "").toLowerCase();
      let engLabel = "Engine Idle";
      let engDot = "dot-muted";
      let isReady = false;
      let isWarming = false;
      if (st === "ready") {
        engLabel = "⚡ Fast Ready";
        engDot = "dot-success";
        isReady = true;
      } else if (st === "warming") {
        engLabel = "Warming…";
        engDot = "dot-warning dot-pulse";
        isWarming = true;
      }
      setPillContent(engineChip, engLabel, engDot);
      engineChip.classList.toggle("pill-active", isReady);
      engineChip.classList.toggle("pill-busy", isWarming);
      const tipParts = ["AI engine warm-session status — click to warm up"];
      if (eng.warm_model) tipParts.push(`Model: ${eng.warm_model}`);
      if (eng.warm_role) tipParts.push(`Role: ${eng.warm_role}`);
      if (Number.isFinite(Number(eng.avg_turn_seconds)) && Number(eng.avg_turn_seconds) > 0) {
        tipParts.push(`Avg turn: ${Number(eng.avg_turn_seconds).toFixed(1)}s`);
      }
      engineChip.title = tipParts.join(" · ");
    }

    const hwChip = document.getElementById("topbar-hw-chip");
    if (hwChip) {
      const hw = store().get("systemResources") || {};
      const r = hw.resources || hw;
      const ad = hw.adaptive || {};
      const cpu = Number(r.cpu_percent);
      const mem = Number(r.mem_percent);
      const pressure = String(r.pressure || "ok");
      const hwLabel = Number.isFinite(cpu) && Number.isFinite(mem)
        ? `CPU ${Math.round(cpu)}% · RAM ${Math.round(mem)}%${ad.throttled ? " · Guard" : ""}`
        : "CPU —";
      const hwDot = pressure === "high" ? "dot-danger" : pressure === "warn" ? "dot-warning" : "dot-success";
      setPillContent(hwChip, hwLabel, hwDot);
      hwChip.title = Number.isFinite(Number(r.mem_total_gb))
        ? `CPU ${cpu}% (${r.cpu_count || "?"} cores) · RAM ${r.mem_used_gb}/${r.mem_total_gb} GB · ${ad.reason || "Click for Adaptive Guard settings"}`
        : "Live host CPU & RAM monitor";
    }

    if (quotaChip) {
      const ts = store().get("tokenSummary") || {};
      const qs = ts.quota_summary || {};
      const gt = ts.grand_total || {};
      const kpis = store().get("kpis") || {};
      const pct = qs.avg_gemini_weekly_pct ?? kpis.avg_weekly_quota;
      const ws = store().get("wsConnected");
      const isStale = Boolean(qs.is_stale);
      const tokSuffix = gt.total_tokens > 0 && dom().formatTokens ? ` · ${dom().formatTokens(gt.total_tokens)} tok` : "";
      const label = pct !== undefined && pct !== null ? `Quota ${Number(pct).toFixed(0)}%${tokSuffix}` : "Quota —";
      const dotCls = !ws || isStale
        ? "dot-warning"
        : pct !== undefined && pct !== null && Number(pct) < 25
          ? "dot-danger"
          : "dot-success";
      setPillContent(quotaChip, ws ? label : `${label} · offline`, dotCls);
      quotaChip.title = isStale
        ? "Quota snapshot is stale — click to open Models & Usage and refresh"
        : "Live official quota & all-account measured tokens — click to open Models & Usage";
    }

    const worker = store().get("workerStatus") || {};
    const wq = store().get("workerQueue") || {};
    const qActiveJobs = Array.isArray(wq.active_jobs) && wq.active_jobs.length
      ? wq.active_jobs
      : wq.active
        ? [wq.active]
        : [];
    const qRunningCount = Math.max(qActiveJobs.length, Number(wq.running_count || 0));
    const qMaxConc = Number(wq.max_concurrent || (store().get("settings") || {}).max_concurrent_workers || 1);
    const qQueued = Number(wq.queued_count || 0);
    const activeSubs = (store().get("activeSubagents") || []).filter((s) =>
      ["running", "active", "busy", "in_progress"].includes(String(s.status || "").toLowerCase())
    );
    const workerBusy = Boolean(worker.busy) || qRunningCount > 0 || qQueued > 0 || activeSubs.length > 0;
    const workerLabel = qRunningCount > 1
      ? `${qRunningCount}/${qMaxConc} running${qQueued > 0 ? ` · ${qQueued} queued` : ""}`
      : qActiveJobs.length === 1
        ? `${qActiveJobs[0].role} running${qQueued > 0 ? ` · ${qQueued} queued` : ""}`
        : worker.busy
          ? `Busy: ${worker.role || "worker"}`
          : qQueued > 0
            ? `${qQueued} queued`
            : activeSubs.length > 0
              ? `${activeSubs.length} subagent${activeSubs.length === 1 ? "" : "s"}`
              : qMaxConc > 1
                ? `Idle · ${qMaxConc}x`
                : "Idle";

    if (workerChip) {
      setPillContent(workerChip, workerLabel, workerBusy ? "dot-warning" : "dot-success");
      workerChip.classList.toggle("is-busy", workerBusy);
      workerChip.title = "Open live Subagents / Tasks pane";
    }
    if (sidebarWorkerPill) {
      setPillContent(sidebarWorkerPill, workerLabel, workerBusy ? "dot-warning" : "dot-success");
      sidebarWorkerPill.classList.toggle("is-busy", workerBusy);
    }
  }

  /* ---- Inline Modals (Rename / Delete) ---- */
  function openPromptModal(opts) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);
    const close = () => clearNode(root);

    const input = mk("input", {
      type: "text",
      class: "v-input",
      value: opts.defaultValue || "",
      placeholder: opts.placeholder || "",
    });

    const onKey = (e) => {
      if (e.key === "Escape") {
        document.removeEventListener("keydown", onKey);
        close();
      }
    };
    document.addEventListener("keydown", onKey);

    const submit = async () => {
      const val = input.value.trim();
      if (!val) return;
      document.removeEventListener("keydown", onKey);
      close();
      if (opts.onConfirm) await opts.onConfirm(val);
    };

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
            mk("h3", { class: "tcc-modal-title", text: opts.title || "Rename" }),
            mk("button", { type: "button", class: "v-btn v-btn-xs v-btn-ghost", onClick: close }, [icon("close", 13)]),
          ]),
          mk("div", { class: "tcc-modal-body" }, [input]),
          mk("div", { class: "tcc-modal-footer" }, [
            mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: close }, ["Cancel"]),
            mk("button", { type: "button", class: "v-btn v-btn-primary v-btn-sm", onClick: submit }, [opts.confirmLabel || "Save"]),
          ]),
        ]),
      ]
    );
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submit();
      }
    });
    root.appendChild(backdrop);
    window.setTimeout(() => {
      input.focus();
      input.select();
    }, 20);
  }

  function openDeleteModal(conv) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);
    const close = () => clearNode(root);
    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop) close();
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog", role: "dialog", "aria-modal": "true" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: "Delete conversation?" }),
            mk("button", { type: "button", class: "v-btn v-btn-xs v-btn-ghost", onClick: close }, [icon("close", 13)]),
          ]),
          mk("div", { class: "tcc-modal-body" }, [
            mk("div", { text: `Permanently delete "${conv.title || "Untitled"}" and all of its messages?` }),
          ]),
          mk("div", { class: "tcc-modal-footer" }, [
            mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: close }, ["Cancel"]),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-danger v-btn-sm",
                onClick: async () => {
                  close();
                  try {
                    await api().deleteConversation(conv.id);
                    const next = (store().get("conversations") || []).filter((c) => c.id !== conv.id);
                    store().set({ conversations: next });
                    if (store().get("activeConversationId") === conv.id) {
                      if (next.length) await openConversation(next[0].id);
                      else startNewDraft();
                    }
                    renderSidebarHistory();
                    toast("Conversation deleted", "success");
                  } catch (err) {
                    toast(`Delete failed: ${err.message || err}`, "error");
                  }
                },
              },
              ["Delete"]
            ),
          ]),
        ]),
      ]
    );
    root.appendChild(backdrop);
  }

  /* ---- Sidebar Squad Quick Filters ---- */
  function renderSidebarProjects() {
    const el = document.getElementById("sidebar-projects");
    if (!el) return;
    clearNode(el);

    const squads = [
      { id: "all", label: "All Squads" },
      { id: "Squad 1", label: "Squad 1 · Arch & Docs" },
      { id: "Squad 2", label: "Squad 2 · Engineering" },
      { id: "Squad 3", label: "Squad 3 · Media & QA" },
    ];
    el.appendChild(mk("div", { class: "history-group-label", text: "Squads" }));
    const list = mk("div", { class: "squad-filter-list" });
    squads.forEach((sq) => {
      list.appendChild(
        mk(
          "button",
          {
            type: "button",
            class: `squad-filter-btn${_squadFilter === sq.id ? " active" : ""}`,
            onClick: () => {
              _squadFilter = sq.id;
              renderSidebarProjects();
              renderSidebarHistory();
            },
          },
          [mk("span", { text: sq.label })]
        )
      );
    });
    el.appendChild(list);
  }

  /* ---- Sidebar Date-Grouped Conversation History ---- */
  function bucketLabel(epoch) {
    const ms = Number(epoch || 0) < 1e12 ? Number(epoch || 0) * 1000 : Number(epoch || 0);
    if (!ms) return "Earlier";
    const now = new Date();
    const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const startYesterday = startToday - 86_400_000;
    if (ms >= startToday) return "Today";
    if (ms >= startYesterday) return "Yesterday";
    return "Earlier";
  }

  function renderSidebarHistory() {
    const el = document.getElementById("sidebar-history");
    if (!el) return;
    clearNode(el);

    const convs = (store().get("conversations") || []).slice();
    const activeId = store().get("activeConversationId");
    const q = _searchQuery.trim().toLowerCase();

    const filtered = convs.filter((c) => {
      if (c.archived) return false;
      if (_squadFilter !== "all") {
        const proj = `${c.project || ""} ${c.role || ""}`.toLowerCase();
        if (!proj.includes(_squadFilter.toLowerCase())) return false;
      }
      if (q) {
        const hay = `${c.title || ""} ${c.project || ""} ${c.role || ""} ${c.model || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      if (Boolean(a.pinned) !== Boolean(b.pinned)) return a.pinned ? -1 : 1;
      return Number(b.updated_at || b.created_at || 0) - Number(a.updated_at || a.created_at || 0);
    });

    if (!filtered.length) {
      el.appendChild(
        mk("div", {
          style: "padding:12px 10px;font-size:12px;color:var(--text-muted);",
          text: q ? "No matching conversations." : "No conversations yet.",
        })
      );
      return;
    }

    const groups = { Pinned: [], Today: [], Yesterday: [], Earlier: [] };
    filtered.forEach((c) => {
      if (c.pinned) groups.Pinned.push(c);
      else groups[bucketLabel(c.updated_at || c.created_at)].push(c);
    });

    ["Pinned", "Today", "Yesterday", "Earlier"].forEach((gName) => {
      const items = groups[gName];
      if (!items.length) return;
      const gWrap = mk("div", { class: "history-group" }, [
        mk("div", { class: "history-group-label", text: gName }),
      ]);
      items.forEach((c) => {
        const row = mk(
          "div",
          {
            class: `history-item${c.id === activeId ? " active" : ""}${c.pinned ? " is-pinned" : ""}`,
            onClick: () => openConversation(c.id),
          },
          [
            mk("div", { class: "history-item-body" }, [
              mk("span", { class: "history-item-title", text: c.title || "Untitled conversation" }),
              mk("span", {
                class: "history-item-meta",
                text: `${c.project || c.role || "Workspace"} · ${fmtRel(c.updated_at || c.created_at)}`,
              }),
            ]),
            mk("div", { class: "history-item-actions" }, [
              mk(
                "button",
                {
                  type: "button",
                  class: "history-item-btn",
                  title: c.pinned ? "Unpin" : "Pin",
                  "aria-label": c.pinned ? "Unpin" : "Pin",
                  onClick: async (e) => {
                    e.stopPropagation();
                    try {
                      await api().updateConversation(c.id, { pinned: !c.pinned });
                      const next = (store().get("conversations") || []).map((x) =>
                        x.id === c.id ? Object.assign({}, x, { pinned: !c.pinned }) : x
                      );
                      store().set({ conversations: next });
                      renderSidebarHistory();
                    } catch (err) {
                      toast(`Pin failed: ${err.message || err}`, "error");
                    }
                  },
                },
                [icon("pin", 12)]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: "history-item-btn",
                  title: "Rename",
                  "aria-label": "Rename",
                  onClick: (e) => {
                    e.stopPropagation();
                    openPromptModal({
                      title: "Rename conversation",
                      defaultValue: c.title || "",
                      confirmLabel: "Rename",
                      onConfirm: async (newTitle) => {
                        try {
                          await api().updateConversation(c.id, { title: newTitle });
                          const next = (store().get("conversations") || []).map((x) =>
                            x.id === c.id ? Object.assign({}, x, { title: newTitle }) : x
                          );
                          store().set({ conversations: next });
                          renderSidebarHistory();
                          updateTopbar();
                        } catch (err) {
                          toast(`Rename failed: ${err.message || err}`, "error");
                        }
                      },
                    });
                  },
                },
                [icon("edit", 12)]
              ),
              mk(
                "button",
                {
                  type: "button",
                  class: "history-item-btn is-danger",
                  title: "Delete",
                  "aria-label": "Delete",
                  onClick: (e) => {
                    e.stopPropagation();
                    openDeleteModal(c);
                  },
                },
                [icon("trash", 12)]
              ),
            ]),
          ]
        );
        gWrap.appendChild(row);
      });
      el.appendChild(gWrap);
    });
  }

  /* ---- Core Navigation & Route API ---- */
  function startNewDraft() {
    store().set({ activeConversationId: null, messages: [] });
    navigate("chat");
    if (TCC.chat && typeof TCC.chat.newConversationDraft === "function") {
      try {
        TCC.chat.newConversationDraft();
      } catch (_) {
        /* ignore */
      }
    }
    if (TCC.chat && typeof TCC.chat.focusComposer === "function") {
      try {
        TCC.chat.focusComposer();
      } catch (_) {
        /* ignore */
      }
    }
    renderSidebarHistory();
    updateTopbar();
    if (TCC.aux && store().get("auxTab") === "files") TCC.aux.render("files");
  }

  async function openConversation(id) {
    if (!id) {
      startNewDraft();
      return;
    }
    navigate("chat");
    try {
      const res = await api().getConversation(id);
      const conv = res.conversation || res;
      const messages = res.messages || [];
      store().set({ activeConversationId: id, messages });
      if (TCC.chat && typeof TCC.chat.renderConversation === "function") {
        TCC.chat.renderConversation(conv, messages);
      }
      renderSidebarHistory();
      updateTopbar();
      if (TCC.aux && store().get("auxTab") === "files") TCC.aux.render("files");
    } catch (err) {
      toast(`Failed to load conversation: ${err.message || err}`, "error");
    }
  }

  async function navigate(route, opts) {
    const target = VALID_ROUTES.includes(route) ? route : "chat";
    store().set({ route: target });

    VALID_ROUTES.forEach((r) => {
      const view = document.getElementById(`view-${r}`);
      if (view) view.classList.toggle("active", r === target);
    });

    document.querySelectorAll(".sidebar-nav [data-route], [data-route].nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-route") === target);
    });

    if (target === "landing") {
      if (TCC.landing && typeof TCC.landing.renderLanding === "function") {
        TCC.landing.renderLanding(opts || null);
      }
    } else if (target === "login") {
      if (TCC.landing && typeof TCC.landing.renderChromeLogin === "function") {
        TCC.landing.renderChromeLogin(opts || null);
      }
    } else if (target === "team") {
      try {
        if (api().getTeamMessages) {
          const ch = store().get("teamChannel") || "all";
          const res = await api().getTeamMessages({ channel: ch, limit: 150 });
          const msgs = Array.isArray(res) ? res : res.messages || [];
          store().set({ teamMessages: msgs });
        }
      } catch (_) {
        /* ignore */
      }
      if (TCC.chat && typeof TCC.chat.renderTeamView === "function") {
        TCC.chat.renderTeamView(
          store().get("teamMessages") || [],
          store().get("channels") || [],
          store().get("teamChannel") || "all"
        );
      }
    } else if (target === "models" && TCC.settings && TCC.settings.renderModels) {
      TCC.settings.renderModels(opts || null);
    } else if (target === "accounts" && TCC.settings && TCC.settings.renderAccounts) {
      TCC.settings.renderAccounts(opts || null);
    } else if (target === "profile" && TCC.portal && TCC.portal.renderProfile) {
      TCC.portal.renderProfile();
    } else if (target === "remote" && TCC.portal && TCC.portal.renderRemote) {
      TCC.portal.renderRemote();
    } else if (target === "doctor" && TCC.doctor && TCC.doctor.render) {
      TCC.doctor.render(false);
    } else if (target === "settings" && TCC.settings && TCC.settings.renderSettings) {
      const tab = opts ? opts.settingsTab || opts.tab : undefined;
      TCC.settings.renderSettings(null, tab);
    }

    updateTopbar();
  }

  function toggleAux(tab) {
    const currentOpen = Boolean(store().get("auxOpen"));
    const currentTab = store().get("auxTab") || "subagents";
    let nextOpen = currentOpen;
    let nextTab = currentTab;

    if (tab) {
      if (currentOpen && currentTab === tab) {
        nextOpen = false;
      } else {
        nextOpen = true;
        nextTab = tab;
      }
    } else {
      nextOpen = !currentOpen;
    }

    store().set({ auxOpen: nextOpen, auxTab: nextTab });
    lsSet("tcc_aux_open", nextOpen ? "1" : "0");
    lsSet("tcc_aux_tab", nextTab);

    document.querySelectorAll("[data-aux-tab]").forEach((btn) => {
      const isActive = btn.getAttribute("data-aux-tab") === nextTab;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    applyLayoutState();
    if (nextOpen && TCC.aux && TCC.aux.render) TCC.aux.render(nextTab);
  }

  function toggleTheme() {
    const current = store().get("theme") || "dark";
    const next = current === "dark" ? "light" : "dark";
    applyVisualPrefs(next, store().get("chatWidth") || 820, store().get("fontSize") || "medium");
    if (api().saveSettings) {
      api().saveSettings({ theme: next }).catch(() => {});
    }
    if (store().get("route") === "settings" && TCC.settings && TCC.settings.renderSettings) {
      TCC.settings.renderSettings(null);
    }
  }

  /* ---- Auxiliary Pane Resizer ---- */
  function wireAuxResizer() {
    const resizer = document.getElementById("tcc-aux-resizer");
    const aux = document.getElementById("tcc-aux");
    if (!resizer || !aux) return;

    let dragging = false;
    let startX = 0;
    let startW = _auxWidth;

    const onMove = (e) => {
      if (!dragging) return;
      const dx = startX - e.clientX;
      const clamped = Math.max(280, Math.min(560, startW + dx));
      _auxWidth = clamped;
      aux.style.width = `${clamped}px`;
    };
    const onUp = () => {
      if (!dragging) return;
      dragging = false;
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      lsSet("tcc_aux_width", _auxWidth);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };

    resizer.addEventListener("mousedown", (e) => {
      if (!store().get("auxOpen")) return;
      dragging = true;
      startX = e.clientX;
      startW = aux.getBoundingClientRect().width || _auxWidth;
      document.body.style.userSelect = "none";
      document.body.style.cursor = "col-resize";
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });
  }

  /* ---- WebSocket Event Fanout ---- */
  function upsertConversationSummary(convId, patch) {
    if (!convId) return;
    const convs = (store().get("conversations") || []).slice();
    const idx = convs.findIndex((c) => c.id === convId);
    if (idx >= 0) {
      convs[idx] = Object.assign({}, convs[idx], patch, { updated_at: patch.updated_at || Date.now() / 1000 });
      store().set({ conversations: convs });
      renderSidebarHistory();
    } else if (api().listConversations) {
      api()
        .listConversations()
        .then((res) => {
          const list = Array.isArray(res) ? res : res.conversations || [];
          store().set({ conversations: list });
          renderSidebarHistory();
          updateTopbar();
        })
        .catch(() => {});
    }
  }

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    const d = evt.data || {};

    switch (evt.type) {
      case "ws_open":
        store().set({ wsConnected: true });
        updateTopbar();
        return;
      case "ws_close":
        store().set({ wsConnected: false });
        updateTopbar();
        return;
      case "snapshot":
        store().set({
          wsConnected: true,
          workerStatus: d.worker_status || store().get("workerStatus"),
          workerQueue: d.worker_queue || store().get("workerQueue"),
          activeSubagents: d.active_subagents || store().get("activeSubagents"),
          tokenSummary: d.token_summary || store().get("tokenSummary"),
          systemResources: d.system_resources || store().get("systemResources"),
          serverHealth: d.engine || d.server_health ? extractEngine(d.engine || d.server_health) : store().get("serverHealth"),
          auth: d.auth || store().get("auth"),
          safetyBan: d.safety_ban || null,
          remoteStatus: d.remote || store().get("remoteStatus"),
        });
        if (TCC.portal && TCC.portal.syncAuthGate) TCC.portal.syncAuthGate();
        break;
      case "auth_updated":
        store().set({ auth: d });
        break;
      case "safety_violation":
        if (d && (d.ban_until || d.permanent)) {
          store().set({ safetyBan: d });
        }
        if (TCC.chat && TCC.chat.handleWsEvent) TCC.chat.handleWsEvent("safety_violation", d);
        if (d && (d.reason_ar || d.reason_en)) {
          toast(String(d.reason_ar || d.reason_en), "error");
        }
        break;
      case "remote_status":
        store().set({ remoteStatus: d });
        break;
      case "system_resources":
        store().set({ systemResources: d });
        break;
      case "notification": {
        const title = String(d.title || "NenKore");
        const body = String(d.body || "");
        const kind = d.kind || "info";
        toast(body ? `${title}: ${body}` : title, kind);
        const curS = store().get("settings") || {};
        if (curS.sound_notifications && dom().playChime) {
          dom().playChime(kind);
        }
        if (
          curS.desktop_notifications !== false &&
          document.hidden &&
          typeof Notification !== "undefined" &&
          Notification.permission === "granted"
        ) {
          try {
            new Notification(title, { body });
          } catch (_) {
            /* ignore */
          }
        }
        break;
      }
      case "worker_queue_update":
        store().set({ workerQueue: d });
        break;
      case "server_health":
        store().set({ serverHealth: extractEngine(d) });
        break;
      case "refresh_progress": {
        const progPatch = {};
        if (Array.isArray(d.accounts)) progPatch.accounts = d.accounts;
        if (d.kpis && typeof d.kpis === "object") progPatch.kpis = d.kpis;
        if (d.token_summary && typeof d.token_summary === "object") progPatch.tokenSummary = d.token_summary;
        if (Object.keys(progPatch).length) store().set(progPatch);
        break;
      }
      case "refresh_done":
      case "login_done": {
        const acctPatch = {};
        if (Array.isArray(d.accounts)) acctPatch.accounts = d.accounts;
        if (d.kpis && typeof d.kpis === "object") acctPatch.kpis = d.kpis;
        if (d.token_summary && typeof d.token_summary === "object") acctPatch.tokenSummary = d.token_summary;
        if (Array.isArray(d.chrome_profiles)) acctPatch.chromeProfiles = d.chrome_profiles;
        if (Array.isArray(d.unlinked_chrome)) acctPatch.unlinkedChrome = d.unlinked_chrome;
        if (Object.keys(acctPatch).length) store().set(acctPatch);
        break;
      }
      case "worker_status":
        store().set({ workerStatus: d });
        break;
      case "subagent_update": {
        const list = (store().get("activeSubagents") || []).slice();
        const idx = list.findIndex((s) => s.id === d.id);
        if (idx >= 0) list[idx] = Object.assign({}, list[idx], d);
        else list.unshift(d);
        store().set({ activeSubagents: list });
        break;
      }
      case "token_update":
        if (d.summary) store().set({ tokenSummary: d.summary });
        break;
      case "team_message": {
        const msg = d.message || d;
        const msgs = (store().get("teamMessages") || []).slice();
        if (!msg.id || !msgs.some((m) => m.id === msg.id)) {
          msgs.push(msg);
          store().set({ teamMessages: msgs.slice(-250) });
        }
        break;
      }
      case "chat_message": {
        const cid = d.conversation_id;
        const msg = d.message;
        if (cid && msg && cid === store().get("activeConversationId")) {
          const cur = (store().get("messages") || []).slice();
          if (!msg.id || !cur.some((m) => m.id === msg.id)) {
            cur.push(msg);
            store().set({ messages: cur });
          }
        }
        upsertConversationSummary(cid, {});
        break;
      }
      case "turn_complete": {
        const cid = d.conversation_id;
        if (d.message && cid === store().get("activeConversationId")) {
          const cur = (store().get("messages") || []).slice();
          const idx = cur.findIndex((m) => m.id === d.message.id);
          if (idx >= 0) cur[idx] = d.message;
          else cur.push(d.message);
          store().set({ messages: cur, streamingTurnId: null });
        }
        if (cid && api().listConversations) {
          api()
            .listConversations()
            .then((res) => {
              const list = Array.isArray(res) ? res : res.conversations || [];
              store().set({ conversations: list });
              renderSidebarHistory();
              updateTopbar();
            })
            .catch(() => {});
        }
        break;
      }
      case "settings_updated":
        if (d.settings || d.theme || d.chat_width || d.font_size || d.show_landing !== undefined) {
          const next = Object.assign({}, store().get("settings") || {}, d.settings || d);
          const settingsPatch = { settings: next };
          if (next.show_landing !== undefined) {
            settingsPatch.showLanding = Boolean(next.show_landing);
            lsSet("tcc_show_landing", settingsPatch.showLanding ? "1" : "0");
          }
          store().set(settingsPatch);
          if (next.ui_lang && TCC.i18n && TCC.i18n.getLang() !== next.ui_lang) {
            TCC.i18n.setLang(next.ui_lang, { persist: false });
          }
          if (next.theme || next.chat_width || next.font_size) {
            applyVisualPrefs(
              next.theme || store().get("theme"),
              next.chat_width || store().get("chatWidth"),
              next.font_size || store().get("fontSize")
            );
          }
        }
        break;
      case "toast":
        if (d.message) toast(d.message, d.kind || "info");
        break;
      default:
        break;
    }

    // Fan out to feature modules safely
    if (TCC.chat && typeof TCC.chat.handleWsEvent === "function") {
      try {
        TCC.chat.handleWsEvent(evt);
      } catch (_) {
        /* ignore */
      }
    }
    if (TCC.settings && typeof TCC.settings.handleWsEvent === "function") {
      try {
        TCC.settings.handleWsEvent(evt);
      } catch (_) {
        /* ignore */
      }
    }
    if (TCC.aux && typeof TCC.aux.handleWsEvent === "function") {
      try {
        TCC.aux.handleWsEvent(evt);
      } catch (_) {
        /* ignore */
      }
    }
    if (TCC.landing && typeof TCC.landing.handleWsEvent === "function") {
      try {
        TCC.landing.handleWsEvent(evt);
      } catch (_) {
        /* ignore */
      }
    }
    if (TCC.portal && typeof TCC.portal.handleWsEvent === "function") {
      try {
        TCC.portal.handleWsEvent(evt);
      } catch (_) {
        /* ignore */
      }
    }
    updateTopbar();
  }

  /* ---- Wire DOM Controls & Keyboard Shortcuts ---- */
  function wireControls() {
    const newBtn = document.getElementById("btn-new-chat");
    if (newBtn) newBtn.addEventListener("click", () => startNewDraft());

    const searchInput = document.getElementById("sidebar-search-input");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        _searchQuery = e.target.value || "";
        renderSidebarHistory();
      });
      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && _searchQuery) {
          _searchQuery = "";
          searchInput.value = "";
          renderSidebarHistory();
        } else if (e.key === "Enter") {
          e.preventDefault();
          openGlobalSearch(searchInput.value || "");
        }
      });
    }

    document.querySelectorAll("[data-route]").forEach((btn) => {
      btn.addEventListener("click", () => {
        navigate(btn.getAttribute("data-route"));
      });
    });

    const sidebarSettingsBtn = document.getElementById("btn-sidebar-settings");
    if (sidebarSettingsBtn && !sidebarSettingsBtn.hasAttribute("data-route")) {
      sidebarSettingsBtn.addEventListener("click", () => navigate("settings"));
    }

    const collapseBtn =
      document.getElementById("btn-collapse-sidebar") ||
      document.querySelector(".sidebar-collapse-btn");
    if (collapseBtn) {
      collapseBtn.addEventListener("click", () => {
        store().set({ sidebarOpen: false });
        lsSet("tcc_sidebar_open", "0");
        applyLayoutState();
      });
    }

    const expandBtn = document.getElementById("btn-expand-sidebar");
    if (expandBtn) {
      expandBtn.addEventListener("click", () => {
        store().set({ sidebarOpen: true });
        lsSet("tcc_sidebar_open", "1");
        applyLayoutState();
      });
    }

    const themeBtn = document.getElementById("btn-theme-toggle");
    if (themeBtn) themeBtn.addEventListener("click", () => toggleTheme());

    const toggleAuxBtn = document.getElementById("btn-toggle-aux");
    if (toggleAuxBtn) toggleAuxBtn.addEventListener("click", () => toggleAux());

    const closeAuxBtn =
      document.getElementById("btn-close-aux") ||
      document.querySelector(".aux-close-btn");
    if (closeAuxBtn) {
      closeAuxBtn.addEventListener("click", () => {
        store().set({ auxOpen: false });
        lsSet("tcc_aux_open", "0");
        applyLayoutState();
      });
    }

    document.querySelectorAll("[data-aux-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.getAttribute("data-aux-tab");
        store().set({ auxOpen: true, auxTab: tab });
        lsSet("tcc_aux_open", "1");
        lsSet("tcc_aux_tab", tab);
        document.querySelectorAll("[data-aux-tab]").forEach((b) => {
          const isActive = b.getAttribute("data-aux-tab") === tab;
          b.classList.toggle("active", isActive);
          b.setAttribute("aria-selected", isActive ? "true" : "false");
        });
        applyLayoutState();
        if (TCC.aux && TCC.aux.render) TCC.aux.render(tab);
      });
    });

    const hwChip = document.getElementById("topbar-hw-chip");
    if (hwChip) hwChip.addEventListener("click", () => navigate("settings"));

    const langBtn = document.getElementById("btn-lang-toggle");
    if (langBtn) {
      langBtn.addEventListener("click", () => {
        if (TCC.i18n && typeof TCC.i18n.toggleLang === "function") {
          TCC.i18n.toggleLang();
        }
      });
    }

    const profileChip = document.getElementById("topbar-profile-chip");
    if (profileChip) profileChip.addEventListener("click", () => navigate("profile"));

    const engineChip = document.getElementById("topbar-engine-chip");
    if (engineChip) engineChip.addEventListener("click", () => triggerWarmup());

    const quotaChip = document.getElementById("topbar-quota-chip");
    if (quotaChip) quotaChip.addEventListener("click", () => navigate("models"));

    const workerChip = document.getElementById("topbar-worker-chip");
    if (workerChip) workerChip.addEventListener("click", () => toggleAux("subagents"));

    const sidebarWorkerPill = document.getElementById("sidebar-worker-pill");
    if (sidebarWorkerPill) sidebarWorkerPill.addEventListener("click", () => toggleAux("tasks"));

    wireAuxResizer();

    document.addEventListener("keydown", (e) => {
      const mod = e.ctrlKey || e.metaKey;
      if (e.key === "Escape") {
        const modalRoot = document.getElementById("tcc-modal-root");
        if (modalRoot && modalRoot.firstChild) {
          clearNode(modalRoot);
        }
        return;
      }
      if (mod && !e.shiftKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openGlobalSearch(_searchQuery || "");
      } else if (mod && !e.shiftKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        startNewDraft();
      } else if (mod && e.shiftKey && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggleAux();
      } else if (mod && e.key === ",") {
        e.preventDefault();
        navigate("settings");
      }
    });
  }

  /* ---- Bootstrap ---- */
  async function refreshBootstrap() {
    if (!api().getBootstrap) return null;
    const data = await api().getBootstrap();
    const s = data.settings || {};
    const convs = Array.isArray(data.conversations) ? data.conversations : [];
    const modelsConf = data.models_conf || {};

    const showLanding = s.show_landing !== undefined ? Boolean(s.show_landing) : true;
    const engineHealth = extractEngine(data.engine || data.server_health || store().get("serverHealth"));

    store().set({
      settings: s,
      accounts: data.accounts || [],
      kpis: data.kpis || {},
      unlinkedChrome: data.unlinked_chrome || [],
      chromeProfiles: data.chrome_profiles || [],
      modelsConf,
      canonicalModels: data.canonical_models || undefined,
      efforts: data.efforts || undefined,
      effortHints: data.effort_hints || undefined,
      squads: data.squads || undefined,
      squadChannels: data.squad_channels || undefined,
      conversations: convs,
      activeSubagents: data.active_subagents || [],
      workerQueue: data.worker_queue || {},
      backgroundTasks: data.background_tasks || [],
      tokenSummary: data.token_summary || {},
      workerStatus: data.worker_status || {},
      bridgeStatus: data.bridge_status || {},
      channels: data.channels || [],
      mcpConfig: data.mcp_status || {},
      rules: data.rules_files || [],
      serverHealth: engineHealth,
      showLanding,
      selectedModel: s.default_ai_model || store().get("selectedModel") || "Gemini Hydrogen",
      selectedEffort: s.default_ai_effort || store().get("selectedEffort") || "High",
    });
    lsSet("tcc_show_landing", showLanding ? "1" : "0");

    applyVisualPrefs(
      s.theme || lsGet("tcc_theme", "dark"),
      s.chat_width || Number(lsGet("tcc_chat_width", 820)),
      s.font_size || lsGet("tcc_font_size", "medium")
    );

    if (TCC.chat && typeof TCC.chat.updateComposerModels === "function") {
      try {
        TCC.chat.updateComposerModels(
          data.canonical_models || [],
          store().get("selectedModel"),
          store().get("selectedEffort")
        );
      } catch (_) {
        /* ignore */
      }
    }

    renderSidebarProjects();
    renderSidebarHistory();
    updateTopbar();
    const curRoute = store().get("route");
    if (curRoute === "landing" && TCC.landing && typeof TCC.landing.renderLanding === "function") {
      try {
        TCC.landing.renderLanding();
      } catch (_) {
        /* ignore */
      }
    } else if (curRoute === "login" && TCC.landing && typeof TCC.landing.renderChromeLogin === "function") {
      try {
        TCC.landing.renderChromeLogin();
      } catch (_) {
        /* ignore */
      }
    } else if (curRoute === "models" && TCC.settings && typeof TCC.settings.renderModels === "function") {
      try {
        TCC.settings.renderModels();
      } catch (_) {
        /* ignore */
      }
    } else if (curRoute === "accounts" && TCC.settings && typeof TCC.settings.renderAccounts === "function") {
      try {
        TCC.settings.renderAccounts();
      } catch (_) {
        /* ignore */
      }
    } else if (curRoute === "settings" && TCC.settings && typeof TCC.settings.renderSettings === "function") {
      try {
        TCC.settings.renderSettings();
      } catch (_) {
        /* ignore */
      }
    }
    if (data.system_resources) store().set({ systemResources: data.system_resources });
    if (Array.isArray(data.playbooks)) store().set({ playbooks: data.playbooks });
    if (Array.isArray(data.automations)) store().set({ automations: data.automations });
    if (data.auth) store().set({ auth: data.auth });
    if (data.remote) store().set({ remoteStatus: data.remote });
    if (TCC.portal && typeof TCC.portal.syncAuthGate === "function") {
      try {
        TCC.portal.syncAuthGate();
      } catch (_) {
        /* ignore */
      }
    }
    if (curRoute === "profile" && TCC.portal && TCC.portal.renderProfile) TCC.portal.renderProfile();
    if (curRoute === "remote" && TCC.portal && TCC.portal.renderRemote) TCC.portal.renderRemote();
    if (s.ui_lang && TCC.i18n) {
      TCC.i18n.setLang(s.ui_lang, { persist: false });
    }
    if (TCC.aux && typeof TCC.aux.render === "function") {
      try {
        TCC.aux.render(store().get("auxTab") || "subagents");
      } catch (_) {
        /* ignore */
      }
    }
    return data;
  }

  async function boot() {
    ensureStore();

    // Restore instant visual prefs before network call
    _auxWidth = Math.max(280, Math.min(560, Number(lsGet("tcc_aux_width", 340)) || 340));
    const savedTheme = lsGet("tcc_theme", "dark");
    const savedWidth = Number(lsGet("tcc_chat_width", 820)) || 820;
    const savedFont = lsGet("tcc_font_size", "medium");
    const savedAuxOpen = false;
    const savedAuxTab = lsGet("tcc_aux_tab", "subagents");
    const savedSidebarOpen = lsGet("tcc_sidebar_open", "1") !== "0";

    const splashEl = document.getElementById("nk-boot-splash");
    const splashBar = document.getElementById("nk-boot-bar");
    const splashMsg = document.getElementById("nk-boot-msg");
    const splashSkip = document.getElementById("nk-boot-skip");
    const isArBoot = lsGet("tcc_lang", "ar") !== "en";
    const bootStartedAt = Date.now();
    const BOOT_MIN_MS = 1400;
    const BOOT_MAX_MS = 30000;
    let splashDismissed = false;

    const setSplashProgress = (pct, msgAr, msgEn) => {
      if (splashDismissed || !splashEl) return;
      if (splashBar) splashBar.style.width = Math.max(8, Math.min(100, pct)) + "%";
      if (splashMsg) splashMsg.textContent = isArBoot ? msgAr : msgEn;
    };

    const dismissSplash = (immediate) => {
      if (splashDismissed || !splashEl) return;
      splashDismissed = true;
      const elapsed = Date.now() - bootStartedAt;
      const wait = immediate ? 0 : Math.max(0, BOOT_MIN_MS - elapsed);
      setTimeout(() => {
        if (splashBar) splashBar.style.width = "100%";
        if (splashMsg) splashMsg.textContent = isArBoot ? "جاهز للعمل!" : "Ready!";
        setTimeout(() => {
          splashEl.classList.add("is-hidden");
          setTimeout(() => {
            splashEl.hidden = true;
          }, 360);
        }, immediate ? 0 : 220);
      }, wait);
    };

    if (splashSkip) {
      splashSkip.textContent = isArBoot ? "دخول فوري" : "Skip";
      splashSkip.onclick = () => dismissSplash(true);
    }
    setSplashProgress(18, "جاري تشغيل محرك NenKore…", "Starting NenKore engine…");
    const splashSafetyTimer = setTimeout(() => dismissSplash(true), BOOT_MAX_MS);

    applyVisualPrefs(savedTheme, savedWidth, savedFont);
    store().set({
      auxOpen: savedAuxOpen,
      auxTab: savedAuxTab,
      sidebarOpen: savedSidebarOpen,
    });

    document.querySelectorAll("[data-aux-tab]").forEach((b) => {
      const isActive = b.getAttribute("data-aux-tab") === savedAuxTab;
      b.classList.toggle("active", isActive);
      b.setAttribute("aria-selected", isActive ? "true" : "false");
    });
    applyLayoutState();
    wireControls();

    // Keep topbar chips live whenever any module updates health, quota, hw, or worker state
    if (typeof store().subscribe === "function") {
      const TOPBAR_KEYS = new Set(["serverHealth", "tokenSummary", "kpis", "workerStatus", "workerQueue", "activeSubagents", "wsConnected", "systemResources"]);
      store().subscribe((_st, changed) => {
        const keys = Array.isArray(changed) ? changed : Object.keys(changed || {});
        if (keys.some((k) => TOPBAR_KEYS.has(k))) {
          updateTopbar();
        }
      });
    }

    if (TCC.i18n) {
      TCC.i18n.applyDom(document.body);
      window.addEventListener("tcc:langchange", () => {
        updateTopbar();
        renderSidebarProjects();
        renderSidebarHistory();
        const r = store().get("route");
        if (r === "landing" && TCC.landing && TCC.landing.renderLanding) TCC.landing.renderLanding();
        if (r === "login" && TCC.landing && TCC.landing.renderChromeLogin) TCC.landing.renderChromeLogin();
        if (r === "settings" && TCC.settings && TCC.settings.renderSettings) TCC.settings.renderSettings();
        if (r === "models" && TCC.settings && TCC.settings.renderModels) TCC.settings.renderModels();
        if (r === "accounts" && TCC.settings && TCC.settings.renderAccounts) TCC.settings.renderAccounts();
        if (r === "profile" && TCC.portal && TCC.portal.renderProfile) TCC.portal.renderProfile();
        if (r === "remote" && TCC.portal && TCC.portal.renderRemote) TCC.portal.renderRemote();
        if (r === "doctor" && TCC.doctor && TCC.doctor.render) TCC.doctor.render(false);
        if (TCC.portal && TCC.portal.syncAuthGate) TCC.portal.syncAuthGate();
        if (TCC.aux && TCC.aux.render) TCC.aux.render(store().get("auxTab") || "subagents");
        TCC.i18n.applyDom(document.body);
      });
    }

    window.addEventListener("hashchange", () => {
      const r = getHashRoute();
      if (r && r !== store().get("route")) {
        navigate(r);
      }
    });

    // Initialize sibling modules defensively
    if (TCC.chat && typeof TCC.chat.init === "function") {
      try {
        TCC.chat.init(document.getElementById("view-chat"), document.getElementById("view-team"));
      } catch (err) {
        console.error("TCC.chat.init failed:", err);
      }
    }
    if (TCC.settings && typeof TCC.settings.init === "function") {
      try {
        TCC.settings.init({
          models: document.getElementById("view-models"),
          accounts: document.getElementById("view-accounts"),
          settings: document.getElementById("view-settings"),
        });
      } catch (err) {
        console.error("TCC.settings.init failed:", err);
      }
    }
    if (TCC.aux && typeof TCC.aux.init === "function") {
      try {
        TCC.aux.init(document.getElementById("aux-body"));
      } catch (err) {
        console.error("TCC.aux.init failed:", err);
      }
    }
    if (TCC.landing && typeof TCC.landing.init === "function") {
      try {
        TCC.landing.init({
          landing: document.getElementById("view-landing"),
          login: document.getElementById("view-login"),
        });
      } catch (err) {
        console.error("TCC.landing.init failed:", err);
      }
    }
    if (TCC.portal && typeof TCC.portal.init === "function") {
      try {
        TCC.portal.init({
          gate: document.getElementById("tcc-auth-gate"),
          profile: document.getElementById("view-profile"),
          remote: document.getElementById("view-remote"),
        });
      } catch (err) {
        console.error("TCC.portal.init failed:", err);
      }
    }
    if (TCC.doctor && typeof TCC.doctor.init === "function") {
      try {
        TCC.doctor.init(document.getElementById("view-doctor"));
      } catch (err) {
        console.error("TCC.doctor.init failed:", err);
      }
    }

    const hashRoute = getHashRoute();
    try {
      setSplashProgress(45, "جاري تحميل الحسابات والكوتا والمحادثات…", "Loading accounts, quotas & conversations…");
      const data = await refreshBootstrap();
      setSplashProgress(78, "جاري مزامنة السحابة وتجهيز مساحة العمل…", "Syncing cloud profile & workspace…");
      const convs = (data && data.conversations) || [];
      const s = (data && data.settings) || {};
      const shouldShowLanding = s.show_landing !== false;

      if (hashRoute && hashRoute !== "chat") {
        if (TCC.chat && typeof TCC.chat.newConversationDraft === "function") {
          try {
            TCC.chat.newConversationDraft();
          } catch (_) {
            /* ignore */
          }
        }
        await navigate(hashRoute);
      } else if (!hashRoute && shouldShowLanding && TCC.landing && typeof TCC.landing.renderLanding === "function") {
        if (TCC.chat && typeof TCC.chat.newConversationDraft === "function") {
          try {
            TCC.chat.newConversationDraft();
          } catch (_) {
            /* ignore */
          }
        }
        await navigate("landing");
      } else if (convs.length > 0) {
        const sorted = convs
          .slice()
          .sort((a, b) => Number(b.updated_at || b.created_at || 0) - Number(a.updated_at || a.created_at || 0));
        await openConversation(sorted[0].id);
      } else {
        startNewDraft();
      }
      setSplashProgress(94, "تجهيز الواجهة النهائية…", "Finalizing workspace…");
    } catch (err) {
      toast(`Bootstrap failed: ${err.message || err}`, "error");
      const fallbackLanding = lsGet("tcc_show_landing", "1") !== "0";
      if (!hashRoute && fallbackLanding && TCC.landing && typeof TCC.landing.renderLanding === "function") {
        await navigate("landing");
      } else {
        startNewDraft();
      }
    } finally {
      clearTimeout(splashSafetyTimer);
      dismissSplash(false);
    }

    if (TCC.aux && typeof TCC.aux.render === "function") {
      TCC.aux.render(store().get("auxTab") || "subagents");
    }

    if (api().connectWS) {
      try {
        api().connectWS(handleWsEvent);
      } catch (err) {
        console.error("WebSocket connect failed:", err);
      }
    }

    if (TCC.doctor && typeof TCC.doctor.checkOnStartup === "function") {
      setTimeout(() => {
        TCC.doctor.checkOnStartup();
      }, 1800);
    }
  }

  /* ---- Global Search Modal (Ctrl+K), Workspace Picker & Git Diff Modal ---- */
  function tr(key, fallback) {
    return TCC.i18n ? TCC.i18n.t(key, fallback) : fallback;
  }

  function openGlobalSearch(initialQuery) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);
    const close = () => clearNode(root);

    const resultsEl = mk("div", { class: "global-search-results" }, [
      mk("div", { class: "aux-empty", text: tr("search.empty", "Type to search across chats, messages, team feed & memories.") }),
    ]);

    let timer = null;
    const runSearch = async (q) => {
      const clean = (q || "").trim();
      clearNode(resultsEl);
      if (!clean) {
        resultsEl.appendChild(mk("div", { class: "aux-empty", text: tr("search.empty", "Type to search…") }));
        return;
      }
      resultsEl.appendChild(mk("div", { class: "aux-empty", text: "Searching…" }));
      try {
        const res = await api().globalSearch(clean);
        clearNode(resultsEl);
        const total =
          (res.conversations || []).length +
          (res.messages || []).length +
          (res.team || []).length +
          (res.memories || []).length;
        if (!total) {
          resultsEl.appendChild(mk("div", { class: "aux-empty", text: tr("search.no_results", "No matching results.") }));
          return;
        }
        const addGroup = (heading, items, onRender) => {
          if (!items || !items.length) return;
          resultsEl.appendChild(mk("div", { class: "search-group-title", text: `${heading} (${items.length})` }));
          items.forEach((it) => resultsEl.appendChild(onRender(it)));
        };
        addGroup("Conversations", res.conversations, (c) =>
          mk(
            "button",
            {
              type: "button",
              class: "search-hit-row",
              onClick: () => {
                close();
                openConversation(c.id);
              },
            },
            [
              mk("strong", { dir: "auto", text: c.title || "Untitled" }),
              mk("span", { class: "search-hit-sub", text: `${c.model || "auto"} · ${c.message_count || 0} msgs` }),
            ]
          )
        );
        addGroup("Messages", res.messages, (m) =>
          mk(
            "button",
            {
              type: "button",
              class: "search-hit-row",
              onClick: () => {
                close();
                openConversation(m.conversation_id);
              },
            },
            [
              mk("strong", { dir: "auto", text: `${m.conversation_title} (${m.role})` }),
              mk("span", { class: "search-hit-sub", dir: "auto", text: m.snippet || "" }),
            ]
          )
        );
        addGroup("Team Feed", res.team, (tm) =>
          mk(
            "button",
            {
              type: "button",
              class: "search-hit-row",
              onClick: () => {
                close();
                navigate("team");
              },
            },
            [
              mk("strong", { text: `${tm.sender} -> ${tm.recipient}` }),
              mk("span", { class: "search-hit-sub", dir: "auto", text: String(tm.content || "").slice(0, 160) }),
            ]
          )
        );
        addGroup("Worker Memories", res.memories, (mem) =>
          mk(
            "button",
            {
              type: "button",
              class: "search-hit-row",
              onClick: () => {
                close();
                toggleAux("subagents");
              },
            },
            [
              mk("strong", { text: `@${mem.role} (${mem.run_count} runs)` }),
              mk("span", { class: "search-hit-sub", dir: "auto", text: String(mem.summary || mem.working_dir || "").slice(0, 160) }),
            ]
          )
        );
      } catch (err) {
        clearNode(resultsEl);
        resultsEl.appendChild(mk("div", { class: "aux-empty", text: `Search failed: ${err.message || err}` }));
      }
    };

    const input = mk("input", {
      type: "search",
      class: "v-input",
      value: initialQuery || "",
      dir: "auto",
      placeholder: tr("search.placeholder", "Search conversations, messages, team feed & memories…"),
      onInput: (e) => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => runSearch(e.target.value), 180);
      },
    });

    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop) close();
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog tcc-modal-lg", role: "dialog", "aria-modal": "true" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: tr("search.title", "Global Search") }),
            mk("button", { type: "button", class: "v-btn v-btn-xs v-btn-ghost", onClick: close }, [icon("close", 13)]),
          ]),
          mk("div", { class: "tcc-modal-body" }, [input, resultsEl]),
        ]),
      ]
    );
    root.appendChild(backdrop);
    window.setTimeout(() => {
      input.focus();
      if (initialQuery) runSearch(initialQuery);
    }, 20);
  }

  function openWorkspacePicker(currentPath, onPick) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);
    const close = () => clearNode(root);

    let activePath = currentPath || "";
    const pathInput = mk("input", {
      type: "text",
      class: "v-input v-input-mono",
      value: activePath,
      placeholder: "/path/to/project",
    });
    const listEl = mk("div", { class: "workspace-dir-list" });
    const gitBadge = mk("span", { class: "v-pill", text: "" });

    const loadDir = async (targetPath) => {
      clearNode(listEl);
      listEl.appendChild(mk("div", { class: "aux-empty", text: "Loading directories…" }));
      try {
        const res = await api().browseWorkspaces(targetPath || "");
        activePath = res.path || targetPath || "";
        pathInput.value = activePath;
        gitBadge.textContent = res.is_git ? "Git Repo" : "Folder";
        gitBadge.className = res.is_git ? "v-pill v-pill-success" : "v-pill";
        clearNode(listEl);
        if (res.parent) {
          listEl.appendChild(
            mk(
              "button",
              {
                type: "button",
                class: "workspace-dir-row",
                onClick: () => loadDir(res.parent),
              },
              [mk("span", { text: "⬆ .. (Parent Directory)" })]
            )
          );
        }
        (res.entries || []).forEach((ent) => {
          listEl.appendChild(
            mk(
              "button",
              {
                type: "button",
                class: "workspace-dir-row",
                onClick: () => loadDir(ent.path),
              },
              [
                mk("span", { text: `📁 ${ent.name}` }),
                ent.is_git ? mk("span", { class: "v-pill v-pill-success", text: "git" }) : null,
              ]
            )
          );
        });
        if (!(res.entries || []).length) {
          listEl.appendChild(mk("div", { class: "aux-empty", text: "No subdirectories here." }));
        }
      } catch (err) {
        clearNode(listEl);
        listEl.appendChild(mk("div", { class: "aux-empty", text: `Cannot open folder: ${err.message || err}` }));
      }
    };

    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop) close();
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog tcc-modal-lg", role: "dialog", "aria-modal": "true" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: tr("workspace.title", "Select Project Workspace") }),
            gitBadge,
            mk("button", { type: "button", class: "v-btn v-btn-xs v-btn-ghost", onClick: close }, [icon("close", 13)]),
          ]),
          mk("div", { class: "tcc-modal-body" }, [
            mk("div", { style: "display:flex;gap:6px;margin-bottom:10px;" }, [
              pathInput,
              mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: () => loadDir(pathInput.value.trim()) }, ["Go"]),
            ]),
            listEl,
          ]),
          mk("div", { class: "tcc-modal-footer" }, [
            mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: close }, ["Cancel"]),
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-primary v-btn-sm",
                onClick: () => {
                  const chosen = pathInput.value.trim() || activePath;
                  close();
                  if (onPick && chosen) onPick(chosen);
                },
              },
              [tr("workspace.use_dir", "Use This Folder")]
            ),
          ]),
        ]),
      ]
    );
    root.appendChild(backdrop);
    loadDir(activePath);
  }

  function openDiffModal(jobId, role) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return;
    clearNode(root);
    const close = () => clearNode(root);

    const bodyEl = mk("div", { class: "tcc-modal-body" }, [
      mk("div", { class: "aux-empty", text: "Loading Git Worktree diff…" }),
    ]);
    const footerEl = mk("div", { class: "tcc-modal-footer" }, [
      mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: close }, ["Close"]),
    ]);

    const backdrop = mk(
      "div",
      {
        class: "tcc-modal-backdrop",
        onClick: (e) => {
          if (e.target === backdrop) close();
        },
      },
      [
        mk("div", { class: "tcc-modal-dialog tcc-modal-xl", role: "dialog", "aria-modal": "true" }, [
          mk("div", { class: "tcc-modal-header" }, [
            mk("h3", { class: "tcc-modal-title", text: `${tr("diff.title", "Git Worktree Diff")} · @${role || jobId}` }),
            mk("button", { type: "button", class: "v-btn v-btn-xs v-btn-ghost", onClick: close }, [icon("close", 13)]),
          ]),
          bodyEl,
          footerEl,
        ]),
      ]
    );
    root.appendChild(backdrop);

    api()
      .getWorkerDiff(jobId)
      .then((res) => {
        clearNode(bodyEl);
        const files = res.files_changed || [];
        bodyEl.appendChild(
          mk("div", { class: "diff-meta-strip" }, [
            mk("span", { class: "v-pill v-pill-accent", text: res.branch || "worktree" }),
            mk("span", { class: "v-pill", text: `${files.length} changed file(s)` }),
            res.truncated ? mk("span", { class: "v-pill v-pill-warning", text: "Truncated preview" }) : null,
          ])
        );
        if (files.length) {
          const flist = mk("div", { class: "diff-files-list" });
          files.slice(0, 30).forEach((f) => flist.appendChild(mk("span", { class: "family-chip", text: f })));
          bodyEl.appendChild(flist);
        }
        const pre = mk("pre", { class: "diff-viewer-pre", dir: "ltr" });
        const lines = String(res.diff || "").split("\n");
        if (!res.diff) {
          pre.textContent = "(No file changes detected in this worktree yet.)";
        } else {
          lines.forEach((ln) => {
            let cls = "diff-line";
            if (ln.startsWith("+") && !ln.startsWith("+++")) cls += " diff-line-add";
            else if (ln.startsWith("-") && !ln.startsWith("---")) cls += " diff-line-del";
            else if (ln.startsWith("@@") || ln.startsWith("diff --git")) cls += " diff-line-hunk";
            pre.appendChild(mk("span", { class: cls, text: ln }));
          });
        }
        bodyEl.appendChild(pre);

        clearNode(footerEl);
        footerEl.appendChild(mk("button", { type: "button", class: "v-btn v-btn-sm", onClick: close }, ["Close"]));
        footerEl.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-danger v-btn-sm",
              onClick: async () => {
                try {
                  await api().discardWorkerWorktree(jobId);
                  toast("Worktree discarded", "warning");
                  close();
                  if (TCC.aux && TCC.aux.render) TCC.aux.render("subagents");
                } catch (err) {
                  toast(`Discard failed: ${err.message || err}`, "error");
                }
              },
            },
            [tr("diff.discard", "Discard Worktree")]
          )
        );
        footerEl.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-primary v-btn-sm",
              onClick: async () => {
                try {
                  const mres = await api().mergeWorkerWorktree(jobId, true);
                  toast(`Merged ${mres.merged_branch} -> ${mres.target_branch}`, "success");
                  close();
                  if (TCC.aux && TCC.aux.render) TCC.aux.render("subagents");
                } catch (err) {
                  toast(`Merge failed: ${err.message || err}`, "error");
                }
              },
            },
            [tr("diff.merge", "Merge to Branch")]
          )
        );
      })
      .catch((err) => {
        clearNode(bodyEl);
        bodyEl.appendChild(mk("div", { class: "aux-empty", text: `Failed to load diff: ${err.message || err}` }));
      });
  }

  TCC.app = {
    navigate,
    openConversation,
    startNewDraft,
    toggleAux,
    toggleTheme,
    refreshBootstrap,
    warmupEngine: triggerWarmup,
    openGlobalSearch,
    openWorkspacePicker,
    openDiffModal,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
