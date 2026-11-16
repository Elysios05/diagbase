// DiagBase: progressive enhancements only (every action also works without JS).
(function () {
  "use strict";

  // Confirmation dialogs that name what will happen.
  document.addEventListener("submit", function (e) {
    var form = e.target;
    var msg = form.getAttribute && form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  }, true);

  // Example chips fill the question box.
  document.addEventListener("click", function (e) {
    var chip = e.target.closest("[data-fill]");
    if (!chip) return;
    var target = document.querySelector(chip.getAttribute("data-fill"));
    if (target) {
      target.value = chip.getAttribute("data-text") || chip.textContent.trim();
      target.focus();
    }
  });

  // Review keyboard shortcuts: 1–4 pick a decision for the active disagreement,
  // Ctrl+Enter saves.
  function initReview() {
    var form = document.getElementById("form-revue");
    if (!form) return;
    var sets = Array.prototype.slice.call(form.querySelectorAll(".desaccord"));
    var active = 0;
    function activate(i) {
      sets.forEach(function (s, j) { s.classList.toggle("active", j === i); });
      active = i;
    }
    sets.forEach(function (s, i) {
      s.addEventListener("focusin", function () { activate(i); });
      s.addEventListener("click", function () { activate(i); });
    });
    if (sets.length) activate(0);
    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        form.requestSubmit();
        return;
      }
      var tag = (document.activeElement && document.activeElement.tagName) || "";
      if (tag === "INPUT" && document.activeElement.type !== "radio") return;
      if (tag === "TEXTAREA" || tag === "SELECT") return;
      var n = parseInt(e.key, 10);
      if (!sets.length || isNaN(n) || n < 1 || n > 4) return;
      var radios = sets[active].querySelectorAll("input[type=radio]");
      if (radios[n - 1]) {
        radios[n - 1].checked = true;
        if (active + 1 < sets.length) activate(active + 1);
      }
    });
  }
  document.addEventListener("DOMContentLoaded", initReview);
})();
