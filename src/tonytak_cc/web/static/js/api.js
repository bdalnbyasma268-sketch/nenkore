/* tonytak Control Center — Core DOM Helpers, Icons, Reactive Store, REST & WS API
 * Classic global script exporting window.TCC.{dom, icons, store, api}.
 * Zero innerHTML with untrusted data. Zero external dependencies.
 */
(function () {
  "use strict";

  window.TCC = window.TCC || {};
  const TCC = window.TCC;
  const SVG_NS = "http://www.w3.org/2000/svg";

  /* ======================================================================
   * Static SVG Icon Specs (16px crisp stroke icons on 24x24 viewBox)
   * ==================================================================== */

  const ICON_SPECS = {
    chat: [["path", { d: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" }]],
    team: [
      ["path", { d: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" }],
      ["circle", { cx: "9", cy: "7", r: "3.5" }],
      ["path", { d: "M22 21v-2a4 4 0 0 0-3-3.87" }],
      ["path", { d: "M16 3.13a3.5 3.5 0 0 1 0 6.74" }],
    ],
    models: [
      ["path", { d: "M12 2L2 7l10 5 10-5-10-5z" }],
      ["path", { d: "M2 17l10 5 10-5" }],
      ["path", { d: "M2 12l10 5 10-5" }],
    ],
    accounts: [
      ["path", { d: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" }],
      ["path", { d: "M9.5 12l1.8 1.8 3.7-3.8" }],
    ],
    settings: [
      ["circle", { cx: "12", cy: "12", r: "3" }],
      [
        "path",
        {
          d: "M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z",
        },
      ],
    ],
    plus: [
      ["line", { x1: "12", y1: "5", x2: "12", y2: "19" }],
      ["line", { x1: "5", y1: "12", x2: "19", y2: "12" }],
    ],
    search: [
      ["circle", { cx: "11", cy: "11", r: "7" }],
      ["line", { x1: "20", y1: "20", x2: "16.2", y2: "16.2" }],
    ],
    sidebar: [
      ["rect", { x: "3", y: "4", width: "18", height: "16", rx: "2" }],
      ["line", { x1: "9", y1: "4", x2: "9", y2: "20" }],
    ],
    aux: [
      ["rect", { x: "3", y: "4", width: "18", height: "16", rx: "2" }],
      ["line", { x1: "15", y1: "4", x2: "15", y2: "20" }],
    ],
    sun: [
      ["circle", { cx: "12", cy: "12", r: "4" }],
      [
        "path",
        {
          d: "M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41",
        },
      ],
    ],
    moon: [["path", { d: "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" }]],
    copy: [
      ["rect", { x: "9", y: "9", width: "12", height: "12", rx: "2" }],
      ["path", { d: "M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" }],
    ],
    check: [["polyline", { points: "20 6 9 17 4 12" }]],
    stop: [["rect", { x: "6", y: "6", width: "12", height: "12", rx: "2" }]],
    send: [
      ["line", { x1: "22", y1: "2", x2: "11", y2: "13" }],
      ["polygon", { points: "22 2 15 22 11 13 2 9 22 2" }],
    ],
    chevron: [["polyline", { points: "6 9 12 15 18 9" }]],
    chevronRight: [["polyline", { points: "9 18 15 12 9 6" }]],
    chevronDown: [["polyline", { points: "6 9 12 15 18 9" }]],
    pin: [
      ["path", { d: "M12 17v5" }],
      ["path", { d: "M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16h14v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" }],
    ],
    trash: [
      ["polyline", { points: "3 6 5 6 21 6" }],
      ["path", { d: "M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" }],
      ["path", { d: "M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" }],
    ],
    edit: [
      ["path", { d: "M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" }],
      ["path", { d: "M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" }],
    ],
    refresh: [
      ["path", { d: "M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" }],
      ["polyline", { points: "3 3 3 8 8 8" }],
      ["path", { d: "M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" }],
      ["polyline", { points: "16 16 21 16 21 21" }],
    ],
    external: [
      ["path", { d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" }],
      ["polyline", { points: "15 3 21 3 21 9" }],
      ["line", { x1: "10", y1: "14", x2: "21", y2: "3" }],
    ],
    link: [
      ["path", { d: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" }],
      ["path", { d: "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" }],
    ],
    warning: [
      ["path", { d: "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" }],
      ["line", { x1: "12", y1: "9", x2: "12", y2: "13" }],
      ["line", { x1: "12", y1: "17", x2: "12.01", y2: "17" }],
    ],
    close: [
      ["line", { x1: "18", y1: "6", x2: "6", y2: "18" }],
      ["line", { x1: "6", y1: "6", x2: "18", y2: "18" }],
    ],
    terminal: [
      ["polyline", { points: "4 17 10 11 4 5" }],
      ["line", { x1: "12", y1: "19", x2: "20", y2: "19" }],
    ],
    file: [
      ["path", { d: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" }],
      ["polyline", { points: "14 2 14 8 20 8" }],
    ],
    spark: [
      ["path", { d: "M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z" }],
    ],
    cpu: [
      ["rect", { x: "6", y: "6", width: "12", height: "12", rx: "2" }],
      ["rect", { x: "9", y: "9", width: "6", height: "6" }],
      ["path", { d: "M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" }],
    ],
    bot: [
      ["rect", { x: "4", y: "8", width: "16", height: "12", rx: "3" }],
      ["path", { d: "M12 4v4M9 14h.01M15 14h.01M8 4h8" }],
    ],
    clock: [
      ["circle", { cx: "12", cy: "12", r: "9" }],
      ["polyline", { points: "12 7 12 12 15.5 14" }],
    ],
    info: [
      ["circle", { cx: "12", cy: "12", r: "9" }],
      ["line", { x1: "12", y1: "16", x2: "12", y2: "12" }],
      ["line", { x1: "12", y1: "8", x2: "12.01", y2: "8" }],
    ],
    arrowUp: [
      ["line", { x1: "12", y1: "19", x2: "12", y2: "5" }],
      ["polyline", { points: "5 12 12 5 19 12" }],
    ],
    activity: [["polyline", { points: "22 12 18 12 15 21 9 3 6 12 2 12" }]],
    folder: [
      ["path", { d: "M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" }],
    ],
    more: [
      ["circle", { cx: "5", cy: "12", r: "1.4" }],
      ["circle", { cx: "12", cy: "12", r: "1.4" }],
      ["circle", { cx: "19", cy: "12", r: "1.4" }],
    ],
    home: [
      ["path", { d: "M3 10.5L12 3l9 7.5" }],
      ["path", { d: "M5 9.5V20a1 1 0 0 0 1 1h4.5v-6h3v6H18a1 1 0 0 0 1-1V9.5" }],
    ],
    userPlus: [
      ["path", { d: "M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" }],
      ["circle", { cx: "8.5", cy: "7", r: "4" }],
      ["line", { x1: "20", y1: "8", x2: "20", y2: "14" }],
      ["line", { x1: "17", y1: "11", x2: "23", y2: "11" }],
    ],
    zap: [["polygon", { points: "13 2 3 14 12 14 11 22 21 10 12 10 13 2" }]],
    mic: [
      ["path", { d: "M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" }],
      ["path", { d: "M19 10v2a7 7 0 0 1-14 0v-2" }],
      ["line", { x1: "12", y1: "19", x2: "12", y2: "23" }],
      ["line", { x1: "8", y1: "23", x2: "16", y2: "23" }],
    ],
    paperclip: [
      ["path", { d: "M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" }],
    ],
    gitBranch: [
      ["line", { x1: "6", y1: "3", x2: "6", y2: "15" }],
      ["circle", { cx: "18", cy: "6", r: "3" }],
      ["circle", { cx: "6", cy: "18", r: "3" }],
      ["path", { d: "M18 9a9 9 0 0 1-9 9" }],
    ],
    download: [
      ["path", { d: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" }],
      ["polyline", { points: "7 10 12 15 17 10" }],
      ["line", { x1: "12", y1: "15", x2: "12", y2: "3" }],
    ],
    play: [["polygon", { points: "5 3 19 12 5 21 5 3" }]],
  };

  function createSvgElement(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs && typeof attrs === "object") {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i++) {
        node.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    return node;
  }

  function svg(pathsOrName, size) {
    const px = Number.isFinite(size) ? size : 16;
    const root = createSvgElement("svg", {
      width: px,
      height: px,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": "1.65",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    });

    const shapes =
      typeof pathsOrName === "string"
        ? ICON_SPECS[pathsOrName] || ICON_SPECS.info
        : Array.isArray(pathsOrName)
          ? pathsOrName
          : pathsOrName && Array.isArray(pathsOrName.shapes)
            ? pathsOrName.shapes
            : [];

    for (let i = 0; i < shapes.length; i++) {
      const item = shapes[i];
      if (Array.isArray(item) && item.length >= 2) {
        root.appendChild(createSvgElement(item[0], item[1]));
      } else if (item && typeof item === "object" && typeof item.tag === "string") {
        root.appendChild(createSvgElement(item.tag, item.attrs));
      } else if (typeof item === "string") {
        root.appendChild(createSvgElement("path", { d: item }));
      }
    }
    return root;
  }

  const icons = {};
  Object.keys(ICON_SPECS).forEach((name) => {
    icons[name] = (size) => svg(name, size);
  });

  /* ======================================================================
   * Safe DOM Helpers (window.TCC.dom)
   * ==================================================================== */

  const BOOL_ATTRS = new Set([
    "disabled",
    "checked",
    "selected",
    "readonly",
    "hidden",
    "required",
    "autofocus",
    "multiple",
    "open",
  ]);

  function appendChild(parent, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) {
      for (let i = 0; i < child.length; i++) {
        appendChild(parent, child[i]);
      }
      return;
    }
    if (child instanceof Node) {
      parent.appendChild(child);
    } else {
      parent.appendChild(document.createTextNode(String(child)));
    }
  }

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs && typeof attrs === "object") {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i++) {
        const key = keys[i];
        const val = attrs[key];
        if (val === undefined || val === null) continue;

        if (key === "class" || key === "className") {
          node.className = Array.isArray(val) ? val.filter(Boolean).join(" ") : String(val);
        } else if (key === "text" || key === "textContent") {
          node.textContent = String(val);
        } else if (key === "dataset" && typeof val === "object") {
          const dKeys = Object.keys(val);
          for (let j = 0; j < dKeys.length; j++) {
            const dVal = val[dKeys[j]];
            if (dVal !== undefined && dVal !== null) {
              node.dataset[dKeys[j]] = String(dVal);
            }
          }
        } else if (key === "style") {
          if (typeof val === "string") {
            node.style.cssText = val;
          } else if (typeof val === "object") {
            const sKeys = Object.keys(val);
            for (let j = 0; j < sKeys.length; j++) {
              const prop = sKeys[j];
              const sVal = val[prop];
              if (sVal === undefined || sVal === null) continue;
              if (prop.startsWith("--") || prop.includes("-")) {
                node.style.setProperty(prop, String(sVal));
              } else {
                node.style[prop] = String(sVal);
              }
            }
          }
        } else if (key === "ref" && typeof val === "function") {
          val(node);
        } else if (key.startsWith("on") && typeof val === "function") {
          const eventName = key.slice(2).toLowerCase();
          node.addEventListener(eventName, val);
        } else if (key === "value") {
          node.value = String(val);
        } else if (BOOL_ATTRS.has(key)) {
          if (val) {
            node.setAttribute(key, "");
            if (key in node) node[key] = true;
          } else {
            node.removeAttribute(key);
            if (key in node) node[key] = false;
          }
        } else if (key.startsWith("aria-")) {
          node.setAttribute(key, String(val));
        } else if (val !== false) {
          node.setAttribute(key, String(val));
        }
      }
    }
    if (children !== undefined) {
      appendChild(node, children);
    }
    return node;
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  /* ================= Formatting Utilities ================= */

  function formatDuration(sec) {
    const num = Number(sec);
    if (!Number.isFinite(num) || num < 0) return "0s";
    const total = Math.floor(num);
    if (total < 60) return `${total}s`;
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const remSec = total % 60;
    if (hours > 0) {
      return `${hours}h ${String(mins).padStart(2, "0")}m`;
    }
    return `${mins}m ${String(remSec).padStart(2, "0")}s`;
  }

  function formatTokens(n) {
    if (n === null || n === undefined || n === "") return "—";
    const num = Number(n);
    if (!Number.isFinite(num) || num < 0) return "—";
    if (num >= 1e6) return `${(num / 1e6).toFixed(2).replace(/\.00$/, "")}M`;
    if (num >= 1e3) return `${(num / 1e3).toFixed(1).replace(/\.0$/, "")}k`;
    return String(Math.round(num));
  }

  function toEpochMs(isoOrEpoch) {
    if (isoOrEpoch === null || isoOrEpoch === undefined || isoOrEpoch === "") return NaN;
    if (typeof isoOrEpoch === "number") {
      return isoOrEpoch < 1e12 ? isoOrEpoch * 1000 : isoOrEpoch;
    }
    const asNum = Number(isoOrEpoch);
    if (Number.isFinite(asNum) && String(isoOrEpoch).trim() !== "") {
      return asNum < 1e12 ? asNum * 1000 : asNum;
    }
    const parsed = Date.parse(String(isoOrEpoch));
    return Number.isFinite(parsed) ? parsed : NaN;
  }

  function formatRelativeTime(isoOrEpoch) {
    const ms = toEpochMs(isoOrEpoch);
    if (!Number.isFinite(ms)) return "—";
    const diffSec = Math.floor((Date.now() - ms) / 1000);
    if (diffSec < 10) return "just now";
    if (diffSec < 60) return `${diffSec}s ago`;
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins}m ago`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    if (days === 1) return "yesterday";
    if (days < 7) return `${days}d ago`;
    try {
      return new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" });
    } catch (_err) {
      return `${days}d ago`;
    }
  }

  function formatCountdown(iso) {
    const ms = toEpochMs(iso);
    if (!Number.isFinite(ms)) return "—";
    const diffSec = Math.floor((ms - Date.now()) / 1000);
    if (diffSec <= 0) return "now";
    const days = Math.floor(diffSec / 86400);
    const hours = Math.floor((diffSec % 86400) / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    if (days > 0) return `${days}d ${hours}h`;
    if (hours > 0) return `${hours}h ${mins}m`;
    if (mins > 0) return `${mins}m`;
    return `${diffSec}s`;
  }

  /* ================= Toast Notifications ================= */

  function toast(message, kind, durationMs) {
    const root = document.getElementById("tcc-toast-root");
    if (!root) return null;

    const validKind =
      kind === "success" || kind === "warning" || kind === "error" || kind === "info"
        ? kind
        : "info";
    const iconName =
      validKind === "success"
        ? "check"
        : validKind === "warning" || validKind === "error"
          ? "warning"
          : "info";
    const ttl = Number.isFinite(durationMs) ? durationMs : 3800;

    while (root.children.length >= 5) {
      root.removeChild(root.firstChild);
    }

    let timer = null;
    const dismiss = () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (!node.parentNode) return;
      node.classList.add("toast-exit");
      window.setTimeout(() => {
        if (node.parentNode) node.parentNode.removeChild(node);
      }, 160);
    };

    const node = el("div", { class: `toast toast-${validKind}`, role: "status" }, [
      el("span", { class: "toast-icon" }, svg(iconName, 15)),
      el("div", { class: "toast-content", text: String(message || "") }),
      el(
        "button",
        {
          class: "toast-close",
          type: "button",
          "aria-label": "Dismiss notification",
          onclick: dismiss,
        },
        svg("close", 13)
      ),
    ]);

    root.appendChild(node);
    if (ttl > 0) {
      timer = window.setTimeout(dismiss, ttl);
    }
    return dismiss;
  }

  /* ================= Accessible Modals ================= */

  function mountModal(panel, onCancel) {
    const root = document.getElementById("tcc-modal-root");
    if (!root) return () => {};

    const prevFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const backdrop = el("div", { class: "modal-backdrop", role: "presentation" }, panel);

    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      document.removeEventListener("keydown", onKeyDown, true);
      if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
      if (prevFocus?.isConnected) {
        try {
          prevFocus.focus();
        } catch (_err) {
          /* ignore focus restore failure */
        }
      }
    };

    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        close();
        if (typeof onCancel === "function") onCancel();
      }
    };

    backdrop.addEventListener("mousedown", (e) => {
      if (e.target === backdrop) {
        close();
        if (typeof onCancel === "function") onCancel();
      }
    });

    document.addEventListener("keydown", onKeyDown, true);
    root.appendChild(backdrop);
    return close;
  }

  function confirmModal(opts) {
    const cfg = opts || {};
    const title = cfg.title || "Confirm action";
    const message = cfg.message || "Are you sure you want to continue?";
    const confirmText = cfg.confirmText || "Confirm";
    const cancelText = cfg.cancelText || "Cancel";
    const danger = Boolean(cfg.danger);

    return new Promise((resolve) => {
      let settled = false;
      const done = (val) => {
        if (settled) return;
        settled = true;
        close();
        resolve(val);
      };

      const confirmBtn = el(
        "button",
        {
          class: danger ? "btn btn-danger btn-sm" : "btn btn-primary btn-sm",
          type: "button",
          text: confirmText,
          onclick: () => done(true),
        }
      );

      const panel = el(
        "div",
        {
          class: "modal-panel modal-sm",
          role: "alertdialog",
          "aria-modal": "true",
          "aria-label": title,
        },
        [
          el("div", { class: "modal-header" }, [
            el("h3", { class: "modal-title", text: title }),
            el(
              "button",
              {
                class: "btn-icon",
                type: "button",
                "aria-label": "Close",
                onclick: () => done(false),
              },
              svg("close", 15)
            ),
          ]),
          el("div", { class: "modal-body", text: message }),
          el("div", { class: "modal-footer" }, [
            el("button", {
              class: "btn btn-ghost btn-sm",
              type: "button",
              text: cancelText,
              onclick: () => done(false),
            }),
            confirmBtn,
          ]),
        ]
      );

      const close = mountModal(panel, () => done(false));
      window.requestAnimationFrame(() => confirmBtn.focus());
    });
  }

  function promptModal(opts) {
    const cfg = opts || {};
    const title = cfg.title || "Enter value";
    const label = cfg.label || "";
    const initialValue = cfg.value == null ? "" : String(cfg.value);
    const placeholder = cfg.placeholder || "";
    const confirmText = cfg.confirmText || "Save";
    const cancelText = cfg.cancelText || "Cancel";
    const inputType = cfg.inputType || "text";

    return new Promise((resolve) => {
      let settled = false;
      const done = (val) => {
        if (settled) return;
        settled = true;
        close();
        resolve(val);
      };

      const inputId = `tcc-prompt-${Date.now().toString(36)}`;
      const inputEl = el("input", {
        id: inputId,
        class: "input",
        type: inputType,
        value: initialValue,
        placeholder,
        autocomplete: "off",
        onkeydown: (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            done(inputEl.value);
          }
        },
      });

      const panel = el(
        "div",
        {
          class: "modal-panel modal-sm",
          role: "dialog",
          "aria-modal": "true",
          "aria-label": title,
        },
        [
          el("div", { class: "modal-header" }, [
            el("h3", { class: "modal-title", text: title }),
            el(
              "button",
              {
                class: "btn-icon",
                type: "button",
                "aria-label": "Close",
                onclick: () => done(null),
              },
              svg("close", 15)
            ),
          ]),
          el("div", { class: "modal-body" }, [
            el("div", { class: "field" }, [
              label ? el("label", { class: "field-label", for: inputId, text: label }) : null,
              inputEl,
            ]),
          ]),
          el("div", { class: "modal-footer" }, [
            el("button", {
              class: "btn btn-ghost btn-sm",
              type: "button",
              text: cancelText,
              onclick: () => done(null),
            }),
            el("button", {
              class: "btn btn-primary btn-sm",
              type: "button",
              text: confirmText,
              onclick: () => done(inputEl.value),
            }),
          ]),
        ]
      );

      const close = mountModal(panel, () => done(null));
      window.requestAnimationFrame(() => {
        inputEl.focus();
        if (typeof inputEl.select === "function") inputEl.select();
      });
    });
  }

  /* ======================================================================
   * Reactive Store (window.TCC.store)
   * ==================================================================== */

  const INITIAL_STATE = {
    route: "chat",
    theme: "dark",
    chatWidth: "standard",
    fontSize: "md",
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
    tokenSummary: null,
    workerStatus: { busy: false },
    bridgeStatus: null,
    rules: [],
    mcpConfig: null,
    artifacts: [],
    selectedModel: "",
    selectedEffort: "",
    continueSession: true,
    streamingTurnId: null,
    verificationBanner: null,
    serverHealth: {},
    showLanding: true,
  };

  const listeners = new Set();
  const state = Object.assign({}, INITIAL_STATE);

  const store = {
    state,

    get(key) {
      return state[key];
    },

    set(patch) {
      const partial = typeof patch === "function" ? patch(state) : patch;
      if (!partial || typeof partial !== "object") return state;
      const changed = [];
      const keys = Object.keys(partial);
      for (let i = 0; i < keys.length; i++) {
        const k = keys[i];
        if (state[k] !== partial[k]) {
          state[k] = partial[k];
          changed.push(k);
        }
      }
      if (changed.length > 0) {
        store.emit(changed);
      }
      return state;
    },

    update(key, updater) {
      const next = typeof updater === "function" ? updater(state[key], state) : updater;
      if (next !== state[key]) {
        state[key] = next;
        store.emit([key]);
      }
      return next;
    },

    subscribe(fn) {
      if (typeof fn !== "function") return () => {};
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },

    emit(changedKeys) {
      const list = Array.from(listeners);
      for (let i = 0; i < list.length; i++) {
        try {
          list[i](state, changedKeys || []);
        } catch (err) {
          console.error("[TCC.store] subscriber error:", err);
        }
      }
    },
  };

  /* ======================================================================
   * REST & WebSocket API Client (window.TCC.api)
   * ==================================================================== */

  class ApiError extends Error {
    constructor(message, status, data) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.data = data;
    }
  }

  let lastAuthToastAt = 0;

  function buildQuery(params) {
    if (!params || typeof params !== "object") return "";
    const qs = new URLSearchParams();
    const keys = Object.keys(params);
    for (let i = 0; i < keys.length; i++) {
      const key = keys[i];
      const val = params[key];
      if (val !== undefined && val !== null && val !== "") {
        qs.set(key, String(val));
      }
    }
    const str = qs.toString();
    return str ? `?${str}` : "";
  }

  async function request(method, path, body) {
    const headers = { Accept: "application/json" };
    const init = {
      method: String(method || "GET").toUpperCase(),
      credentials: "same-origin",
      headers,
    };

    if (body !== undefined && init.method !== "GET" && init.method !== "HEAD") {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetch(path, init);
    } catch (networkErr) {
      const msg = networkErr?.message
        ? `Network error: ${networkErr.message}`
        : "Network request failed";
      throw new ApiError(msg, 0, null);
    }

    if (response.status === 204) {
      return null;
    }

    const contentType = response.headers.get("content-type") || "";
    let data = null;
    if (contentType.includes("application/json")) {
      try {
        data = await response.json();
      } catch (_err) {
        data = null;
      }
    } else {
      try {
        const text = await response.text();
        data = text ? { message: text } : null;
      } catch (_err) {
        data = null;
      }
    }

    if (!response.ok) {
      const detail =
        (data && (data.detail || data.error || data.message)) ||
        response.statusText ||
        `HTTP ${response.status}`;

      if (response.status === 401) {
        const now = Date.now();
        if (now - lastAuthToastAt > 4000) {
          lastAuthToastAt = now;
          toast("Session expired or unauthorized. Relaunch tonytak Studio to authenticate.", "error", 6000);
        }
      }
      throw new ApiError(String(detail), response.status, data);
    }

    return data;
  }

  function connectWS(onEvent) {
    let socket = null;
    let closedManually = false;
    let reconnectTimer = null;
    let pingTimer = null;
    let attempt = 0;

    const clearTimers = () => {
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    const scheduleReconnect = () => {
      if (closedManually || reconnectTimer) return;
      const baseDelay = Math.min(500 * 2 ** attempt, 10000);
      const jitter = 0.85 + Math.random() * 0.3;
      const delay = Math.round(baseDelay * jitter);
      attempt = Math.min(attempt + 1, 6);
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        openSocket();
      }, delay);
    };

    const openSocket = () => {
      if (closedManually) return;
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${window.location.host}/ws`;

      try {
        socket = new WebSocket(url);
      } catch (_err) {
        store.set({ wsConnected: false });
        scheduleReconnect();
        return;
      }

      socket.addEventListener("open", () => {
        attempt = 0;
        store.set({ wsConnected: true });
        if (pingTimer) clearInterval(pingTimer);
        pingTimer = window.setInterval(() => {
          if (socket && socket.readyState === WebSocket.OPEN) {
            try {
              socket.send(JSON.stringify({ type: "ping", ts: Date.now() }));
            } catch (_err) {
              /* ignore transient send error */
            }
          }
        }, 25000);
      });

      socket.addEventListener("message", (event) => {
        let payload = null;
        try {
          payload = JSON.parse(event.data);
        } catch (_err) {
          return;
        }
        if (payload && typeof onEvent === "function") {
          try {
            onEvent(payload);
          } catch (err) {
            console.error("[TCC.ws] handler error:", err);
          }
        }
      });

      socket.addEventListener("close", () => {
        if (pingTimer) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        store.set({ wsConnected: false });
        if (!closedManually) {
          scheduleReconnect();
        }
      });

      socket.addEventListener("error", () => {
        store.set({ wsConnected: false });
        try {
          if (socket && socket.readyState === WebSocket.CONNECTING) {
            socket.close();
          }
        } catch (_err) {
          /* ignore */
        }
      });
    };

    openSocket();

    return {
      send(payload) {
        if (!socket || socket.readyState !== WebSocket.OPEN) return false;
        try {
          socket.send(typeof payload === "string" ? payload : JSON.stringify(payload));
          return true;
        } catch (_err) {
          return false;
        }
      },
      isOpen() {
        return Boolean(socket && socket.readyState === WebSocket.OPEN);
      },
      close() {
        closedManually = true;
        clearTimers();
        if (socket) {
          try {
            socket.close();
          } catch (_err) {
            /* ignore */
          }
          socket = null;
        }
        store.set({ wsConnected: false });
      },
    };
  }

  const enc = encodeURIComponent;

  const api = {
    ApiError,
    request,
    connectWS,

    /* Bootstrap & Workspace */
    getBootstrap() {
      return request("GET", "/api/bootstrap");
    },
    getHealth() {
      return request("GET", "/api/health");
    },
    warmupEngine(payload = {}) {
      return request("POST", "/api/server/warmup", payload || {});
    },

    /* Conversations & Chat */
    listConversations(q, archived) {
      return request("GET", `/api/conversations${buildQuery({ q, archived })}`);
    },
    createConversation(payload) {
      return request("POST", "/api/conversations", payload || {});
    },
    getConversation(id) {
      return request("GET", `/api/conversations/${enc(id)}`);
    },
    updateConversation(id, patch) {
      return request("PATCH", `/api/conversations/${enc(id)}`, patch || {});
    },
    deleteConversation(id) {
      return request("DELETE", `/api/conversations/${enc(id)}`);
    },
    sendMessage(convId, payload) {
      return request("POST", `/api/conversations/${enc(convId)}/messages`, payload || {});
    },
    cancelTurn(convId) {
      return request("POST", `/api/conversations/${enc(convId)}/cancel`);
    },

    /* Subagents, Sequential Worker Queue, Tasks & Tokens */
    listSubagents() {
      return request("GET", "/api/subagents");
    },
    stopSubagent(id) {
      return request("POST", `/api/subagents/${enc(id)}/stop`);
    },
    getWorkerQueue(limit = 40) {
      return request("GET", `/api/workers/queue${buildQuery({ limit })}`);
    },
    setWorkerConcurrency(maxConcurrent, extra) {
      return request("POST", "/api/workers/concurrency", Object.assign({
        max_concurrent: Number(maxConcurrent) || 1,
      }, extra || {}));
    },
    enqueueWorker(payload) {
      return request("POST", "/api/workers/enqueue", payload || {});
    },
    stopWorkerJob(jobId) {
      return request("POST", `/api/workers/${enc(jobId)}/stop`, {});
    },
    retryWorkerJob(jobId, resumeMemory = true) {
      return request("POST", `/api/workers/${enc(jobId)}/retry`, {
        resume_memory: Boolean(resumeMemory),
      });
    },
    getWorkerDiff(jobId) {
      return request("GET", `/api/workers/${enc(jobId)}/diff`);
    },
    mergeWorkerWorktree(jobId, cleanup = true) {
      return request("POST", `/api/workers/${enc(jobId)}/merge`, { cleanup: Boolean(cleanup) });
    },
    discardWorkerWorktree(jobId) {
      return request("POST", `/api/workers/${enc(jobId)}/discard`, {});
    },
    getWorkerMemories(role) {
      return request("GET", `/api/workers/memory${buildQuery({ role })}`);
    },
    updateWorkerMemory(role, workingDir, summary) {
      return request("PUT", `/api/workers/memory/${enc(role)}`, {
        working_dir: workingDir || "",
        summary: summary || "",
      });
    },
    transferWorkerMemory(fromRole, toRole, workingDir) {
      return request("POST", "/api/workers/memory/transfer", {
        from_role: fromRole,
        to_role: toRole,
        working_dir: workingDir || "",
      });
    },
    clearWorkerMemory(role, workingDir) {
      return request("DELETE", `/api/workers/memory/${enc(role)}${buildQuery({ working_dir: workingDir })}`);
    },
    getSystemResources() {
      return request("GET", "/api/system/resources");
    },
    pickBestAccount(model, prefer) {
      return request("GET", `/api/accounts/pick-best${buildQuery({ model, prefer })}`);
    },
    browseWorkspaces(path) {
      return request("GET", `/api/workspaces/browse${buildQuery({ path })}`);
    },
    async uploadAttachment(fileOrPayload) {
      if (typeof File !== "undefined" && fileOrPayload instanceof File) {
        const fd = new FormData();
        fd.append("file", fileOrPayload, fileOrPayload.name);
        const resp = await fetch("/api/uploads", {
          method: "POST",
          body: fd,
          credentials: "same-origin",
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.ok === false) {
          throw new Error(data.error || `Upload failed (${resp.status})`);
        }
        return data;
      }
      return request("POST", "/api/uploads", fileOrPayload || {});
    },
    async transcribeVoice(audioBlob, lang = "auto", filename = "voice.webm") {
      const fd = new FormData();
      fd.append("audio", audioBlob, filename || "voice.webm");
      fd.append("lang", lang || "auto");
      const resp = await fetch("/api/voice/transcribe", {
        method: "POST",
        body: fd,
        credentials: "same-origin",
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok && !data.attachment) {
        throw new Error(data.error || `Voice transcription failed (${resp.status})`);
      }
      return data;
    },
    editConversationMessage(convId, msgId, payload) {
      return request("POST", `/api/conversations/${enc(convId)}/messages/${enc(msgId)}/edit`, payload || {});
    },
    branchConversation(convId, upToMessageId, title) {
      return request("POST", `/api/conversations/${enc(convId)}/branch`, {
        up_to_message_id: upToMessageId || "",
        title: title || "",
      });
    },
    exportConversationUrl(convId, fmt = "md") {
      return `/api/conversations/${enc(convId)}/export${buildQuery({ format: fmt })}`;
    },
    globalSearch(q) {
      return request("GET", `/api/search${buildQuery({ q })}`);
    },
    getTokenAnalytics(days = 14) {
      return request("GET", `/api/tokens/analytics${buildQuery({ days })}`);
    },
    getPlaybooks() {
      return request("GET", "/api/playbooks");
    },
    runPlaybook(playbookId, payload) {
      return request("POST", `/api/playbooks/${enc(playbookId)}/run`, payload || {});
    },
    getAutomations() {
      return request("GET", "/api/automations");
    },
    createAutomation(payload) {
      return request("POST", "/api/automations", payload || {});
    },
    updateAutomation(id, patch) {
      return request("PATCH", `/api/automations/${enc(id)}`, patch || {});
    },
    deleteAutomation(id) {
      return request("DELETE", `/api/automations/${enc(id)}`);
    },
    runAutomationNow(id) {
      return request("POST", `/api/automations/${enc(id)}/run`, {});
    },
    toggleMcpServer(name, enabled) {
      return request("POST", "/api/mcp/servers/toggle", { name, enabled: Boolean(enabled) });
    },
    upsertMcpServer(payload) {
      return request("POST", "/api/mcp/servers/upsert", payload || {});
    },
    deleteMcpServer(name) {
      return request("DELETE", `/api/mcp/servers/${enc(name)}`);
    },
    saveRuleFile(path, content) {
      return request("PUT", "/api/rules/file", { path, content });
    },
    exportSettingsBundle() {
      return request("GET", "/api/settings/export");
    },
    importSettingsBundle(bundle) {
      return request("POST", "/api/settings/import", { bundle });
    },
    getBackgroundTasks() {
      return request("GET", "/api/tasks");
    },
    getTokenSummary() {
      return request("GET", "/api/tokens/summary");
    },

    /* Accounts & Chrome Profiles */
    getAccounts() {
      return request("GET", "/api/accounts");
    },
    refreshAccounts(role) {
      return request("POST", "/api/accounts/refresh", role ? { role } : {});
    },
    cancelRefresh() {
      return request("POST", "/api/accounts/refresh/cancel");
    },
    getChromeProfiles() {
      return request("GET", "/api/chrome/profiles");
    },
    linkAccount(payload) {
      return request("POST", "/api/accounts/link", payload || {});
    },
    addAccount(payload) {
      return request("POST", "/api/accounts/add", payload || {});
    },
    deleteAccount(role, deleteFiles = false) {
      return request(
        "DELETE",
        `/api/accounts/${enc(role)}?delete_files=${deleteFiles ? "1" : "0"}`
      );
    },
    verifyInChrome(url, chromeDir) {
      return request("POST", "/api/accounts/verify-open", {
        url,
        chrome_profile_dir: chromeDir,
      });
    },
    retryLogin(role, chromeDir) {
      return request("POST", "/api/accounts/retry-login", {
        role,
        chrome_profile_dir: chromeDir,
      });
    },
    cancelLogin() {
      return request("POST", "/api/accounts/login/cancel");
    },
    unlinkAccount(role, deleteFiles) {
      return request("POST", "/api/accounts/unlink", {
        role,
        delete_files: Boolean(deleteFiles),
      });
    },

    /* Models */
    getModels() {
      return request("GET", "/api/models");
    },
    saveModels(updates) {
      return request("PUT", "/api/models", { updates });
    },

    /* Team Bus */
    getTeamChannels() {
      return request("GET", "/api/team/channels");
    },
    getTeamMessages(params) {
      return request("GET", `/api/team/messages${buildQuery(params)}`);
    },
    postTeamMessage(payload) {
      return request("POST", "/api/team/messages", payload || {});
    },

    /* Settings, MCP & Rules */
    getSettings() {
      return request("GET", "/api/settings");
    },
    saveSettings(patch) {
      return request("PUT", "/api/settings", patch || {});
    },
    autoDetectBins() {
      return request("POST", "/api/settings/auto-detect");
    },
    getMcpAndRules() {
      return request("GET", "/api/mcp-and-rules");
    },
    getBridgeStatus() {
      return request("GET", "/api/mcp-and-rules").then((res) =>
        res?.bridge_status ? res.bridge_status : res
      );
    },

    /* Auth, Profile, Cloud Portal & Admin */
    getAuthStatus() {
      return request("GET", "/api/auth/status");
    },
    authLogin(email, password, termsAccepted = true) {
      return request("POST", "/api/auth/login", {
        email,
        password,
        terms_accepted: Boolean(termsAccepted),
      });
    },
    authSignup(email, password, displayName, termsAccepted = true) {
      return request("POST", "/api/auth/signup", {
        email,
        password,
        display_name: displayName || "",
        terms_accepted: Boolean(termsAccepted),
      });
    },
    authAcceptTerms(version = "") {
      return request("POST", "/api/auth/accept-terms", { version });
    },
    authStartGooglePair(openBrowser = true) {
      return request("POST", "/api/auth/google-pair/start", { open_browser: Boolean(openBrowser) });
    },
    authResetPassword(email) {
      return request("POST", "/api/auth/reset-password", { email });
    },
    authLogout() {
      return request("POST", "/api/auth/logout", {});
    },
    updateProfile(patch) {
      return request("PATCH", "/api/profile", patch || {});
    },
    syncProfile() {
      return request("POST", "/api/profile/sync", {});
    },
    redeemCoupon(code) {
      return request("POST", "/api/profile/redeem-coupon", { code });
    },
    submitPaymentRequest(payload) {
      return request("POST", "/api/profile/payment-request", payload || {});
    },
    getAdminOverview() {
      return request("GET", "/api/admin/overview");
    },

    /* Remote Control Gateway & Mobile PWA */
    getRemoteStatus() {
      return request("GET", "/api/remote/status");
    },
    enableRemote(payload) {
      return request("POST", "/api/remote/enable", payload || {});
    },
    disableRemote() {
      return request("POST", "/api/remote/disable", {});
    },
    rotateRemoteLink() {
      return request("POST", "/api/remote/rotate-link", {});
    },
    setRemotePassword(password) {
      return request("POST", "/api/remote/password", { password });
    },
    logoutAllRemoteDevices() {
      return request("POST", "/api/remote/logout-all", {});
    },
    saveRemoteConfig(patch) {
      return request("PUT", "/api/remote/config", patch || {});
    },

    /* Smart Dependency Doctor */
    scanDependencies() {
      return request("GET", "/api/doctor/scan");
    },
    installDependency(toolId, consentApproved) {
      return request("POST", "/api/doctor/install", {
        tool_id: String(toolId || ""),
        consent_approved: consentApproved === true,
      });
    },

    /* Files & Lifecycle */
    openFileLink(url) {
      return request("POST", "/api/files/open", { url });
    },
    shutdown() {
      return request("POST", "/api/shutdown");
    },
  };

  function playChime(kind) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const now = ctx.currentTime;
      const freqs = kind === "error" ? [320, 240] : kind === "warning" ? [480, 400] : [587.33, 880];
      freqs.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * 0.11);
        gain.gain.setValueAtTime(0.001, now + idx * 0.11);
        gain.gain.exponentialRampToValueAtTime(0.06, now + idx * 0.11 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.22);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.11);
        osc.stop(now + idx * 0.11 + 0.24);
      });
      window.setTimeout(() => {
        try { ctx.close(); } catch (_) { /* ignore */ }
      }, 600);
    } catch (_) {
      /* audio blocked or unsupported */
    }
  }

  /* ======================================================================
   * Exports
   * ==================================================================== */

  TCC.icons = icons;
  TCC.dom = {
    el,
    svg,
    escapeHtml,
    clear,
    toast,
    confirmModal,
    promptModal,
    playChime,
    formatDuration,
    formatTokens,
    formatRelativeTime,
    formatCountdown,
  };
  TCC.store = store;
  TCC.api = api;
})();
