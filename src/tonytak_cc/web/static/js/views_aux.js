/* tonytak Control Center — Right Auxiliary Pane (5 live tabs)
 * Exposed API: window.TCC.aux = { init, render, handleWsEvent }
 * Strict XSS safety: DOM APIs + textContent + createElementNS only.
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TCC = (window.TCC = window.TCC || {});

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

  let _container = null;
  let _activeTab = "subagents";
  let _elapsedTimer = null;
  let _tasksLoadedOnce = false;
  let _teamLoadedOnce = false;
  let _teamDraft = "";
  let _queueRole = "architect";
  let _queueTaskDraft = "";
  let _queueResumeMem = true;
  let _queueUseWorktree = false;
  let _showAuxPlaybooks = false;
  let _auxPlaybookTopic = "";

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
    if (dom().el) {
      return dom().el(tag, attrs, children);
    }
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === undefined || v === null || v === false) return;
        if (k === "class" || k === "className") {
          node.className = String(v);
        } else if (k === "text") {
          node.textContent = String(v);
        } else if (k.startsWith("on") && typeof v === "function") {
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
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => el.setAttribute(k, String(attrs[k])));
    }
    return el;
  }

  function createIcon(name, size) {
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
    const paths = {
      stop: [["rect", { x: 6, y: 6, width: 12, height: 12, rx: 2 }]],
      refresh: [
        ["path", { d: "M21 12a9 9 0 1 1-2.64-6.36" }],
        ["polyline", { points: "21 3 21 9 15 9" }],
      ],
      external: [
        ["path", { d: "M15 3h6v6" }],
        ["path", { d: "M10 14 21 3" }],
        ["path", { d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" }],
      ],
      file: [
        ["path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" }],
        ["polyline", { points: "14 2 14 8 20 8" }],
      ],
      send: [
        ["line", { x1: 22, y1: 2, x2: 11, y2: 13 }],
        ["polygon", { points: "22 2 15 22 11 13 2 9 22 2" }],
      ],
      check: [["polyline", { points: "20 6 9 17 4 12" }]],
      dot: [["circle", { cx: 12, cy: 12, r: 4 }]],
    };
    const spec = paths[name] || paths.dot;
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

  function fmtDuration(sec) {
    if (dom().formatDuration) return dom().formatDuration(sec);
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m > 0 ? `${m}m ${r}s` : `${r}s`;
  }

  function fmtRel(val) {
    if (dom().formatRelativeTime) return dom().formatRelativeTime(val);
    if (!val) return "";
    const ms = typeof val === "number" ? (val < 1e12 ? val * 1000 : val) : Date.parse(val);
    if (!ms || Number.isNaN(ms)) return "";
    const diff = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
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

  function statusPillClass(status) {
    const s = String(status || "").toLowerCase();
    if (s === "running" || s === "active" || s === "busy" || s === "in_progress") return "v-pill v-pill-accent";
    if (s === "completed" || s === "done" || s === "ok" || s === "success") return "v-pill v-pill-success";
    if (s === "failed" || s === "error") return "v-pill v-pill-danger";
    if (s === "cancelled" || s === "stopped" || s === "warning") return "v-pill v-pill-warning";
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

  function parsePctSlot(rawSlot) {
    if (!rawSlot || typeof rawSlot !== "object") return { available: false, pct: null, reset: "" };
    if (typeof rawSlot.percent === "number" && rawSlot.available !== false) {
      return { available: true, pct: Math.max(0, Math.min(100, rawSlot.percent)), reset: rawSlot.reset || "" };
    }
    const rawVal = rawSlot.pct !== undefined && rawSlot.pct !== null ? rawSlot.pct : (rawSlot.text ?? "");
    const txt = String(rawVal);
    const m = txt.match(/(\d+)/);
    if (!m || txt.toLowerCase() === "disabled") {
      return { available: false, pct: null, reset: rawSlot.reset || "" };
    }
    return { available: true, pct: Math.max(0, Math.min(100, Number(m[1]))), reset: rawSlot.reset || "" };
  }

  function buildRingSvg(pct, size, stroke) {
    const r = (size - stroke) / 2;
    const c = 2 * Math.PI * r;
    const clamped = pct === null || pct === undefined ? 0 : Math.max(0, Math.min(100, Number(pct)));
    const offset = c - (clamped / 100) * c;
    const svg = svgEl("svg", {
      width: size,
      height: size,
      viewBox: `0 0 ${size} ${size}`,
      class: "quota-ring-svg",
      "aria-hidden": "true",
    });
    svg.appendChild(
      svgEl("circle", {
        cx: size / 2,
        cy: size / 2,
        r,
        fill: "none",
        stroke: "var(--bg-hover)",
        "stroke-width": stroke,
      })
    );
    svg.appendChild(
      svgEl("circle", {
        cx: size / 2,
        cy: size / 2,
        r,
        fill: "none",
        stroke: quotaColor(pct),
        "stroke-width": stroke,
        "stroke-dasharray": `${c.toFixed(2)} ${c.toFixed(2)}`,
        "stroke-dashoffset": offset.toFixed(2),
        "stroke-linecap": "round",
        transform: `rotate(-90 ${size / 2} ${size / 2})`,
      })
    );
    const label = svgEl("text", {
      x: size / 2,
      y: size / 2 + 4,
      "text-anchor": "middle",
      fill: "var(--text-primary)",
      "font-size": size >= 58 ? "12" : "10",
      "font-weight": "650",
    });
    label.textContent = pct === null || pct === undefined ? "—" : `${Math.round(clamped)}%`;
    svg.appendChild(label);
    return svg;
  }

  function startOrStopElapsedTimer(hasRunning) {
    if (hasRunning && !_elapsedTimer) {
      _elapsedTimer = window.setInterval(() => {
        if (!_container || _activeTab !== "subagents") return;
        const nodes = _container.querySelectorAll("[data-started-epoch]");
        if (!nodes.length) {
          stopElapsedTimer();
          return;
        }
        const now = Date.now() / 1000;
        nodes.forEach((n) => {
          const started = Number(n.getAttribute("data-started-epoch"));
          if (started > 0) n.textContent = fmtDuration(now - started);
        });
      }, 1000);
    } else if (!hasRunning && _elapsedTimer) {
      stopElapsedTimer();
    }
  }

  function stopElapsedTimer() {
    if (_elapsedTimer) {
      window.clearInterval(_elapsedTimer);
      _elapsedTimer = null;
    }
  }

  /* ---- Tab 1: Configurable Team Worker Queue, Persistent Memory & Live Subagents ---- */
  function renderSubagentsTab(root) {
    const wq = store().get("workerQueue") || {};
    const settings = store().get("settings") || {};
    const qActiveJobs = Array.isArray(wq.active_jobs) && wq.active_jobs.length
      ? wq.active_jobs
      : wq.active
        ? [wq.active]
        : [];
    const qMaxConc = Math.max(
      1,
      Math.min(12, Number(wq.max_concurrent || settings.max_concurrent_workers || 1))
    );
    const qQueued = Array.isArray(wq.queued) ? wq.queued : [];
    const qRecent = Array.isArray(wq.recent) ? wq.recent : [];
    const qMemories = Array.isArray(wq.memories) ? wq.memories : [];
    const memByRole = new Map();
    qMemories.forEach((m) => {
      if (m && m.role && !memByRole.has(m.role)) memByRole.set(m.role, m);
    });

    const rawList = store().get("activeSubagents") || [];
    const list = Array.isArray(rawList) ? rawList : Object.values(rawList);
    const running = list.filter((s) => ["running", "active", "busy", "in_progress"].includes(String(s.status || "").toLowerCase()));
    const recent = list.filter((s) => !running.includes(s));

    startOrStopElapsedTimer(running.length > 0 || qActiveJobs.length > 0);

    const concSelect = mk("select", {
      class: "v-select",
      style: "height:24px;font-size:11px;padding:0 6px;width:auto;",
      "aria-label": "Parallel worker slots",
      title: "1x = Sequential CPU-safe default; 2x–8x = Parallel distinct accounts on strong PCs",
      onChange: async (e) => {
        const nextVal = Math.max(1, Math.min(12, Number(e.target.value) || 1));
        if (!api().setWorkerConcurrency) return;
        try {
          const res = await api().setWorkerConcurrency(nextVal);
          if (res && res.queue) store().set({ workerQueue: res.queue });
          store().set({ settings: Object.assign({}, store().get("settings") || {}, { max_concurrent_workers: nextVal }) });
          toast(
            nextVal === 1
              ? "Worker mode: Sequential (1x CPU-safe)"
              : `Worker mode: Parallel (${nextVal}x distinct accounts)`,
            "success"
          );
          render("subagents");
        } catch (err) {
          toast(`Failed to change concurrency: ${err.message || err}`, "error");
        }
      },
    });
    [
      [1, "1x Seq"],
      [2, "2x Par"],
      [3, "3x Par"],
      [4, "4x Par"],
      [6, "6x Par"],
      [8, "8x Par"],
      [12, "12x Max"],
    ].forEach(([val, lbl]) => {
      const opt = mk("option", { value: String(val), text: lbl });
      if (val === qMaxConc) opt.selected = true;
      concSelect.appendChild(opt);
    });
    if (![1, 2, 3, 4, 6, 8, 12].includes(qMaxConc)) {
      const customOpt = mk("option", { value: String(qMaxConc), text: `${qMaxConc}x Par` });
      customOpt.selected = true;
      concSelect.appendChild(customOpt);
    }

    const isAdaptive = Boolean(wq.adaptive_concurrency ?? settings.adaptive_concurrency);
    const isThrottled = Boolean(wq.throttled);
    const effConc = Number(wq.effective_max_concurrent || qMaxConc);

    const adaptiveBtn = mk(
      "button",
      {
        type: "button",
        class: `v-btn v-btn-xs${isAdaptive ? " v-btn-primary" : " v-btn-ghost"}`,
        title: isAdaptive
          ? `Adaptive CPU/RAM Guard ON (effective: ${effConc}/${qMaxConc}x)`
          : "Enable Adaptive CPU/RAM Guard to auto-throttle workers under heavy load",
        onClick: async () => {
          if (!api().setWorkerConcurrency) return;
          try {
            const res = await api().setWorkerConcurrency(qMaxConc, { adaptive: !isAdaptive });
            if (res && res.queue) store().set({ workerQueue: res.queue });
            store().set({
              settings: Object.assign({}, store().get("settings") || {}, { adaptive_concurrency: !isAdaptive }),
            });
            toast(!isAdaptive ? "Adaptive CPU/RAM Guard enabled" : "Adaptive Guard disabled", "info");
            render("subagents");
          } catch (err) {
            toast(`Failed: ${err.message || err}`, "error");
          }
        },
      },
      [isThrottled ? `Guard ${effConc}x` : "Adaptive"]
    );

    const pbToggleBtn = mk(
      "button",
      {
        type: "button",
        class: `v-btn v-btn-xs${_showAuxPlaybooks ? " v-btn-primary" : " v-btn-ghost"}`,
        title: "One-click multi-agent DAG playbooks",
        onClick: () => {
          _showAuxPlaybooks = !_showAuxPlaybooks;
          render("subagents");
        },
      },
      ["Playbooks"]
    );

    const header = mk("div", { class: "aux-section-header" }, [
      mk("span", {
        class: "aux-section-title",
        text: `${qMaxConc > 1 ? "Parallel" : "Sequential"} Queue (${qActiveJobs.length}/${effConc} · ${qQueued.length} next)`,
      }),
      mk("div", { style: "display:flex;align-items:center;gap:4px;flex-wrap:wrap;" }, [
        concSelect,
        adaptiveBtn,
        pbToggleBtn,
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-xs v-btn-ghost",
            onClick: async () => {
              try {
                if (api().getWorkerQueue) {
                  const qres = await api().getWorkerQueue();
                  store().set({ workerQueue: qres });
                }
                if (api().listSubagents) {
                  const res = await api().listSubagents();
                  const next = Array.isArray(res) ? res : res.subagents || res.items || [];
                  store().set({ activeSubagents: next });
                }
                render("subagents");
              } catch (err) {
                toast(`Failed to load queue: ${err.message || err}`, "error");
              }
            },
          },
          [createIcon("refresh", 12)]
        ),
      ]),
    ]);

    const section = mk("div", { class: "aux-section" }, [header]);

    if (_showAuxPlaybooks) {
      const pbs = store().get("playbooks") || [];
      const pbBox = mk("div", { class: "aux-subagent-card", style: "display:flex;flex-direction:column;gap:6px;" }, [
        mk("input", {
          type: "text",
          class: "v-input",
          style: "height:26px;font-size:12px;",
          dir: "auto",
          placeholder: "Topic for playbook (e.g. Auth module)…",
          value: _auxPlaybookTopic,
          onInput: (e) => { _auxPlaybookTopic = e.target.value; },
        }),
        mk(
          "div",
          { style: "display:flex;flex-wrap:wrap;gap:5px;" },
          pbs.map((pb) =>
            mk(
              "button",
              {
                type: "button",
                class: "v-btn v-btn-xs",
                title: pb.description || "",
                onClick: async () => {
                  if (!api().runPlaybook) return;
                  try {
                    const res = await api().runPlaybook(pb.id, {
                      topic: (_auxPlaybookTopic || "").trim() || pb.name,
                      use_worktree: _queueUseWorktree,
                    });
                    if (res && res.queue) store().set({ workerQueue: res.queue });
                    toast(`Launched playbook: ${pb.name} (${(res.jobs || []).length} steps)`, "success");
                    _showAuxPlaybooks = false;
                    render("subagents");
                  } catch (err) {
                    toast(`Playbook failed: ${err.message || err}`, "error");
                  }
                },
              },
              [`▶ ${TCC.i18n && TCC.i18n.getLang() === "ar" ? (pb.name_ar || pb.name) : pb.name}`]
            )
          )
        ),
      ]);
      section.appendChild(pbBox);
    }

    // Compact Sequential Worker Enqueue Form
    const workerAccounts = (store().get("accounts") || []).filter((a) => a && a.role && a.role !== "altoy" && a.role !== "admin");
    const roleNames = workerAccounts.length
      ? workerAccounts.map((a) => a.role)
      : ["architect", "docs", "worker_1", "frontend", "worker_2", "worker_3", "media_qa", "worker_9"];
    if (!roleNames.includes(_queueRole)) _queueRole = roleNames[0] || "architect";

    const roleSelect = mk("select", {
      class: "v-select",
      style: "height:28px;font-size:12px;",
      "aria-label": "Worker role",
      onChange: (e) => {
        _queueRole = e.target.value;
      },
    });
    roleNames.forEach((r) => {
      const m = memByRole.get(r);
      const label = m && m.run_count > 0 ? `${r} (${m.run_count} mem)` : r;
      const opt = mk("option", { value: r, text: label });
      if (r === _queueRole) opt.selected = true;
      roleSelect.appendChild(opt);
    });

    const taskInput = mk("input", {
      type: "text",
      class: "v-input",
      style: "height:28px;font-size:12px;",
      placeholder: qMaxConc > 1 ? `Queue task (up to ${qMaxConc} parallel roles)…` : "Queue task (runs 1-by-1 sequentially)…",
      dir: "auto",
      value: _queueTaskDraft,
      onInput: (e) => {
        _queueTaskDraft = e.target.value;
      },
    });
    const resumeCb = mk("input", {
      type: "checkbox",
      checked: _queueResumeMem,
      onChange: (e) => {
        _queueResumeMem = Boolean(e.target.checked);
      },
    });
    const wtCb = mk("input", {
      type: "checkbox",
      checked: _queueUseWorktree,
      onChange: (e) => {
        _queueUseWorktree = Boolean(e.target.checked);
      },
    });
    const queueBtn = mk("button", { type: "submit", class: "v-btn v-btn-primary v-btn-xs" }, ["+ Queue"]);
    const quickForm = mk(
      "form",
      {
        class: "aux-subagent-card",
        style: "display:flex;flex-direction:column;gap:6px;",
        onSubmit: async (e) => {
          e.preventDefault();
          const taskTxt = (_queueTaskDraft || "").trim();
          if (!taskTxt || !api().enqueueWorker) return;
          queueBtn.disabled = true;
          try {
            const res = await api().enqueueWorker({
              role: _queueRole,
              task: taskTxt,
              resume_memory: _queueResumeMem,
              use_worktree: _queueUseWorktree,
              max_retries: 2,
            });
            _queueTaskDraft = "";
            taskInput.value = "";
            if (res && res.queue) store().set({ workerQueue: res.queue });
            toast(`Queued ${_queueRole}${_queueUseWorktree ? " (Git worktree)" : ""}`, "success");
            render("subagents");
          } catch (err) {
            toast(`Queue failed: ${err.message || err}`, "error");
          } finally {
            queueBtn.disabled = false;
          }
        },
      },
      [
        mk("div", { style: "display:flex;gap:6px;align-items:center;" }, [roleSelect, queueBtn]),
        taskInput,
        mk(
          "div",
          { style: "display:flex;flex-wrap:wrap;gap:10px;font-size:11px;color:var(--text-secondary);" },
          [
            mk("label", { style: "display:flex;align-items:center;gap:5px;cursor:pointer;" }, [
              resumeCb,
              mk("span", { text: "Resume memory" }),
            ]),
            mk("label", { style: "display:flex;align-items:center;gap:5px;cursor:pointer;" }, [
              wtCb,
              mk("span", { text: "🌿 Isolate Git Worktree" }),
            ]),
          ]
        ),
      ]
    );
    section.appendChild(quickForm);

    const makeQueueCard = (job, idxLabel) => {
      const st = String(job.status || "queued").toLowerCase();
      const isRun = st === "running";
      const isQueued = st === "queued" || st === "retrying";
      const started = Number(job.started_at || 0);
      const elapsedVal = isRun && started > 0 ? fmtDuration(Date.now() / 1000 - started) : fmtDuration(job.elapsed_s || 0);
      const mem = memByRole.get(job.role);
      const memBadge = job.agy_conversation_id || (mem && mem.run_count > 0)
        ? `Memory${mem && mem.run_count ? ` #${mem.run_count}` : ""}`
        : "";

      const card = mk("div", { class: `aux-subagent-card${isRun ? " is-running" : ""}` }, [
        mk("div", { class: "aux-subagent-head" }, [
          mk("div", { class: "aux-subagent-title" }, [
            mk("span", { class: "account-role-dot", style: `background:${roleColor(job.role)}` }),
            mk("span", { text: idxLabel ? `${idxLabel} ${job.role}` : job.role }),
          ]),
          mk("span", { class: statusPillClass(st), text: st }),
        ]),
        mk("div", { class: "aux-subagent-meta" }, [
          job.model ? mk("span", { class: "v-pill", text: job.model }) : null,
          mk("span", { text: `Try ${job.attempt || 0}/${(job.max_retries ?? 2) + 1}` }),
          memBadge ? mk("span", { class: "v-pill v-pill-success", text: memBadge }) : null,
          job.failover_from
            ? mk("span", { class: "v-pill v-pill-warning", text: `Failover <- @${job.failover_from}` })
            : null,
          Array.isArray(job.depends_on) && job.depends_on.length
            ? mk("span", { class: "v-pill", text: `Depends on ${job.depends_on.length}` })
            : null,
          job.worktree_branch
            ? mk("span", { class: "v-pill v-pill-accent", text: `🌿 ${job.worktree_branch}` })
            : null,
          isRun && started > 0
            ? mk("span", { text: elapsedVal, "data-started-epoch": String(started) })
            : job.elapsed_s
              ? mk("span", { text: elapsedVal })
              : null,
        ]),
        mk("div", { class: "aux-subagent-focus", dir: "auto", text: String(job.task || "").slice(0, 220) }),
        job.error ? mk("div", { class: "quota-slot-reset", style: "color:var(--warning);", text: job.error }) : null,
      ]);

      if (job.output_tail) {
        card.appendChild(mk("pre", { class: "aux-log-tail", text: String(job.output_tail).slice(-450) }));
      }

      const actions = mk("div", { class: "account-card-actions" });
      if ((isRun || isQueued) && api().stopWorkerJob) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-danger",
              onClick: async () => {
                try {
                  const res = await api().stopWorkerJob(job.id);
                  if (res && res.queue) store().set({ workerQueue: res.queue });
                  toast(`Stopped ${job.role} (memory saved for resume)`, "warning");
                  render("subagents");
                } catch (err) {
                  toast(`Stop failed: ${err.message || err}`, "error");
                }
              },
            },
            [createIcon("stop", 11), isRun ? "Stop (Save Memory)" : "Cancel"]
          )
        );
      }
      if ((st === "stopped" || st === "failed" || st === "done") && api().retryWorkerJob) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs",
              onClick: async () => {
                try {
                  const res = await api().retryWorkerJob(job.id, true);
                  if (res && res.queue) store().set({ workerQueue: res.queue });
                  toast(`Re-queued ${job.role} with saved memory`, "success");
                  render("subagents");
                } catch (err) {
                  toast(`Retry failed: ${err.message || err}`, "error");
                }
              },
            },
            [createIcon("refresh", 11), "Resume / Retry"]
          )
        );
      }
      if (job.worktree_branch && TCC.app && TCC.app.openDiffModal) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-primary",
              onClick: () => TCC.app.openDiffModal(job.id, job.role),
            },
            ["Diff / Merge"]
          )
        );
      }
      if (actions.childNodes.length) card.appendChild(actions);
      return card;
    };

    if (qActiveJobs.length) {
      section.appendChild(
        mk("span", {
          class: "aux-section-title",
          text: qMaxConc > 1
            ? `Running Now (${qActiveJobs.length} / ${qMaxConc} parallel slots)`
            : "Running Now (1-at-a-Time)",
        })
      );
      qActiveJobs.forEach((j, idx) => section.appendChild(makeQueueCard(j, qActiveJobs.length > 1 ? `[${idx + 1}]` : "")));
    }
    if (qQueued.length) {
      section.appendChild(mk("span", { class: "aux-section-title", text: `Up Next (${qQueued.length})` }));
      qQueued.forEach((j, idx) => section.appendChild(makeQueueCard(j, `#${idx + 1}`)));
    }
    if (qRecent.length) {
      section.appendChild(mk("span", { class: "aux-section-title", text: `Recent Worker Runs (${qRecent.length})` }));
      qRecent.slice(0, 8).forEach((j) => section.appendChild(makeQueueCard(j, "")));
    }

    if (qMemories.length) {
      section.appendChild(mk("span", { class: "aux-section-title", text: `Saved Worker Memories (${qMemories.length})` }));
      qMemories.slice(0, 8).forEach((m) => {
        section.appendChild(
          mk("div", { class: "aux-quota-mini" }, [
            mk("div", { class: "aux-quota-mini-row" }, [
              mk("span", { class: "aux-subagent-title" }, [
                mk("span", { class: "account-role-dot", style: `background:${roleColor(m.role)}` }),
                mk("span", { text: m.role }),
              ]),
              mk("div", { style: "display:flex;align-items:center;gap:4px;" }, [
                mk("span", { class: "v-pill v-pill-success", text: `${m.run_count} run${m.run_count === 1 ? "" : "s"}` }),
                api().updateWorkerMemory
                  ? mk(
                      "button",
                      {
                        type: "button",
                        class: "v-btn v-btn-xs v-btn-ghost",
                        title: "Edit saved memory summary",
                        onClick: async () => {
                          const edited = window.prompt(`Edit persistent memory summary for @${m.role}:`, m.summary || "");
                          if (edited === null) return;
                          try {
                            const res = await api().updateWorkerMemory(m.role, m.working_dir, edited);
                            if (res && res.queue) store().set({ workerQueue: res.queue });
                            toast(`Updated @${m.role} memory`, "success");
                            render("subagents");
                          } catch (err) {
                            toast(`Update failed: ${err.message || err}`, "error");
                          }
                        },
                      },
                      ["Edit"]
                    )
                  : null,
                api().transferWorkerMemory
                  ? mk(
                      "button",
                      {
                        type: "button",
                        class: "v-btn v-btn-xs v-btn-ghost",
                        title: "Copy memory briefing to another role",
                        onClick: async () => {
                          const target = window.prompt(`Handoff @${m.role} memory summary to which role?`, "frontend");
                          if (!target || !target.trim()) return;
                          try {
                            const res = await api().transferWorkerMemory(m.role, target.trim(), m.working_dir);
                            if (res && res.queue) store().set({ workerQueue: res.queue });
                            toast(`Handed off @${m.role} memory -> @${target.trim()}`, "success");
                            render("subagents");
                          } catch (err) {
                            toast(`Handoff failed: ${err.message || err}`, "error");
                          }
                        },
                      },
                      ["Handoff"]
                    )
                  : null,
              ]),
            ]),
            m.summary
              ? mk("div", { class: "quota-slot-reset", dir: "auto", text: String(m.summary).slice(0, 140) })
              : null,
          ])
        );
      });
    }

    if (!qActiveJobs.length && !qQueued.length && !qRecent.length && !running.length && !recent.length) {
      section.appendChild(
        mk("div", {
          class: "aux-empty",
          text: qMaxConc > 1
            ? `Queue idle (${qMaxConc}x parallel enabled). Distinct worker accounts can run simultaneously with auto-retry and persistent memory.`
            : "Queue idle (1x sequential default). Raise slots above or ask the AI Commander to run multiple workers in parallel on a strong PC.",
        })
      );
      root.appendChild(section);
      return;
    }

    const makeCard = (sub, isRunning) => {
      const started = Number(sub.started_at || 0);
      const startedSec = started > 1e12 ? started / 1000 : started;
      const elapsedVal = isRunning && startedSec > 0
        ? fmtDuration(Date.now() / 1000 - startedSec)
        : fmtDuration(sub.elapsed_s || 0);

      const elapsedSpan = mk("span", {
        text: elapsedVal,
        ...(isRunning && startedSec > 0 ? { "data-started-epoch": String(startedSec) } : {}),
      });

      const card = mk("div", { class: `aux-subagent-card${isRunning ? " is-running" : ""}` }, [
        mk("div", { class: "aux-subagent-head" }, [
          mk("div", { class: "aux-subagent-title" }, [
            mk("span", {
              class: "account-role-dot",
              style: `background:${roleColor(sub.role)}`,
            }),
            mk("span", { text: sub.role || "subagent" }),
          ]),
          mk("span", { class: statusPillClass(sub.status), text: sub.status || (isRunning ? "running" : "done") }),
        ]),
        mk("div", { class: "aux-subagent-meta" }, [
          sub.squad ? mk("span", { text: sub.squad }) : null,
          sub.email ? mk("span", { text: sub.email }) : null,
          sub.model ? mk("span", { class: "v-pill", text: `${sub.model}${sub.effort ? ` · ${sub.effort}` : ""}` }) : null,
          elapsedSpan,
        ]),
        sub.focus ? mk("div", { class: "aux-subagent-focus", text: sub.focus }) : null,
      ]);

      const steps = Array.isArray(sub.steps) ? sub.steps : [];
      if (steps.length) {
        const ul = mk("ul", { class: "aux-step-list" });
        steps.slice(0, 8).forEach((step) => {
          const text = typeof step === "string" ? step : step.title || step.label || step.text || "";
          const done = typeof step === "object" && (step.status === "done" || step.status === "completed" || step.done);
          ul.appendChild(
            mk("li", { class: `aux-step-item${done ? " is-done" : ""}` }, [
              createIcon(done ? "check" : "dot", 11),
              mk("span", { text }),
            ])
          );
        });
        card.appendChild(ul);
      }

      if (sub.output_tail) {
        card.appendChild(mk("pre", { class: "aux-log-tail", text: String(sub.output_tail).slice(-600) }));
      }

      const actions = mk("div", { class: "account-card-actions" });
      if (isRunning && sub.id && api().stopSubagent) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-danger",
              onClick: async () => {
                try {
                  await api().stopSubagent(sub.id);
                  toast(`Stop requested for ${sub.role || sub.id}`, "warning");
                } catch (err) {
                  toast(`Stop failed: ${err.message || err}`, "error");
                }
              },
            },
            [createIcon("stop", 11), "Stop"]
          )
        );
      }
      if (sub.conversation_id && TCC.app && TCC.app.openConversation) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-ghost",
              onClick: () => TCC.app.openConversation(sub.conversation_id),
            },
            ["Jump to chat"]
          )
        );
      }
      if (job.worktree_branch && TCC.app && TCC.app.openDiffModal) {
        actions.appendChild(
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-primary",
              onClick: () => TCC.app.openDiffModal(job.id, job.role),
            },
            ["Diff / Merge"]
          )
        );
      }
      if (actions.childNodes.length) card.appendChild(actions);
      return card;
    };

    running.forEach((s) => section.appendChild(makeCard(s, true)));

    if (recent.length) {
      section.appendChild(
        mk("span", { class: "aux-section-title", text: `Recent (${recent.length})` })
      );
      recent.slice(0, 10).forEach((s) => section.appendChild(makeCard(s, false)));
    }

    root.appendChild(section);
  }

  /* ---- Tab 2: Background Tasks ---- */
  async function loadTasksQuiet() {
    if (!api().getBackgroundTasks) return;
    try {
      const res = await api().getBackgroundTasks();
      const tasks = Array.isArray(res) ? res : res.tasks || res.items || [];
      store().set({ backgroundTasks: tasks });
      if (_activeTab === "tasks") render("tasks");
    } catch (_) {
      /* silent refresh */
    }
  }

  function renderTasksTab(root) {
    stopElapsedTimer();
    if (!_tasksLoadedOnce) {
      _tasksLoadedOnce = true;
      loadTasksQuiet();
    }

    const tasks = store().get("backgroundTasks") || [];
    const header = mk("div", { class: "aux-section-header" }, [
      mk("span", { class: "aux-section-title", text: `Background Tasks (${tasks.length})` }),
      mk(
        "button",
        {
          type: "button",
          class: "v-btn v-btn-xs v-btn-ghost",
          onClick: loadTasksQuiet,
        },
        [createIcon("refresh", 12), "Refresh"]
      ),
    ]);
    const section = mk("div", { class: "aux-section" }, [header]);

    if (!tasks.length) {
      section.appendChild(
        mk("div", {
          class: "aux-empty",
          text: "No background tasks yet. Account refreshes, sign-in sessions, worker runs, and AI turns appear here.",
        })
      );
      root.appendChild(section);
      return;
    }

    tasks.slice(0, 30).forEach((task) => {
      const status = String(task.status || "idle").toLowerCase();
      const isRunning = status === "running" || status === "active";
      const logTail = Array.isArray(task.logs)
        ? task.logs.slice(-12).join("\n")
        : String(task.log_tail || task.output_tail || "");
      const card = mk("div", { class: `aux-task-card${isRunning ? " is-running" : ""}` }, [
        mk("div", { class: "aux-subagent-head" }, [
          mk("span", { class: "aux-subagent-title", text: task.title || task.name || task.kind || "Task" }),
          mk("span", { class: statusPillClass(status), text: status }),
        ]),
        mk("div", { class: "aux-subagent-meta" }, [
          task.role ? mk("span", { text: task.role }) : null,
          task.kind ? mk("span", { class: "v-pill", text: task.kind }) : null,
          task.started_at ? mk("span", { text: fmtRel(task.started_at) }) : null,
        ]),
        task.detail || task.message ? mk("div", { class: "aux-subagent-focus", text: task.detail || task.message }) : null,
        logTail ? mk("pre", { class: "aux-log-tail", text: logTail }) : null,
      ]);
      section.appendChild(card);
    });
    root.appendChild(section);
  }

  /* ---- Tab 3: Live Quota & Tokens Meter ---- */
  function fmtAgeShort(ageSec) {
    if (ageSec === null || ageSec === undefined || !Number.isFinite(Number(ageSec))) return "not synced";
    const s = Math.max(0, Math.floor(Number(ageSec)));
    if (s < 30) return "just now";
    if (s < 60) return `${s}s ago`;
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  }

  function renderTokensTab(root) {
    stopElapsedTimer();
    const summary = store().get("tokenSummary") || {};
    const gt = summary.grand_total || {};
    const windows = summary.windows || {};
    const w24 = (windows["24h"] && windows["24h"].grand_total) || {};
    const w7d = (windows["7d"] && windows["7d"].grand_total) || {};
    const qs = summary.quota_summary || {};
    const rawAccounts = Array.isArray(qs.accounts) && qs.accounts.length
      ? qs.accounts
      : store().get("accounts") || [];

    const avgWeekly = qs.avg_gemini_weekly_pct !== undefined && qs.avg_gemini_weekly_pct !== null
      ? Number(qs.avg_gemini_weekly_pct)
      : null;
    const paidCount = Number(qs.paid_accounts ?? 0);
    const freeCount = Number(qs.free_accounts ?? 0);
    const totalAcc = Number(qs.total_accounts ?? rawAccounts.length);
    const connectedAcc = Number(qs.connected_accounts ?? 0);
    const isStale = Boolean(qs.is_stale);

    const measuredTurns = Number(gt.measured_turns ?? 0);
    const convCount = Number(gt.conversations_count ?? 0);
    const hasMeasured = measuredTurns > 0 && gt.total_tokens !== null && gt.total_tokens !== undefined;
    const nonCachedTotal = gt.non_cached_tokens ?? ((gt.uncached_input_tokens ?? gt.input_tokens ?? 0) + (gt.output_tokens ?? 0));

    const section = mk("div", { class: "aux-section" }, [
      mk("div", { class: "aux-section-header" }, [
        mk("span", { class: "aux-section-title", text: "Quota & Tokens" }),
        mk("div", { style: "display:flex;align-items:center;gap:6px;" }, [
          mk("span", {
            class: `v-pill ${qs.report_updated_at ? (isStale ? "v-pill-warning" : "v-pill-success") : "v-pill-accent"}`,
            text: qs.report_updated_at ? `${isStale ? "Stale" : "Live"} · ${fmtAgeShort(qs.report_age_seconds)}` : "Official % Quota",
          }),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs v-btn-ghost",
              title: "Refresh live quotas across all accounts",
              onClick: async () => {
                if (!api().refreshAccounts) return;
                try {
                  await api().refreshAccounts();
                  toast("Syncing live quotas across all accounts…", "info");
                } catch (err) {
                  toast(`Refresh failed: ${err.message || err}`, "error");
                }
              },
            },
            [createIcon("refresh", 11)]
          ),
        ]),
      ]),
      mk("div", { class: "aux-quota-hero" }, [
        buildRingSvg(avgWeekly, 62, 6),
        mk("div", { class: "quota-ring-meta" }, [
          mk("span", { class: "quota-ring-label", text: "Combined Gemini Weekly Left" }),
          mk("span", {
            class: "quota-ring-value",
            text: avgWeekly === null ? "—" : `${avgWeekly.toFixed(1)}%`,
          }),
          mk("span", {
            class: "quota-ring-sub",
            text: `${connectedAcc}/${totalAcc} active · ${paidCount} paid · ${freeCount} free`,
          }),
        ]),
      ]),
    ]);

    const tokHeader = mk("div", { class: "aux-section-header" }, [
      mk("span", { class: "aux-section-title", text: "All-Account Real Tokens" }),
      mk("span", {
        class: hasMeasured ? "v-pill v-pill-success" : "v-pill v-pill-warning",
        text: hasMeasured ? (gt.source_label || "Measured") : "Unavailable",
      }),
    ]);
    section.appendChild(tokHeader);
    section.appendChild(
      mk("div", { class: "aux-token-grid" }, [
        mk("div", { class: "aux-token-stat" }, [
          mk("span", { class: "aux-token-stat-label", text: "Total Processed" }),
          mk("span", { class: "aux-token-stat-val", text: hasMeasured ? fmtTokens(gt.total_tokens) : "0" }),
        ]),
        mk("div", { class: "aux-token-stat" }, [
          mk("span", { class: "aux-token-stat-label", text: "Uncached (New)" }),
          mk("span", { class: "aux-token-stat-val", text: hasMeasured ? fmtTokens(nonCachedTotal) : "0" }),
        ]),
        mk("div", { class: "aux-token-stat" }, [
          mk("span", { class: "aux-token-stat-label", text: "Cache Read" }),
          mk("span", { class: "aux-token-stat-val", text: hasMeasured ? fmtTokens(gt.cached_tokens) : "0" }),
        ]),
        mk("div", { class: "aux-token-stat" }, [
          mk("span", { class: "aux-token-stat-label", text: "Output" }),
          mk("span", { class: "aux-token-stat-val", text: hasMeasured ? fmtTokens(gt.output_tokens) : "0" }),
        ]),
      ])
    );
    section.appendChild(
      mk("div", {
        class: "quota-slot-reset",
        text: `24h: ${fmtTokens(w24.total_tokens || 0)} · 7d: ${fmtTokens(w7d.total_tokens || 0)} · ${convCount} convs / ${measuredTurns.toLocaleString()} steps`,
      })
    );

    section.appendChild(
      mk("div", { class: "aux-section-header" }, [
        mk("span", { class: "aux-section-title", text: `Accounts (${rawAccounts.length})` }),
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-xs v-btn-ghost",
            onClick: () => TCC.app && TCC.app.navigate("models"),
          },
          ["Open Models & Usage"]
        ),
      ])
    );

    if (!rawAccounts.length) {
      section.appendChild(mk("div", { class: "aux-empty", text: "No accounts loaded yet." }));
    } else {
      rawAccounts.forEach((acc) => {
        const weekly = parsePctSlot(
          acc.gemini_weekly_pct != null
            ? { pct: acc.gemini_weekly_pct, reset: acc.gemini_weekly_reset || "" }
            : (acc.gemini_weekly || (acc.usage && acc.usage.gemini_weekly))
        );
        const h5 = parsePctSlot(
          acc.gemini_5h_pct != null
            ? { pct: acc.gemini_5h_pct, reset: acc.gemini_5h_reset || "" }
            : (acc.gemini_5h || (acc.usage && acc.usage.gemini_5h))
        );
        const cl = parsePctSlot(
          acc.claude_weekly_pct != null
            ? { pct: acc.claude_weekly_pct, reset: acc.claude_weekly_reset || "" }
            : (acc.claude_weekly || (acc.usage && acc.usage.claude_weekly))
        );
        const accTokTotal = Number(acc.tokens_all_time || 0);
        const row = mk("div", { class: "aux-quota-mini" }, [
          mk("div", { class: "aux-quota-mini-row" }, [
            mk("span", { class: "aux-subagent-title" }, [
              mk("span", { class: "account-role-dot", style: `background:${roleColor(acc.role)}` }),
              mk("span", { text: acc.role || "account" }),
            ]),
            mk("span", {
              class: "quota-slot-val",
              text: weekly.available ? `${weekly.pct}% left` : "—",
            }),
          ]),
          mk("div", { class: "quota-slot-bar" }, [
            mk("div", {
              class: quotaFillClass(weekly.pct),
              style: `width:${weekly.available ? weekly.pct : 0}%`,
            }),
          ]),
          mk("div", { class: "aux-quota-mini-row quota-slot-reset" }, [
            mk("span", {
              text: `5h: ${h5.available ? `${h5.pct}%` : "—"} · Claude: ${cl.available ? `${cl.pct}%` : "—"}`,
            }),
            mk("span", {
              text: accTokTotal > 0 ? `${fmtTokens(accTokTotal)} tok` : (weekly.reset ? fmtCountdown(weekly.reset) : ""),
            }),
          ]),
        ]);
        section.appendChild(row);
      });
    }

    root.appendChild(section);
  }

  /* ---- Tab 4: Artifacts & file:// Links ---- */
  function extractFiles() {
    const map = new Map();
    const add = (url, sourceRole) => {
      const clean = String(url || "").trim().replace(/[),.;:`'"]+$/, "");
      if (!clean.startsWith("file://")) return;
      if (map.has(clean)) return;
      let decoded = clean.slice(7);
      try {
        decoded = decodeURIComponent(decoded);
      } catch (_) {
        /* keep raw */
      }
      const noHash = decoded.split("#")[0];
      const parts = noHash.split("/");
      const name = parts[parts.length - 1] || noHash;
      map.set(clean, { url: clean, name, path: noHash, role: sourceRole || "" });
    };

    const stored = store().get("artifacts") || [];
    stored.forEach((a) => {
      if (typeof a === "string") add(a, "artifact");
      else if (a && (a.url || a.path)) add(a.url || `file://${a.path}`, a.role || "artifact");
    });

    const msgs = store().get("messages") || [];
    const re = /file:\/\/[^\s<>"')\]`]+/g;
    msgs.forEach((m) => {
      const content = String(m.content || "");
      let match;
      while ((match = re.exec(content)) !== null) {
        add(match[0], m.role || "message");
      }
      const tools = Array.isArray(m.tool_events) ? m.tool_events : [];
      tools.forEach((ev) => {
        const blob = `${ev.title || ""} ${ev.subtitle || ""} ${ev.output || ""}`;
        let tm;
        while ((tm = re.exec(blob)) !== null) {
          add(tm[0], ev.kind || "tool");
        }
      });
    });

    return Array.from(map.values());
  }

  function renderFilesTab(root) {
    stopElapsedTimer();
    const files = extractFiles();
    const section = mk("div", { class: "aux-section" }, [
      mk("div", { class: "aux-section-header" }, [
        mk("span", { class: "aux-section-title", text: `Files & Artifacts (${files.length})` }),
      ]),
    ]);

    if (!files.length) {
      section.appendChild(
        mk("div", {
          class: "aux-empty",
          text: "No file:// links or artifacts in this conversation yet.",
        })
      );
      root.appendChild(section);
      return;
    }

    files.forEach((f) => {
      section.appendChild(
        mk("div", { class: "aux-file-row" }, [
          createIcon("file", 14),
          mk("div", { class: "aux-file-info" }, [
            mk("span", { class: "aux-file-name", text: f.name, title: f.path }),
            mk("span", { class: "aux-file-path", text: f.path, title: f.path }),
          ]),
          mk(
            "button",
            {
              type: "button",
              class: "v-btn v-btn-xs",
              onClick: async () => {
                if (!api().openFileLink) return;
                try {
                  await api().openFileLink(f.url);
                  toast(`Opened ${f.name}`, "success");
                } catch (err) {
                  toast(`Cannot open file: ${err.message || err}`, "error");
                }
              },
            },
            [createIcon("external", 11), "Open"]
          ),
        ])
      );
    });
    root.appendChild(section);
  }

  /* ---- Tab 5: Live Compact Team Feed ---- */
  async function loadTeamQuiet() {
    if (!api().getTeamMessages) return;
    try {
      const res = await api().getTeamMessages({ channel: "all", limit: 35 });
      const msgs = Array.isArray(res) ? res : res.messages || [];
      store().set({ teamMessages: msgs });
      if (_activeTab === "team") render("team");
    } catch (_) {
      /* ignore */
    }
  }

  function renderTeamTab(root) {
    stopElapsedTimer();
    const msgs = store().get("teamMessages") || [];
    if (!_teamLoadedOnce && !msgs.length) {
      _teamLoadedOnce = true;
      loadTeamQuiet();
    }

    const section = mk("div", { class: "aux-section" }, [
      mk("div", { class: "aux-section-header" }, [
        mk("span", { class: "aux-section-title", text: "Team Feed" }),
        mk(
          "button",
          {
            type: "button",
            class: "v-btn v-btn-xs v-btn-ghost",
            onClick: () => TCC.app && TCC.app.navigate("team"),
          },
          ["Open Full Team Feed"]
        ),
      ]),
    ]);

    if (!msgs.length) {
      section.appendChild(
        mk("div", {
          class: "aux-empty",
          text: "No team bus events yet. Post a quick message below or open the full Team Feed.",
        })
      );
    } else {
      msgs.slice(-25).reverse().forEach((m) => {
        section.appendChild(
          mk("div", { class: "aux-team-item" }, [
            mk("div", { class: "aux-team-head" }, [
              mk("span", { class: "aux-subagent-title" }, [
                mk("span", { class: "account-role-dot", style: `background:${roleColor(m.sender)}` }),
                mk("span", { text: `${m.sender || "system"} → ${m.recipient || "all"}` }),
              ]),
              mk("span", { class: "quota-slot-reset", text: fmtRel(m.epoch || m.ts) }),
            ]),
            mk("div", { class: "aux-team-content", text: String(m.content || "").slice(0, 420) }),
          ])
        );
      });
    }

    const input = mk("input", {
      type: "text",
      class: "v-input",
      placeholder: "Quick reply to @all…",
      value: _teamDraft,
      onInput: (e) => {
        _teamDraft = e.target.value;
      },
    });
    const sendBtn = mk(
      "button",
      {
        type: "submit",
        class: "v-btn v-btn-primary v-btn-sm",
      },
      [createIcon("send", 12), "Send"]
    );
    const form = mk(
      "form",
      {
        class: "aux-team-composer",
        onSubmit: async (e) => {
          e.preventDefault();
          const content = (_teamDraft || "").trim();
          if (!content || !api().postTeamMessage) return;
          const settings = store().get("settings") || {};
          sendBtn.disabled = true;
          try {
            await api().postTeamMessage({
              sender: settings.default_chat_sender || "admin",
              recipient: "all",
              channel: "all",
              msg_type: "chat",
              content,
            });
            _teamDraft = "";
            input.value = "";
            toast("Posted to Team Feed", "success");
          } catch (err) {
            toast(`Failed to post: ${err.message || err}`, "error");
          } finally {
            sendBtn.disabled = false;
          }
        },
      },
      [mk("div", { class: "aux-team-composer-row" }, [input, sendBtn])]
    );
    section.appendChild(form);
    root.appendChild(section);
  }

  function render(tab) {
    if (tab) _activeTab = tab;
    if (!_container) return;
    clearNode(_container);
    const inner = mk("div", { class: "aux-pane-inner" });
    switch (_activeTab) {
      case "tasks":
        renderTasksTab(inner);
        break;
      case "tokens":
        renderTokensTab(inner);
        break;
      case "files":
        renderFilesTab(inner);
        break;
      case "team":
        renderTeamTab(inner);
        break;
      case "subagents":
      default:
        _activeTab = "subagents";
        renderSubagentsTab(inner);
        break;
    }
    _container.appendChild(inner);
  }

  function handleWsEvent(evt) {
    if (!evt || !evt.type) return;
    const t = evt.type;
    if (
      (t === "subagent_update" || t === "worker_queue_update" || t === "settings_updated" || t === "snapshot") &&
      _activeTab === "subagents"
    ) {
      render("subagents");
    } else if ((t === "token_update" || t === "refresh_done" || t === "snapshot") && _activeTab === "tokens") {
      render("tokens");
    } else if ((t === "refresh_progress" || t === "refresh_done" || t === "login_log" || t === "login_done" || t === "turn_complete") && _activeTab === "tasks") {
      loadTasksQuiet();
    } else if ((t === "chat_message" || t === "tool_event" || t === "turn_complete") && _activeTab === "files") {
      render("files");
    } else if (t === "team_message" && _activeTab === "team") {
      render("team");
    }
  }

  function init(container) {
    _container = container || document.getElementById("aux-body");
    _activeTab = store().get("auxTab") || "subagents";
    if (_container) render(_activeTab);
  }

  TCC.aux = {
    init,
    render,
    handleWsEvent,
  };
})();
