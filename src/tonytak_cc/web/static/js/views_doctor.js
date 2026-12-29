/* NenKore — Smart Dependency Doctor View & Explicit Version-Upgrade Consent Modal
 * Inspects installed/missing/incompatible host dependencies (Python, Chrome, agy, Git, FFmpeg, cloudflared)
 * and requires explicit user approval before installing or upgrading any compatible version.
 * Strict XSS safety: pure DOM APIs + textContent only (zero innerHTML).
 * Exports: window.TCC.doctor = { init, render, openConsentModal, checkOnStartup }
 */
(function () {
  "use strict";

  const TCC = (window.TCC = window.TCC || {});
  let _hostEl = null;
  let _lastReport = null;
  let _loading = false;
  let _installingId = "";
  let _startupChecked = false;

  function isAr() {
    if (TCC.i18n && typeof TCC.i18n.getLang === "function") {
      return TCC.i18n.getLang() === "ar";
    }
    return (document.documentElement.getAttribute("lang") || "ar") === "ar";
  }

  function L(ar, en) {
    return isAr() ? ar : en;
  }

  function mk(tag, attrs, children) {
    if (TCC.dom && typeof TCC.dom.el === "function") {
      return TCC.dom.el(tag, attrs, children);
    }
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === undefined || v === null || v === false) return;
        if (k === "class" || k === "className") node.className = String(v);
        else if (k === "text") node.textContent = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else {
          node.setAttribute(k, v === true ? "" : String(v));
        }
      });
    }
    const list = Array.isArray(children) ? children : children != null ? [children] : [];
    list.forEach((c) => {
      if (c === null || c === undefined || c === false) return;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function toast(msg, kind) {
    if (TCC.dom && typeof TCC.dom.toast === "function") {
      TCC.dom.toast(msg, kind || "info");
    }
  }

  function statusMeta(tool) {
    if (tool.status === "ok") {
      return {
        label: tool.bundled ? L("مُدمج · متوافق", "Bundled · Compatible") : L("مثبّت ومتوافق", "Installed & Compatible"),
        cls: "doc-badge-ok",
      };
    }
    if (tool.status === "incompatible") {
      return {
        label: L("إصدار غير متوافق", "Incompatible Version"),
        cls: "doc-badge-warn",
      };
    }
    if (tool.status === "missing_required") {
      return {
        label: L("مفقود · أساسي", "Missing · Required"),
        cls: "doc-badge-danger",
      };
    }
    return {
      label: L("غير مثبّت · اختياري", "Not Installed · Optional"),
      cls: "doc-badge-muted",
    };
  }

  function openExternalUrl(url) {
    if (!url || !/^https?:\/\//i.test(url)) return;
    if (TCC.api && typeof TCC.api.openChromeUrl === "function") {
      TCC.api.openChromeUrl(url).catch(() => window.open(url, "_blank", "noopener,noreferrer"));
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  function openConsentModal(tool, onSuccess) {
    const root = document.getElementById("tcc-modal-root");
    if (!root || !tool) return;
    clear(root);

    const close = () => clear(root);
    const isUpgrade = tool.status === "incompatible";
    const title = isAr()
      ? tool.consent_title_ar || L("موافقة التثبيت", "Approve Installation")
      : tool.consent_title_en || "Approve Installation";
    const message = isAr() ? tool.consent_message_ar : tool.consent_message_en;

    const backdrop = mk("div", {
      class: "modal-backdrop",
      onClick: (e) => {
        if (e.target === backdrop) close();
      },
    });

    const badge = mk("span", {
      class: isUpgrade ? "doc-badge doc-badge-warn" : "doc-badge doc-badge-info",
      text: isUpgrade
        ? L("⚠️ إصدار غير متوافق — يتطلب موافقتك", "⚠️ Incompatible version — consent required")
        : L("📦 تثبيت إصدار متوافق — يتطلب موافقتك", "📦 Compatible install — consent required"),
    });

    const infoGrid = mk("div", { class: "doc-consent-meta" }, [
      mk("div", { class: "doc-meta-cell" }, [
        mk("span", { class: "doc-meta-label", text: L("الإصدار الحالي", "Current Version") }),
        mk("strong", {
          class: "doc-meta-val",
          dir: "ltr",
          text: tool.current_version || L("غير مثبّت", "Not installed"),
        }),
      ]),
      mk("div", { class: "doc-meta-cell" }, [
        mk("span", { class: "doc-meta-label", text: L("الحد الأدنى المتوافق", "Minimum Required") }),
        mk("strong", { class: "doc-meta-val", dir: "ltr", text: `${tool.min_version}+` }),
      ]),
      mk("div", { class: "doc-meta-cell" }, [
        mk("span", { class: "doc-meta-label", text: L("الإصدار الذي سيتم تثبيته", "Target Compatible Version") }),
        mk("strong", { class: "doc-meta-val doc-meta-val-accent", dir: "ltr", text: tool.recommended_version }),
      ]),
    ]);

    const consentCheckbox = mk("input", { type: "checkbox", checked: true });
    const consentLabel = mk("label", { class: "doc-consent-check" }, [
      consentCheckbox,
      mk("span", {
        text: isUpgrade
          ? L(
              `أوافق على ترقية/تثبيت الإصدار المتوافق (${tool.recommended_version}) من ${tool.name_ar} على جهازي.`,
              `I approve upgrading/installing the compatible version (${tool.recommended_version}) of ${tool.name} on my device.`
            )
          : L(
              `أوافق على تثبيت أفضل إصدار متوافق (${tool.recommended_version}) من ${tool.name_ar} على جهازي.`,
              `I approve installing the best compatible version (${tool.recommended_version}) of ${tool.name} on my device.`
            ),
      }),
    ]);

    const statusBox = mk("div", { class: "doc-install-status", hidden: true });
    const logPre = mk("pre", { class: "doc-log-pre", dir: "ltr", hidden: true });

    const btnCancel = mk("button", {
      type: "button",
      class: "v-btn",
      text: L("إلغاء / لاحقاً", "Cancel / Later"),
      onClick: close,
    });

    const btnApprove = mk("button", {
      type: "button",
      class: isUpgrade ? "v-btn v-btn-warning" : "v-btn v-btn-primary",
      text: tool.can_auto_install
        ? isUpgrade
          ? L("موافق — ثبّت الإصدار المتوافق الآن", "Approve — Install Compatible Version")
          : L("موافق — ثبّت الأداة الآن", "Approve — Install Now")
        : L("فتح صفحة التحميل الرسمية", "Open Official Download Page"),
      onClick: async () => {
        if (!tool.can_auto_install) {
          openExternalUrl(tool.download_url);
          return;
        }
        if (!consentCheckbox.checked) {
          toast(L("يرجى تفعيل مربع الموافقة أولاً.", "Please check the approval box first."), "warning");
          return;
        }
        btnApprove.disabled = true;
        btnCancel.disabled = true;
        _installingId = tool.tool_id;
        statusBox.hidden = false;
        statusBox.className = "doc-install-status is-running";
        statusBox.textContent = L(
          `جاري تثبيت ${tool.name_ar} (${tool.recommended_version})… قد تظهر نافذة صلاحيات النظام.`,
          `Installing ${tool.name} (${tool.recommended_version})… System permission prompt may appear.`
        );
        try {
          const res = await TCC.api.installDependency(tool.tool_id, true);
          if (res.output) {
            logPre.hidden = false;
            logPre.textContent = res.output;
          }
          if (res.ok) {
            statusBox.className = "doc-install-status is-ok";
            statusBox.textContent = L(
              `تم تثبيت ${tool.name_ar} بنجاح!`,
              `${tool.name} installed successfully!`
            );
            toast(L(`تم تثبيت ${tool.name_ar} بنجاح`, `${tool.name} installed`), "success");
            await scanAndRender(true);
            if (typeof onSuccess === "function") onSuccess(res);
            btnCancel.disabled = false;
            btnCancel.textContent = L("إغلاق", "Close");
          } else {
            statusBox.className = "doc-install-status is-err";
            statusBox.textContent = res.error || L("تعذر التثبيت التلقائي.", "Automatic install failed.");
            btnApprove.disabled = false;
            btnCancel.disabled = false;
          }
        } catch (err) {
          statusBox.className = "doc-install-status is-err";
          statusBox.textContent = String((err && err.message) || err);
          btnApprove.disabled = false;
          btnCancel.disabled = false;
        } finally {
          _installingId = "";
        }
      },
    });

    const bodyChildren = [
      badge,
      mk("h3", { class: "doc-modal-title", text: title }),
      mk("p", { class: "doc-modal-msg", dir: "auto", text: message }),
      infoGrid,
    ];

    if (tool.command_preview) {
      bodyChildren.push(
        mk("div", { class: "doc-cmd-wrap" }, [
          mk("div", { class: "doc-cmd-label", text: L("الأمر الذي سيُنفّذ بشفافية:", "Exact command to run:") }),
          mk("code", { class: "doc-cmd-box", dir: "ltr", text: tool.command_preview }),
        ])
      );
    } else {
      bodyChildren.push(
        mk("div", { class: "doc-cmd-wrap" }, [
          mk("div", {
            class: "doc-cmd-label",
            text: L(
              "تثبيت يدوي عبر الموقع الرسمي (مدير الحزم غير متاح لهذه الأداة):",
              "Manual install from official site (no package manager entry for this tool):"
            ),
          }),
          mk("code", { class: "doc-cmd-box", dir: "ltr", text: tool.download_url }),
        ])
      );
    }

    if (tool.can_auto_install) {
      bodyChildren.push(consentLabel);
    }
    bodyChildren.push(statusBox, logPre);

    const card = mk("div", { class: "modal-card doc-modal-card", role: "dialog", "aria-modal": "true" }, [
      mk("div", { class: "doc-modal-body" }, bodyChildren),
      mk("div", { class: "doc-modal-footer" }, [btnCancel, btnApprove]),
    ]);

    backdrop.appendChild(card);
    root.appendChild(backdrop);
  }

  function openStartupAlertModal(report) {
    const root = document.getElementById("tcc-modal-root");
    if (!root || !report || !report.needs_attention) return;
    if (root.firstChild) return; // Do not overwrite another open modal

    const flagged = (report.tools || []).filter(
      (t) => t.status === "missing_required" || t.status === "incompatible"
    );
    if (!flagged.length) return;

    const close = () => {
      clear(root);
      try {
        sessionStorage.setItem("nk_doctor_dismissed", "1");
      } catch (_) {
        /* ignore */
      }
    };

    const backdrop = mk("div", {
      class: "modal-backdrop",
      onClick: (e) => {
        if (e.target === backdrop) close();
      },
    });

    const list = mk("div", { class: "doc-startup-list" });
    flagged.forEach((tool) => {
      const meta = statusMeta(tool);
      list.appendChild(
        mk("div", { class: "doc-startup-row" }, [
          mk("div", { class: "doc-startup-info" }, [
            mk("div", { class: "doc-startup-head" }, [
              mk("strong", { text: isAr() ? tool.name_ar : tool.name }),
              mk("span", { class: `doc-badge ${meta.cls}`, text: meta.label }),
            ]),
            mk("div", {
              class: "doc-startup-sub",
              dir: "auto",
              text: isAr() ? tool.consent_message_ar : tool.consent_message_en,
            }),
          ]),
          mk("button", {
            type: "button",
            class: tool.status === "incompatible" ? "v-btn v-btn-warning v-btn-sm" : "v-btn v-btn-primary v-btn-sm",
            text: tool.status === "incompatible"
              ? L("موافقة وترقية", "Approve & Upgrade")
              : L("تثبيت المتوافق", "Install Compatible"),
            onClick: () => openConsentModal(tool),
          }),
        ])
      );
    });

    const card = mk("div", { class: "modal-card doc-modal-card", role: "dialog", "aria-modal": "true" }, [
      mk("div", { class: "doc-modal-body" }, [
        mk("span", {
          class: "doc-badge doc-badge-warn",
          text: L("🩺 فاحص الأدوات الذكي — NenKore Doctor", "🩺 NenKore Smart Dependency Doctor"),
        }),
        mk("h3", {
          class: "doc-modal-title",
          text: L(
            "تم اكتشاف أدوات ناقصة أو بإصدار غير متوافق على جهازك",
            "Missing or incompatible tools detected on your device"
          ),
        }),
        mk("p", {
          class: "doc-modal-msg",
          text: L(
            "فحص NenKore جهازك وتأكّد من إصدارات الأدوات الأساسية. لا يتم تثبيت أي شيء إلا بعد موافقتك الصريحة:",
            "NenKore scanned your system for compatible tool versions. Nothing is installed without your explicit approval:"
          ),
        }),
        list,
      ]),
      mk("div", { class: "doc-modal-footer" }, [
        mk("button", { type: "button", class: "v-btn", text: L("تخطي الآن", "Skip for now"), onClick: close }),
        mk("button", {
          type: "button",
          class: "v-btn v-btn-primary",
          text: L("فتح صفحة فحص الأدوات", "Open System Doctor"),
          onClick: () => {
            close();
            if (TCC.app && typeof TCC.app.navigate === "function") TCC.app.navigate("doctor");
          },
        }),
      ]),
    ]);

    backdrop.appendChild(card);
    root.appendChild(backdrop);
  }

  function renderReport(report) {
    if (!_hostEl) return;
    clear(_hostEl);

    const wrap = mk("div", { class: "view-inner" });
    const summary = (report && report.summary) || { total: 0, ok: 0, incompatible: 0, missing_required: 0, missing_optional: 0 };

    const header = mk("div", { class: "view-header" }, [
      mk("div", { class: "view-title-group" }, [
        mk("h2", { class: "view-title", text: L("🩺 فاحص الأدوات الذكي والتوافق", "🩺 Smart Dependency Doctor") }),
        mk("p", {
          class: "view-subtitle",
          text: L(
            "يفحص تلقائياً الأدوات المثبّتة والناقصة وإصداراتها المتوافقة مع NenKore، ويطلب موافقتك الصريحة قبل أي تثبيت أو ترقية.",
            "Automatically inspects installed, missing, and outdated dependencies and asks for your explicit approval before installing or upgrading."
          ),
        }),
      ]),
      mk("div", { class: "view-actions" }, [
        report
          ? mk("span", {
              class: "v-pill",
              dir: "ltr",
              text: `${report.os_family} · ${report.arch} · pm: ${report.package_manager}`,
            })
          : null,
        mk("button", {
          type: "button",
          class: "v-btn v-btn-primary",
          disabled: _loading,
          text: _loading ? L("جاري الفحص…", "Scanning…") : L("إعادة فحص الجهاز", "Re-scan Device"),
          onClick: () => scanAndRender(true),
        }),
      ]),
    ]);
    wrap.appendChild(header);

    if (!report) {
      wrap.appendChild(
        mk("div", { class: "doc-loading-card", text: L("جاري فحص أدوات الجهاز والإصدارات المتوافقة…", "Scanning host dependencies and versions…") })
      );
      _hostEl.appendChild(wrap);
      return;
    }

    const kpiGrid = mk("div", { class: "doc-summary-grid" }, [
      mk("div", { class: "doc-kpi-card doc-kpi-ok" }, [
        mk("div", { class: "doc-kpi-num", text: String(summary.ok) }),
        mk("div", { class: "doc-kpi-label", text: L("متوافق وجاهز", "Compatible & Ready") }),
      ]),
      mk("div", { class: "doc-kpi-card doc-kpi-warn" }, [
        mk("div", { class: "doc-kpi-num", text: String(summary.incompatible) }),
        mk("div", { class: "doc-kpi-label", text: L("إصدار غير متوافق", "Incompatible Version") }),
      ]),
      mk("div", { class: "doc-kpi-card doc-kpi-danger" }, [
        mk("div", { class: "doc-kpi-num", text: String(summary.missing_required) }),
        mk("div", { class: "doc-kpi-label", text: L("أدوات أساسية ناقصة", "Missing Required") }),
      ]),
      mk("div", { class: "doc-kpi-card doc-kpi-muted" }, [
        mk("div", { class: "doc-kpi-num", text: String(summary.missing_optional) }),
        mk("div", { class: "doc-kpi-label", text: L("أدوات اختيارية", "Optional Add-ons") }),
      ]),
    ]);
    wrap.appendChild(kpiGrid);

    const grid = mk("div", { class: "doc-tool-grid" });
    (report.tools || []).forEach((tool) => {
      const meta = statusMeta(tool);
      const isBusy = _installingId === tool.tool_id;
      const actionBtn =
        tool.status === "ok"
          ? mk("span", { class: "doc-ready-note", text: L("✓ جاهز للعمل مع NenKore", "✓ Ready for NenKore") })
          : mk("button", {
              type: "button",
              class:
                tool.status === "incompatible"
                  ? "v-btn v-btn-warning v-btn-sm"
                  : tool.status === "missing_required"
                    ? "v-btn v-btn-primary v-btn-sm"
                    : "v-btn v-btn-sm",
              disabled: isBusy,
              text: isBusy
                ? L("جاري التثبيت…", "Installing…")
                : tool.status === "incompatible"
                  ? L("ترقية للإصدار المتوافق (بموافقتك)", "Upgrade to Compatible (Consent)")
                  : tool.can_auto_install
                    ? L("تثبيت أفضل إصدار متوافق", "Install Compatible Version")
                    : L("فتح التحميل الرسمي", "Official Download"),
              onClick: () => openConsentModal(tool),
            });

      const card = mk("div", { class: `doc-tool-card doc-status-${tool.status}` }, [
        mk("div", { class: "doc-tool-top" }, [
          mk("div", { class: "doc-tool-titles" }, [
            mk("strong", { class: "doc-tool-name", text: isAr() ? tool.name_ar : tool.name }),
            mk("span", {
              class: "doc-tool-req",
              text: tool.required ? L("أساسي", "Required") : L("اختياري", "Optional"),
            }),
          ]),
          mk("span", { class: `doc-badge ${meta.cls}`, text: meta.label }),
        ]),
        mk("p", { class: "doc-tool-purpose", text: isAr() ? tool.purpose_ar : tool.purpose_en }),
        mk("div", { class: "doc-ver-row" }, [
          mk("span", {
            class: "v-pill",
            dir: "ltr",
            text: `${L("الحالي", "Current")}: ${tool.current_version || L("غير مثبّت", "None")}`,
          }),
          mk("span", {
            class: "v-pill",
            dir: "ltr",
            text: `${L("المطلوب", "Min")}: ${tool.min_version}+`,
          }),
          mk("span", {
            class: "v-pill v-pill-accent",
            dir: "ltr",
            text: `${L("الأفضل", "Best")}: ${tool.recommended_version}`,
          }),
        ]),
        tool.binary_path
          ? mk("div", { class: "doc-path-line", dir: "ltr", text: tool.binary_path })
          : null,
        tool.status === "incompatible"
          ? mk("div", {
              class: "doc-incompat-note",
              text: isAr() ? tool.consent_message_ar : tool.consent_message_en,
            })
          : null,
        mk("div", { class: "doc-tool-actions" }, [actionBtn]),
      ]);
      grid.appendChild(card);
    });
    wrap.appendChild(grid);
    _hostEl.appendChild(wrap);
  }

  async function scanAndRender(force) {
    if (_loading) return _lastReport;
    if (_lastReport && !force) {
      renderReport(_lastReport);
      return _lastReport;
    }
    _loading = true;
    renderReport(_lastReport);
    try {
      if (TCC.api && typeof TCC.api.scanDependencies === "function") {
        _lastReport = await TCC.api.scanDependencies();
      }
    } catch (err) {
      toast(`${L("فشل فحص الأدوات:", "Dependency scan failed:")} ${(err && err.message) || err}`, "error");
    } finally {
      _loading = false;
      renderReport(_lastReport);
    }
    return _lastReport;
  }

  async function checkOnStartup() {
    if (_startupChecked) return;
    _startupChecked = true;
    try {
      if (sessionStorage.getItem("nk_doctor_dismissed") === "1") return;
    } catch (_) {
      /* ignore */
    }
    if (!TCC.api || typeof TCC.api.scanDependencies !== "function") return;
    try {
      const report = await TCC.api.scanDependencies();
      _lastReport = report;
      if (report && report.needs_attention) {
        openStartupAlertModal(report);
      }
    } catch (_) {
      /* ignore startup scan failures */
    }
  }

  function init(el) {
    _hostEl = el || document.getElementById("view-doctor");
  }

  function render(force) {
    if (!_hostEl) _hostEl = document.getElementById("view-doctor");
    scanAndRender(Boolean(force));
  }

  TCC.doctor = {
    init,
    render,
    scanAndRender,
    openConsentModal,
    checkOnStartup,
  };
})();
