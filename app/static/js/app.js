/*
 * DEPLiB — interactive frontend behaviour.
 * Progressive enhancement only: every form here already works as a normal
 * POST + redirect. JS just makes it feel instant (no full page reload) and
 * adds small UX niceties. If JS fails to load, nothing breaks.
 */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    initFlashAutoDismiss();
    initAnimatedCounters();
    initAdminAjaxActions();
    initUserSearch();
  });

  // ---------------------------------------------------------------------
  // Flash messages: fade + auto-dismiss after a few seconds
  // ---------------------------------------------------------------------
  function initFlashAutoDismiss() {
    document.querySelectorAll(".flash").forEach(function (el, i) {
      setTimeout(function () {
        el.style.transition = "opacity .4s ease, transform .4s ease";
        el.style.opacity = "0";
        el.style.transform = "translateY(-6px)";
        setTimeout(function () { el.remove(); }, 400);
      }, 4000 + i * 300);
    });
  }

  function showToast(message, kind) {
    var wrap = document.querySelector(".flashes");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "flashes";
      document.body.insertBefore(wrap, document.querySelector("header.nav").nextSibling);
    }
    var el = document.createElement("div");
    el.className = "flash flash-" + (kind || "info");
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(function () {
      el.style.transition = "opacity .4s ease, transform .4s ease";
      el.style.opacity = "0";
      el.style.transform = "translateY(-6px)";
      setTimeout(function () { el.remove(); }, 400);
    }, 3500);
  }

  // ---------------------------------------------------------------------
  // Stat cards: count up from 0 on load instead of just appearing
  // ---------------------------------------------------------------------
  function initAnimatedCounters() {
    document.querySelectorAll(".stat-card .num[data-count]").forEach(function (el) {
      var target = parseFloat(el.getAttribute("data-count")) || 0;
      var prefix = el.textContent.trim().replace(/[\d,]/g, "").split(/\d/)[0] || "";
      var isMoney = el.textContent.trim().indexOf("₹") === 0;
      var duration = 600;
      var start = null;

      function step(ts) {
        if (!start) start = ts;
        var progress = Math.min((ts - start) / duration, 1);
        var value = Math.floor(progress * target);
        el.textContent = (isMoney ? "₹" : "") + value.toLocaleString("en-IN");
        if (progress < 1) requestAnimationFrame(step);
        else el.textContent = (isMoney ? "₹" : "") + target.toLocaleString("en-IN");
      }
      requestAnimationFrame(step);
    });
  }

  // ---------------------------------------------------------------------
  // Admin panel: approve / reject requests via fetch() instead of a full
  // page reload. Falls back to a normal form submit if fetch fails.
  // ---------------------------------------------------------------------
  function initAdminAjaxActions() {
    document.querySelectorAll("form.js-admin-action").forEach(function (form) {
      function handleSubmit(e) {
        e.preventDefault();
        var btn = form.querySelector("button");
        var originalLabel = btn.textContent;
        btn.disabled = true;
        btn.textContent = "…";

        fetch(form.action, {
          method: "POST",
          headers: { "X-Requested-With": "fetch" },
        })
          .then(function (res) {
            if (!res.ok) throw new Error("Request failed");
            var rowId = form.getAttribute("data-row");
            var row = rowId && document.getElementById(rowId);
            if (row) {
              row.style.transition = "opacity .3s ease, transform .3s ease";
              row.style.opacity = "0";
              row.style.transform = "translateX(12px)";
              setTimeout(function () {
                row.remove();
                var list = document.getElementById("pending-requests");
                if (list && !list.querySelector(".request-row")) {
                  var msg = document.createElement("p");
                  msg.id = "no-pending-msg";
                  msg.style.cssText = "color:var(--text-dim); font-size:0.9rem;";
                  msg.textContent = "No pending requests — you're all caught up.";
                  list.appendChild(msg);
                }
              }, 300);
            }
            showToast(form.getAttribute("data-success-msg") || "Done.", "success");
            btn.disabled = false;
            btn.textContent = originalLabel;
          })
          .catch(function () {
            // Fetch failed (e.g. no network) — fall back to a real submit.
            form.removeEventListener("submit", handleSubmit);
            form.submit();
          });
      }
      form.addEventListener("submit", handleSubmit);
    });
  }

  // ---------------------------------------------------------------------
  // Admin panel: live filter the "All users" table by username/email
  // ---------------------------------------------------------------------
  function initUserSearch() {
    var input = document.getElementById("user-search");
    var table = document.getElementById("users-table");
    if (!input || !table) return;

    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      table.querySelectorAll("tbody tr").forEach(function (row) {
        var haystack = row.getAttribute("data-search") || "";
        row.style.display = haystack.indexOf(q) !== -1 ? "" : "none";
      });
    });
  }
})();
