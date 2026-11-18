// Операторы: фильтр видов (поиск и плашки), отметить или снять сразу все показанные виды.
(function () {
  "use strict";
  function init() {
    var box = document.getElementById("op-filter");
    var list = document.getElementById("op-events");
    if (!box || !list) return;
    var q = document.getElementById("op-filter-q");
    var count = document.getElementById("op-filter-count");
    var items = Array.prototype.slice.call(list.querySelectorAll(".op-check"));
    var chosen = {};      // фильтр -> набор значений; внутри фильтра «или», между фильтрами «и»

    function visible() { return items.filter(function (el) { return !el.hidden; }); }

    function apply() {
      var words = (q.value || "").toLowerCase().split(/\s+/).filter(Boolean);
      items.forEach(function (el) {
        var text = el.textContent.toLowerCase();
        var ok = words.every(function (w) { return text.indexOf(w) !== -1; });
        Object.keys(chosen).forEach(function (f) {
          if (chosen[f].length && chosen[f].indexOf(el.dataset[f]) === -1) ok = false;
        });
        el.hidden = !ok;
      });
      var checked = items.filter(function (el) { return el.querySelector("input").checked; }).length;
      count.textContent = "Показано " + visible().length + " из " + items.length +
        " · отмечено " + checked + (checked ? "" : " (все виды)");
    }

    box.addEventListener("click", function (ev) {
      var chip = ev.target.closest(".chip");
      if (chip) {
        var f = chip.dataset.f, v = chip.dataset.v;
        chosen[f] = chosen[f] || [];
        var i = chosen[f].indexOf(v);
        if (i === -1) chosen[f].push(v); else chosen[f].splice(i, 1);
        chip.classList.toggle("on", i === -1);
        apply();
        return;
      }
      var id = ev.target.id;
      if (id === "op-filter-check" || id === "op-filter-uncheck") {
        visible().forEach(function (el) { el.querySelector("input").checked = id === "op-filter-check"; });
        apply();
      } else if (id === "op-filter-reset") {
        chosen = {};
        q.value = "";
        box.querySelectorAll(".chip.on").forEach(function (c) { c.classList.remove("on"); });
        apply();
      }
    });
    q.addEventListener("input", apply);
    list.addEventListener("change", apply);
    apply();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
