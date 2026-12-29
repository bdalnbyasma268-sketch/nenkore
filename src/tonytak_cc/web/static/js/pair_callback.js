/* tonytak Control Center — CSP-safe localhost /pair Google Sign-In callback */
(function () {
  "use strict";

  var titleEl = document.getElementById("pair-title");
  var msgEl = document.getElementById("pair-msg");

  function setStatus(title, msg, cls) {
    if (titleEl) titleEl.textContent = title;
    if (msgEl) {
      msgEl.textContent = msg;
      msgEl.className = "pair-msg " + (cls || "");
    }
  }

  var rawHash = (window.location.hash || "").replace(/^#/, "");
  if (!rawHash) {
    setStatus("تعذر إكمال تسجيل الدخول · Sign-In Incomplete", "لم يتم استلام بيانات الربط من جوجل.", "is-err");
    return;
  }

  var params = new URLSearchParams(rawHash);
  var payload = {
    state: params.get("state") || "",
    rt: params.get("rt") || "",
    uid: params.get("uid") || "",
    email: params.get("email") || "",
    name: params.get("name") || "",
    photo: params.get("photo") || "",
  };

  // Scrub credentials from the address bar immediately
  try {
    window.history.replaceState(null, "", "/pair");
  } catch (_) {
    /* ignore */
  }

  fetch("/api/auth/pair-complete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
    .then(function (resp) {
      return resp.json().catch(function () {
        return { ok: false, error: "HTTP " + resp.status };
      });
    })
    .then(function (data) {
      if (data && data.ok) {
        var email = (data.auth && data.auth.user && data.auth.user.email) || payload.email || "";
        setStatus(
          "تم تسجيل الدخول بنجاح ✓ · Signed In",
          "تم ربط البرنامج بحساب " + email + ". يمكنك إغلاق هذه الصفحة والعودة إلى NenKore.",
          "is-ok"
        );
        setTimeout(function () {
          try {
            window.close();
          } catch (_) {
            /* browser may block closing non-script tab */
          }
        }, 1600);
      } else {
        setStatus(
          "فشل ربط الحساب · Pairing Failed",
          (data && data.error) || "انتهت صلاحية الجلسة أو البيانات غير صالحة.",
          "is-err"
        );
      }
    })
    .catch(function (err) {
      setStatus("خطأ في الاتصال · Connection Error", String(err && err.message ? err.message : err), "is-err");
    });
})();
