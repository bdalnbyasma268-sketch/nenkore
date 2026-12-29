/* tonytak Control Center — Strict XSS-Safe Markdown Renderer & Syntax Highlighter */
(function (root) {
  "use strict";

  var COPY_ICON_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>' +
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>' +
    "</svg>";

  var CHECK_ICON_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<polyline points="20 6 9 17 4 12"></polyline>' +
    "</svg>";

  var FILE_ICON_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>' +
    '<polyline points="14 2 14 8 20 8"></polyline>' +
    "</svg>";

  /* ========================================================================
     1. Escaping, Redaction & URL Sanitization
     ======================================================================== */

  function escapeHtml(str) {
    if (str == null) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function redactSecrets(text) {
    if (text == null) return "";
    var s = String(text);
    // Google OAuth access tokens (ya29.*)
    s = s.replace(/ya29\.[A-Za-z0-9\-._~+/]+=*/g, "[REDACTED_OAUTH_TOKEN]");
    // Google OAuth refresh tokens (1//*)
    s = s.replace(/1\/\/[A-Za-z0-9\-._~+/]+=*/g, "[REDACTED_REFRESH_TOKEN]");
    // JWTs (header.payload.signature)
    s = s.replace(
      /\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g,
      "[REDACTED_JWT]"
    );
    // API keys (sk-*, sk-proj-*, sk-ant-*)
    s = s.replace(/\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}\b/g, "[REDACTED_API_KEY]");
    // Google API keys (AIza*)
    s = s.replace(/\bAIza[0-9A-Za-z\-_]{30,}\b/g, "[REDACTED_GOOGLE_KEY]");
    // GitHub tokens
    s = s.replace(/\bgh[pousr]_[A-Za-z0-9]{20,}\b/g, "[REDACTED_GH_TOKEN]");
    // Bearer headers
    s = s.replace(/\b(Bearer\s+)[A-Za-z0-9\-._~+/]{20,}=*/gi, "$1[REDACTED_TOKEN]");
    return s;
  }

  function sanitizeUrl(rawUrl) {
    if (rawUrl == null) return null;
    var trimmed = String(rawUrl).trim();
    if (!trimmed) return null;
    // Strip ASCII control chars & whitespace when checking scheme to defeat obfuscation
    var normalized = trimmed.replace(/[\u0000-\u0020\u007f]+/g, "").toLowerCase();
    if (
      normalized.indexOf("http://") === 0 ||
      normalized.indexOf("https://") === 0 ||
      normalized.indexOf("mailto:") === 0 ||
      normalized.indexOf("file://") === 0
    ) {
      return trimmed;
    }
    return null;
  }

  /* ========================================================================
     2. Fenced Code Block Splitter (linear-time, streaming-safe)
     ======================================================================== */

  function splitSegments(text) {
    var src = redactSecrets(text == null ? "" : String(text)).replace(/\r\n?/g, "\n");
    if (!src) return [];

    var lines = src.split("\n");
    var segments = [];
    var proseBuf = [];
    var codeBuf = [];
    var inFence = false;
    var fenceChar = "";
    var fenceLen = 0;
    var fenceLang = "";

    function flushProse() {
      if (proseBuf.length) {
        segments.push({ type: "prose", content: proseBuf.join("\n") });
        proseBuf = [];
      }
    }

    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (!inFence) {
        var openMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})([^\n]*)$/);
        if (openMatch) {
          var marker = openMatch[1];
          var rest = openMatch[2].trim();
          // Info string of backtick fence cannot itself contain backticks (CommonMark)
          if (marker.charAt(0) === "`" && rest.indexOf("`") !== -1) {
            proseBuf.push(line);
            continue;
          }
          flushProse();
          inFence = true;
          fenceChar = marker.charAt(0);
          fenceLen = marker.length;
          fenceLang = rest.split(/\s+/)[0] || "";
          codeBuf = [];
          continue;
        }
        proseBuf.push(line);
      } else {
        var closeMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})[ \t]*$/);
        if (
          closeMatch &&
          closeMatch[1].charAt(0) === fenceChar &&
          closeMatch[1].length >= fenceLen
        ) {
          segments.push({
            type: "code",
            lang: fenceLang,
            content: codeBuf.join("\n"),
            streaming: false,
          });
          inFence = false;
          fenceChar = "";
          fenceLen = 0;
          fenceLang = "";
          codeBuf = [];
          continue;
        }
        codeBuf.push(line);
      }
    }

    if (inFence) {
      // Unclosed streaming fence: emit cleanly as code block
      segments.push({
        type: "code",
        lang: fenceLang,
        content: codeBuf.join("\n"),
        streaming: true,
      });
    } else {
      flushProse();
    }

    return segments;
  }

  /* ========================================================================
     3. Pure-JS Linear-Time Syntax Highlighter (zero regex backtracking bombs)
     ======================================================================== */

  var LANG_ALIASES = {
    py: "python",
    python: "python",
    python3: "python",
    js: "js",
    javascript: "js",
    jsx: "js",
    mjs: "js",
    cjs: "js",
    ts: "js",
    typescript: "js",
    tsx: "js",
    sh: "bash",
    bash: "bash",
    shell: "bash",
    zsh: "bash",
    console: "bash",
    json: "json",
    jsonc: "json",
    css: "css",
    scss: "css",
    less: "css",
    html: "html",
    htm: "html",
    xml: "html",
    svg: "html",
    sql: "sql",
    yaml: "yaml",
    yml: "yaml",
    md: "markdown",
    markdown: "markdown",
  };

  var KEYWORDS = {
    python: new Set([
      "and", "as", "assert", "async", "await", "break", "class", "continue",
      "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
      "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass",
      "raise", "return", "try", "while", "with", "yield", "match", "case",
      "True", "False", "None", "self", "cls",
    ]),
    js: new Set([
      "as", "async", "await", "break", "case", "catch", "class", "const",
      "continue", "debugger", "default", "delete", "do", "else", "enum", "export",
      "extends", "false", "finally", "for", "from", "function", "get", "if",
      "implements", "import", "in", "instanceof", "interface", "let", "new",
      "null", "of", "package", "private", "protected", "public", "return", "set",
      "static", "super", "switch", "this", "throw", "true", "try", "type",
      "typeof", "undefined", "var", "void", "while", "with", "yield",
    ]),
    bash: new Set([
      "if", "then", "else", "elif", "fi", "for", "in", "do", "done", "while",
      "until", "case", "esac", "function", "select", "return", "exit", "export",
      "local", "readonly", "unset", "shift", "source", "echo", "printf", "cd",
      "sudo", "set", "trap", "true", "false",
    ]),
    sql: new Set([
      "select", "from", "where", "insert", "into", "values", "update", "set",
      "delete", "create", "table", "alter", "drop", "index", "primary", "key",
      "foreign", "references", "join", "inner", "left", "right", "outer", "on",
      "group", "by", "order", "asc", "desc", "limit", "offset", "having", "as",
      "and", "or", "not", "null", "is", "in", "like", "between", "exists",
      "distinct", "union", "all", "begin", "commit", "rollback", "autoincrement",
      "integer", "text", "real", "blob", "boolean", "varchar", "if", "count",
      "sum", "avg", "min", "max", "coalesce", "pragma",
    ]),
    json: new Set(["true", "false", "null"]),
    yaml: new Set(["true", "false", "null", "yes", "no", "on", "off"]),
    css: new Set([
      "important", "from", "to", "and", "or", "not", "only", "screen", "all",
    ]),
  };

  var TYPES = {
    python: new Set([
      "int", "float", "str", "bool", "list", "dict", "set", "tuple", "bytes",
      "Any", "Optional", "Union", "Dict", "List", "Tuple", "Set", "Path",
      "Exception", "ValueError", "TypeError", "RuntimeError", "KeyError",
    ]),
    js: new Set([
      "Array", "Object", "String", "Number", "Boolean", "Promise", "Map", "Set",
      "Date", "RegExp", "Error", "JSON", "Math", "console", "window", "document",
      "HTMLElement", "Node", "URL", "Headers", "Response", "Request",
    ]),
  };

  function span(cls, raw) {
    return '<span class="' + cls + '">' + escapeHtml(raw) + "</span>";
  }

  function isIdentStart(ch) {
    return (
      (ch >= "a" && ch <= "z") ||
      (ch >= "A" && ch <= "Z") ||
      ch === "_" ||
      ch === "$"
    );
  }

  function isIdentPart(ch) {
    return isIdentStart(ch) || (ch >= "0" && ch <= "9") || ch === "-";
  }

  function isWordPart(ch) {
    return isIdentStart(ch) || (ch >= "0" && ch <= "9");
  }

  function isDigit(ch) {
    return ch >= "0" && ch <= "9";
  }

  function isHex(ch) {
    return (
      isDigit(ch) ||
      (ch >= "a" && ch <= "f") ||
      (ch >= "A" && ch <= "F")
    );
  }

  function highlightHtml(code) {
    var out = "";
    var i = 0;
    var n = code.length;
    while (i < n) {
      if (code.startsWith("<!--", i)) {
        var endC = code.indexOf("-->", i + 4);
        var toC = endC === -1 ? n : endC + 3;
        out += span("tok-com", code.slice(i, toC));
        i = toC;
        continue;
      }
      if (code.charAt(i) === "<") {
        var j = i + 1;
        var closePrefix = "";
        if (code.charAt(j) === "/") {
          closePrefix = "/";
          j++;
        } else if (code.charAt(j) === "!") {
          closePrefix = "!";
          j++;
        }
        var tagStart = j;
        while (j < n && (isIdentPart(code.charAt(j)) || code.charAt(j) === ":")) j++;
        if (j > tagStart) {
          out += span("tok-op", "<" + closePrefix);
          out += span("tok-type", code.slice(tagStart, j));
          // Scan attributes inside tag
          while (j < n && code.charAt(j) !== ">") {
            var ch = code.charAt(j);
            if (ch === '"' || ch === "'") {
              var k = j + 1;
              while (k < n && code.charAt(k) !== ch) k++;
              if (k < n) k++;
              out += span("tok-str", code.slice(j, k));
              j = k;
            } else if (isIdentStart(ch)) {
              var a = j;
              while (j < n && (isIdentPart(code.charAt(j)) || code.charAt(j) === ":")) j++;
              out += span("tok-attr", code.slice(a, j));
            } else if (ch === "/" && code.charAt(j + 1) === ">") {
              out += span("tok-op", "/>");
              j += 2;
              break;
            } else if (ch === "=") {
              out += span("tok-op", "=");
              j++;
            } else {
              out += escapeHtml(ch);
              j++;
            }
          }
          if (j < n && code.charAt(j) === ">") {
            out += span("tok-op", ">");
            j++;
          }
          i = j;
          continue;
        }
      }
      out += escapeHtml(code.charAt(i));
      i++;
    }
    return out;
  }

  function highlightMarkdown(code) {
    var lines = code.split("\n");
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (/^[ ]{0,3}#{1,6}\s/.test(line)) {
        out.push(span("tok-fn", line));
      } else if (/^[ ]{0,3}>/.test(line)) {
        out.push(span("tok-com", line));
      } else if (/^[ ]{0,3}(?:[-*+]|\d+\.)\s/.test(line)) {
        var m = line.match(/^([ ]{0,3}(?:[-*+]|\d+\.)\s)(.*)$/);
        out.push(span("tok-kw", m[1]) + escapeHtml(m[2]));
      } else {
        out.push(escapeHtml(line));
      }
    }
    return out.join("\n");
  }

  function highlightCode(code, lang) {
    var src = redactSecrets(code == null ? "" : String(code));
    var norm = LANG_ALIASES[String(lang || "").trim().toLowerCase()] || "";
    if (!norm) return escapeHtml(src);
    if (norm === "html") return highlightHtml(src);
    if (norm === "markdown") return highlightMarkdown(src);

    var kwSet = KEYWORDS[norm] || new Set();
    var typeSet = TYPES[norm] || new Set();
    var hashComments = norm === "python" || norm === "bash" || norm === "yaml";
    var slashComments = norm === "js" || norm === "css" || norm === "json";
    var dashComments = norm === "sql";
    var blockComments = norm === "js" || norm === "css" || norm === "sql";
    var tripleQuotes = norm === "python";
    var backticks = norm === "js" || norm === "bash" || norm === "sql";

    var out = "";
    var i = 0;
    var n = src.length;

    while (i < n) {
      var ch = src.charAt(i);
      var next = src.charAt(i + 1);

      // Whitespace passthrough
      if (ch === " " || ch === "\t" || ch === "\n" || ch === "\r") {
        out += ch;
        i++;
        continue;
      }

      // Line comments
      if (
        (hashComments && ch === "#") ||
        (slashComments && ch === "/" && next === "/") ||
        (dashComments && ch === "-" && next === "-")
      ) {
        var nl = src.indexOf("\n", i);
        var toEol = nl === -1 ? n : nl;
        out += span("tok-com", src.slice(i, toEol));
        i = toEol;
        continue;
      }

      // Block comments /* ... */
      if (blockComments && ch === "/" && next === "*") {
        var endBc = src.indexOf("*/", i + 2);
        var toBc = endBc === -1 ? n : endBc + 2;
        out += span("tok-com", src.slice(i, toBc));
        i = toBc;
        continue;
      }

      // Python triple-quoted strings
      if (
        tripleQuotes &&
        (src.startsWith('"""', i) || src.startsWith("'''", i))
      ) {
        var delim = src.slice(i, i + 3);
        var k = i + 3;
        while (k < n) {
          if (src.charAt(k) === "\\" && k + 1 < n) {
            k += 2;
            continue;
          }
          if (src.startsWith(delim, k)) {
            k += 3;
            break;
          }
          k++;
        }
        out += span("tok-str", src.slice(i, k));
        i = k;
        continue;
      }

      // Decorators (@foo in python/css at-rules)
      if ((norm === "python" || norm === "css") && ch === "@") {
        var dEnd = i + 1;
        while (dEnd < n && isIdentPart(src.charAt(dEnd))) dEnd++;
        if (dEnd > i + 1) {
          out += span("tok-attr", src.slice(i, dEnd));
          i = dEnd;
          continue;
        }
      }

      // YAML / JSON keys
      if ((norm === "yaml" || norm === "css") && isIdentStart(ch)) {
        var yEnd = i;
        while (yEnd < n && (isIdentPart(src.charAt(yEnd)) || src.charAt(yEnd) === ".")) {
          yEnd++;
        }
        var peek = yEnd;
        while (peek < n && (src.charAt(peek) === " " || src.charAt(peek) === "\t")) peek++;
        if (src.charAt(peek) === ":") {
          var word = src.slice(i, yEnd);
          if (norm === "css") {
            out += span("tok-attr", word);
          } else {
            out += span("tok-attr", word);
          }
          i = yEnd;
          continue;
        }
      }

      // Strings
      if (ch === '"' || ch === "'" || (backticks && ch === "`")) {
        var quote = ch;
        var sEnd = i + 1;
        while (sEnd < n) {
          var sc = src.charAt(sEnd);
          if (sc === "\\" && sEnd + 1 < n) {
            sEnd += 2;
            continue;
          }
          if (sc === quote) {
            sEnd++;
            break;
          }
          if (sc === "\n" && quote !== "`" && !tripleQuotes) {
            break;
          }
          sEnd++;
        }
        var rawStr = src.slice(i, sEnd);
        if (norm === "json" && quote === '"') {
          var jp = sEnd;
          while (jp < n && (src.charAt(jp) === " " || src.charAt(jp) === "\t")) jp++;
          out += span(src.charAt(jp) === ":" ? "tok-attr" : "tok-str", rawStr);
        } else {
          out += span("tok-str", rawStr);
        }
        i = sEnd;
        continue;
      }

      // Bash variables ($VAR, ${VAR})
      if (norm === "bash" && ch === "$") {
        var vEnd = i + 1;
        if (src.charAt(vEnd) === "{") {
          var closeBrace = src.indexOf("}", vEnd + 1);
          vEnd = closeBrace === -1 ? n : closeBrace + 1;
        } else {
          while (vEnd < n && isWordPart(src.charAt(vEnd))) vEnd++;
        }
        if (vEnd > i + 1) {
          out += span("tok-attr", src.slice(i, vEnd));
          i = vEnd;
          continue;
        }
      }

      // CSS hex colors
      if (norm === "css" && ch === "#") {
        var hEnd = i + 1;
        while (hEnd < n && isHex(src.charAt(hEnd))) hEnd++;
        if (hEnd - i - 1 >= 3 && hEnd - i - 1 <= 8) {
          out += span("tok-num", src.slice(i, hEnd));
          i = hEnd;
          continue;
        }
      }

      // Numbers
      if (isDigit(ch) || (ch === "." && isDigit(next))) {
        var numEnd = i + 1;
        if (ch === "0" && (next === "x" || next === "X" || next === "b" || next === "B")) {
          numEnd = i + 2;
          while (numEnd < n && (isHex(src.charAt(numEnd)) || src.charAt(numEnd) === "_")) {
            numEnd++;
          }
        } else {
          while (
            numEnd < n &&
            (isDigit(src.charAt(numEnd)) ||
              src.charAt(numEnd) === "." ||
              src.charAt(numEnd) === "_")
          ) {
            numEnd++;
          }
          if (src.charAt(numEnd) === "e" || src.charAt(numEnd) === "E") {
            numEnd++;
            if (src.charAt(numEnd) === "+" || src.charAt(numEnd) === "-") numEnd++;
            while (numEnd < n && isDigit(src.charAt(numEnd))) numEnd++;
          }
          if (norm === "css") {
            var uEnd = numEnd;
            while (uEnd < n && ((src.charAt(uEnd) >= "a" && src.charAt(uEnd) <= "z") || src.charAt(uEnd) === "%")) {
              uEnd++;
            }
            numEnd = uEnd;
          }
        }
        out += span("tok-num", src.slice(i, numEnd));
        i = numEnd;
        continue;
      }

      // Bash flags (--flag / -f)
      if (
        norm === "bash" &&
        ch === "-" &&
        (next === "-" || (next >= "a" && next <= "z") || (next >= "A" && next <= "Z")) &&
        (i === 0 || src.charAt(i - 1) === " " || src.charAt(i - 1) === "\t")
      ) {
        var fEnd = i + 1;
        while (fEnd < n && isIdentPart(src.charAt(fEnd))) fEnd++;
        out += span("tok-attr", src.slice(i, fEnd));
        i = fEnd;
        continue;
      }

      // Identifiers, keywords, types, function calls
      if (isIdentStart(ch)) {
        var idEnd = i + 1;
        while (idEnd < n && isWordPart(src.charAt(idEnd))) idEnd++;
        var ident = src.slice(i, idEnd);
        var checkWord = norm === "sql" || norm === "yaml" ? ident.toLowerCase() : ident;
        if (kwSet.has(checkWord)) {
          out += span("tok-kw", ident);
        } else if (typeSet.has(ident)) {
          out += span("tok-type", ident);
        } else {
          var fp = idEnd;
          while (fp < n && (src.charAt(fp) === " " || src.charAt(fp) === "\t")) fp++;
          if (src.charAt(fp) === "(" && norm !== "json" && norm !== "yaml") {
            out += span("tok-fn", ident);
          } else {
            out += escapeHtml(ident);
          }
        }
        i = idEnd;
        continue;
      }

      // Operators
      if ("=+-*/%&|^!~<>?:".indexOf(ch) !== -1) {
        var opEnd = i + 1;
        while (opEnd < n && "=+-*/%&|^!~<>?".indexOf(src.charAt(opEnd)) !== -1 && opEnd - i < 3) {
          opEnd++;
        }
        out += span("tok-op", src.slice(i, opEnd));
        i = opEnd;
        continue;
      }

      out += escapeHtml(ch);
      i++;
    }

    return out;
  }

  /* ========================================================================
     4. Strict XSS-Safe Inline & Block Markdown Parser
     ======================================================================== */

  function renderLinkHtml(labelRaw, urlRaw) {
    var safeUrl = sanitizeUrl(urlRaw);
    var labelHtml = renderInline(labelRaw, true);
    if (!safeUrl) {
      // Blocked scheme (e.g. javascript:, data:, vbscript:) -> inert escaped text
      return escapeHtml(labelRaw);
    }
    var escapedUrl = escapeHtml(safeUrl);
    if (safeUrl.toLowerCase().indexOf("file://") === 0) {
      return (
        '<a href="' +
        escapedUrl +
        '" class="md-file-link" data-file-link="' +
        escapedUrl +
        '" title="' +
        escapedUrl +
        '">' +
        FILE_ICON_SVG +
        "<span>" +
        labelHtml +
        "</span></a>"
      );
    }
    return (
      '<a href="' +
      escapedUrl +
      '" class="md-ext-link" target="_blank" rel="noopener noreferrer">' +
      labelHtml +
      "</a>"
    );
  }

  function findClosingParen(str, startIdx) {
    var depth = 0;
    for (var i = startIdx; i < str.length; i++) {
      var ch = str.charAt(i);
      if (ch === "\\" && i + 1 < str.length) {
        i++;
        continue;
      }
      if (ch === "(") depth++;
      else if (ch === ")") {
        if (depth === 0) return i;
        depth--;
      }
    }
    return -1;
  }

  function renderInline(text, insideLink) {
    if (!text) return "";
    var out = "";
    var i = 0;
    var n = text.length;

    while (i < n) {
      var ch = text.charAt(i);

      // Backslash escapes for markdown punctuation
      if (ch === "\\" && i + 1 < n && "\\`*_{}[]()#+-.!|~>".indexOf(text.charAt(i + 1)) !== -1) {
        out += escapeHtml(text.charAt(i + 1));
        i += 2;
        continue;
      }

      // Inline code span `...` (handles single or double backticks)
      if (ch === "`") {
        var tickEnd = i;
        while (tickEnd < n && text.charAt(tickEnd) === "`") tickEnd++;
        var ticks = text.slice(i, tickEnd);
        var closeTick = text.indexOf(ticks, tickEnd);
        if (closeTick !== -1) {
          var codeContent = text.slice(tickEnd, closeTick);
          if (codeContent.length >= 2 && codeContent.charAt(0) === " " && codeContent.charAt(codeContent.length - 1) === " ") {
            codeContent = codeContent.slice(1, -1);
          }
          out += '<code class="md-inline-code" dir="ltr">' + escapeHtml(codeContent) + "</code>";
          i = closeTick + ticks.length;
          continue;
        }
        out += escapeHtml(ticks);
        i = tickEnd;
        continue;
      }

      // Markdown link [label](url)
      if (!insideLink && ch === "[") {
        var closeBracket = text.indexOf("]", i + 1);
        if (closeBracket !== -1 && text.charAt(closeBracket + 1) === "(") {
          var closeParen = findClosingParen(text, closeBracket + 2);
          if (closeParen !== -1) {
            var labelRaw = text.slice(i + 1, closeBracket);
            var targetRaw = text.slice(closeBracket + 2, closeParen).trim();
            // Strip optional markdown title "title"
            var spaceIdx = targetRaw.search(/\s+["']/);
            if (spaceIdx !== -1) {
              targetRaw = targetRaw.slice(0, spaceIdx);
            }
            if (targetRaw.charAt(0) === "<" && targetRaw.charAt(targetRaw.length - 1) === ">") {
              targetRaw = targetRaw.slice(1, -1);
            }
            out += renderLinkHtml(labelRaw, targetRaw);
            i = closeParen + 1;
            continue;
          }
        }
      }

      // Autolinks (http://, https://, file://)
      if (
        !insideLink &&
        (text.startsWith("https://", i) ||
          text.startsWith("http://", i) ||
          text.startsWith("file://", i)) &&
        (i === 0 || /[\s(<\[{:;,"']/.test(text.charAt(i - 1)))
      ) {
        var urlEnd = i;
        while (urlEnd < n && !/[\s<>"'`]/.test(text.charAt(urlEnd))) {
          urlEnd++;
        }
        // Trim trailing sentence punctuation
        while (urlEnd > i && ".,;:!?)".indexOf(text.charAt(urlEnd - 1)) !== -1) {
          urlEnd--;
        }
        var autoUrl = text.slice(i, urlEnd);
        if (autoUrl.length > 8) {
          out += renderLinkHtml(autoUrl, autoUrl);
          i = urlEnd;
          continue;
        }
      }

      // Bold **...** or __...__
      if ((ch === "*" || ch === "_") && text.charAt(i + 1) === ch) {
        var marker2 = ch + ch;
        var close2 = text.indexOf(marker2, i + 2);
        if (close2 > i + 2 && text.charAt(i + 2) !== " ") {
          out += "<strong>" + renderInline(text.slice(i + 2, close2), insideLink) + "</strong>";
          i = close2 + 2;
          continue;
        }
      }

      // Strikethrough ~~...~~
      if (ch === "~" && text.charAt(i + 1) === "~") {
        var closeS = text.indexOf("~~", i + 2);
        if (closeS > i + 2 && text.charAt(i + 2) !== " ") {
          out += "<del>" + renderInline(text.slice(i + 2, closeS), insideLink) + "</del>";
          i = closeS + 2;
          continue;
        }
      }

      // Italic *...* or _..._
      if (ch === "*" || ch === "_") {
        var prev = i === 0 ? " " : text.charAt(i - 1);
        var nextCh = text.charAt(i + 1);
        var wordBoundaryOk = ch === "*" || !isWordPart(prev);
        if (wordBoundaryOk && nextCh && nextCh !== " " && nextCh !== ch) {
          var close1 = -1;
          for (var c = i + 1; c < n; c++) {
            if (text.charAt(c) === "\\" && c + 1 < n) {
              c++;
              continue;
            }
            if (
              text.charAt(c) === ch &&
              text.charAt(c - 1) !== " " &&
              (ch === "*" || c + 1 >= n || !isWordPart(text.charAt(c + 1)))
            ) {
              close1 = c;
              break;
            }
          }
          if (close1 > i + 1) {
            out += "<em>" + renderInline(text.slice(i + 1, close1), insideLink) + "</em>";
            i = close1 + 1;
            continue;
          }
        }
      }

      out += escapeHtml(ch);
      i++;
    }

    return out;
  }

  function splitTableRow(line) {
    var s = line.trim();
    if (s.charAt(0) === "|") s = s.slice(1);
    if (s.charAt(s.length - 1) === "|") s = s.slice(0, -1);

    var cells = [];
    var cur = "";
    var inCode = false;
    for (var i = 0; i < s.length; i++) {
      var ch = s.charAt(i);
      if (ch === "\\" && i + 1 < s.length && s.charAt(i + 1) === "|") {
        cur += "|";
        i++;
        continue;
      }
      if (ch === "`") {
        inCode = !inCode;
        cur += ch;
        continue;
      }
      if (ch === "|" && !inCode) {
        cells.push(cur.trim());
        cur = "";
        continue;
      }
      cur += ch;
    }
    cells.push(cur.trim());
    return cells;
  }

  function isTableDelimiter(line) {
    if (!line || line.indexOf("-") === -1 || line.indexOf("|") === -1) return false;
    var trimmed = line.trim();
    return /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/.test(trimmed) ||
      /^\|\s*:?-{2,}:?\s*\|$/.test(trimmed);
  }

  function isListLine(line) {
    return /^([ \t]*)([-*+]|\d+\.)[ \t]+(.*)$/.exec(line);
  }

  function isHrLine(line) {
    return /^[ ]{0,3}(?:(\*[ \t]*){3,}|(-[ \t]*){3,}|(_[ \t]*){3,})$/.test(line);
  }

  function isHeadingLine(line) {
    return /^[ ]{0,3}(#{1,6})[ \t]+(.*)$/.exec(line);
  }

  function renderProseBlocks(rawProse) {
    if (!rawProse) return "";
    var lines = rawProse.replace(/\r\n?/g, "\n").split("\n");
    var html = [];
    var i = 0;
    var n = lines.length;

    while (i < n) {
      var line = lines[i];

      // Skip blank lines
      if (!line.trim()) {
        i++;
        continue;
      }

      // Horizontal rule
      if (isHrLine(line)) {
        html.push("<hr>");
        i++;
        continue;
      }

      // Headings (h1-h4)
      var hMatch = isHeadingLine(line);
      if (hMatch) {
        var lvl = Math.min(4, hMatch[1].length);
        var headingText = hMatch[2].replace(/[ \t]+#+[ \t]*$/, "");
        html.push("<h" + lvl + ">" + renderInline(headingText, false) + "</h" + lvl + ">");
        i++;
        continue;
      }

      // Blockquote
      if (/^[ ]{0,3}>/.test(line)) {
        var qLines = [];
        while (i < n && /^[ ]{0,3}>/.test(lines[i])) {
          qLines.push(lines[i].replace(/^[ ]{0,3}>[ ]?/, ""));
          i++;
        }
        html.push("<blockquote>" + renderProseBlocks(qLines.join("\n")) + "</blockquote>");
        continue;
      }

      // GFM Table
      if (
        line.indexOf("|") !== -1 &&
        i + 1 < n &&
        isTableDelimiter(lines[i + 1])
      ) {
        var headerCells = splitTableRow(line);
        var delimCells = splitTableRow(lines[i + 1]);
        var aligns = delimCells.map(function (cell) {
          var c = cell.trim();
          if (c.charAt(0) === ":" && c.charAt(c.length - 1) === ":") return "center";
          if (c.charAt(c.length - 1) === ":") return "right";
          return "";
        });
        i += 2;
        var tbodyRows = [];
        while (i < n && lines[i].trim() && lines[i].indexOf("|") !== -1) {
          tbodyRows.push(splitTableRow(lines[i]));
          i++;
        }
        var tbl = ['<div class="md-table-wrap"><table class="md-table"><thead><tr>'];
        for (var h = 0; h < headerCells.length; h++) {
          var hStyle = aligns[h] ? ' style="text-align:' + aligns[h] + '"' : "";
          tbl.push('<th dir="auto"' + hStyle + ">" + renderInline(headerCells[h], false) + "</th>");
        }
        tbl.push("</tr></thead>");
        if (tbodyRows.length) {
          tbl.push("<tbody>");
          for (var r = 0; r < tbodyRows.length; r++) {
            tbl.push("<tr>");
            var row = tbodyRows[r];
            for (var cIdx = 0; cIdx < headerCells.length; cIdx++) {
              var cStyle = aligns[cIdx] ? ' style="text-align:' + aligns[cIdx] + '"' : "";
              tbl.push('<td dir="auto"' + cStyle + ">" + renderInline(row[cIdx] || "", false) + "</td>");
            }
            tbl.push("</tr>");
          }
          tbl.push("</tbody>");
        }
        tbl.push("</table></div>");
        html.push(tbl.join(""));
        continue;
      }

      // Lists (unordered / ordered / task)
      var lMatch = isListLine(line);
      if (lMatch) {
        var isOrdered = /\d+\./.test(lMatch[2]);
        var items = [];
        var hasTask = false;
        while (i < n) {
          var cur = lines[i];
          var curMatch = isListLine(cur);
          if (!curMatch) break;
          var curOrdered = /\d+\./.test(curMatch[2]);
          if (curOrdered !== isOrdered && curMatch[1].length === 0) break;
          var rawItem = curMatch[3];
          var taskMatch = /^\[([ xX])\][ \t]+(.*)$/.exec(rawItem);
          if (taskMatch) {
            hasTask = true;
            var checked = taskMatch[1].toLowerCase() === "x";
            items.push(
              '<li class="md-task-item"><span class="md-task-box' +
                (checked ? " is-checked" : "") +
                '" aria-hidden="true">' +
                (checked ? "&#10003;" : "") +
                "</span><span>" +
                renderInline(taskMatch[2], false) +
                "</span></li>"
            );
          } else {
            items.push("<li>" + renderInline(rawItem, false) + "</li>");
          }
          i++;
        }
        var tag = isOrdered ? "ol" : "ul";
        var cls = hasTask && !isOrdered ? ' class="md-task-list"' : "";
        html.push("<" + tag + cls + ">" + items.join("") + "</" + tag + ">");
        continue;
      }

      // Paragraph (stops before another block starter)
      var pLines = [];
      while (i < n) {
        var pLine = lines[i];
        if (!pLine.trim()) break;
        if (
          pLines.length > 0 &&
          (isHrLine(pLine) ||
            isHeadingLine(pLine) ||
            /^[ ]{0,3}>/.test(pLine) ||
            isListLine(pLine) ||
            (pLine.indexOf("|") !== -1 && i + 1 < n && isTableDelimiter(lines[i + 1])))
        ) {
          break;
        }
        pLines.push(pLine);
        i++;
      }
      var renderedLines = pLines.map(function (pl) {
        return renderInline(pl, false);
      });
      html.push("<p>" + renderedLines.join("<br>") + "</p>");
    }

    return html.join("");
  }

  function renderHtml(text) {
    var segments = splitSegments(text);
    if (!segments.length) return "";
    var out = [];
    for (var i = 0; i < segments.length; i++) {
      var seg = segments[i];
      if (seg.type === "code") {
        var langLabel = escapeHtml(seg.lang || "text");
        var highlighted = highlightCode(seg.content, seg.lang);
        out.push(
          '<div class="md-code-block">' +
            '<div class="md-code-header"><span class="md-code-lang">' +
            langLabel +
            "</span></div>" +
            '<div class="md-code-scroll"><pre class="md-code-pre" dir="ltr"><code>' +
            highlighted +
            "</code></pre></div></div>"
        );
      } else {
        var proseHtml = renderProseBlocks(seg.content);
        if (proseHtml) out.push(proseHtml);
      }
    }
    return out.join("");
  }

  /* ========================================================================
     5. DOM Builders (Clipboard Copy + Safe File Link Handlers)
     ======================================================================== */

  function copyText(str) {
    if (
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      return navigator.clipboard.writeText(str).catch(function () {
        return fallbackCopy(str);
      });
    }
    return fallbackCopy(str);
  }

  function fallbackCopy(str) {
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement("textarea");
        ta.value = str;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand("copy");
        document.body.removeChild(ta);
        if (ok) resolve();
        else reject(new Error("Copy failed"));
      } catch (err) {
        reject(err);
      }
    });
  }

  function createCodeBlock(code, lang) {
    var cleanCode = redactSecrets(code == null ? "" : String(code));
    var cleanLang = String(lang || "text").trim().toLowerCase() || "text";

    var wrapper = document.createElement("div");
    wrapper.className = "md-code-block";

    var header = document.createElement("div");
    header.className = "md-code-header";

    var langEl = document.createElement("span");
    langEl.className = "md-code-lang";
    langEl.textContent = cleanLang;

    var copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "md-copy-btn";
    copyBtn.setAttribute("aria-label", "Copy code");
    copyBtn.innerHTML = COPY_ICON_SVG + "<span>Copy</span>";

    var copyTimer = null;
    copyBtn.addEventListener("click", function () {
      copyText(cleanCode)
        .then(function () {
          copyBtn.classList.add("is-copied");
          copyBtn.innerHTML = CHECK_ICON_SVG + "<span>Copied</span>";
          if (copyTimer) clearTimeout(copyTimer);
          copyTimer = setTimeout(function () {
            copyBtn.classList.remove("is-copied");
            copyBtn.innerHTML = COPY_ICON_SVG + "<span>Copy</span>";
          }, 1600);
        })
        .catch(function () {
          copyBtn.classList.remove("is-copied");
          copyBtn.innerHTML = COPY_ICON_SVG + "<span>Failed</span>";
          if (window.TCC && window.TCC.dom && typeof window.TCC.dom.toast === "function") {
            window.TCC.dom.toast("Clipboard copy blocked by browser context", "warning");
          }
          if (copyTimer) clearTimeout(copyTimer);
          copyTimer = setTimeout(function () {
            copyBtn.innerHTML = COPY_ICON_SVG + "<span>Copy</span>";
          }, 1600);
        });
    });

    header.appendChild(langEl);
    header.appendChild(copyBtn);

    var scroller = document.createElement("div");
    scroller.className = "md-code-scroll";

    var pre = document.createElement("pre");
    pre.className = "md-code-pre";
    pre.setAttribute("dir", "ltr");

    var codeEl = document.createElement("code");
    codeEl.innerHTML = highlightCode(cleanCode, cleanLang);

    pre.appendChild(codeEl);
    scroller.appendChild(pre);
    wrapper.appendChild(header);
    wrapper.appendChild(scroller);
    return wrapper;
  }

  function renderInto(container, text, onFileLink) {
    if (!container) return;
    while (container.firstChild) container.removeChild(container.firstChild);

    var segments = splitSegments(text);
    for (var i = 0; i < segments.length; i++) {
      var seg = segments[i];
      if (seg.type === "code") {
        container.appendChild(createCodeBlock(seg.content, seg.lang));
      } else {
        var proseHtml = renderProseBlocks(seg.content);
        if (!proseHtml) continue;
        var proseEl = document.createElement("div");
        proseEl.className = "md-prose";
        proseEl.setAttribute("dir", "auto");
        proseEl.innerHTML = proseHtml;
        var fileLinks = proseEl.querySelectorAll("[data-file-link]");
        for (var j = 0; j < fileLinks.length; j++) {
          (function (linkEl) {
            linkEl.addEventListener("click", function (ev) {
              var url = linkEl.getAttribute("data-file-link");
              if (!url) return;
              ev.preventDefault();
              if (typeof onFileLink === "function") {
                onFileLink(url);
              } else if (
                root.TCC &&
                root.TCC.api &&
                typeof root.TCC.api.openFileLink === "function"
              ) {
                root.TCC.api.openFileLink(url);
              }
            });
          })(fileLinks[j]);
        }
        container.appendChild(proseEl);
      }
    }
  }

  var api = {
    splitSegments: splitSegments,
    escapeHtml: escapeHtml,
    redactSecrets: redactSecrets,
    sanitizeUrl: sanitizeUrl,
    highlightCode: highlightCode,
    renderHtml: renderHtml,
    render: renderHtml,
    createCodeBlock: createCodeBlock,
    renderInto: renderInto,
    copyText: copyText,
  };

  if (typeof window !== "undefined") {
    window.TCC = window.TCC || {};
    window.TCC.md = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
