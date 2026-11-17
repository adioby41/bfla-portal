// Ввод результатов оператором: кнопки X и – в технике, новая высота в высоте и шесте.
(function () {
  // X или прочерк в первую пустую попытку спортсмена
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-fill]");
    if (!btn) return;
    var card = btn.closest("form");
    var inputs = card.querySelectorAll('input[name^="m-"]');
    for (var i = 0; i < inputs.length; i++) {
      if (!inputs[i].value.trim()) { inputs[i].value = btn.dataset.fill; inputs[i].focus(); return; }
    }
  });

  function newHeight() {
    var input = document.getElementById("op-new-height");
    if (!input) return "";
    var v = input.value.trim().replace(",", ".");
    if (!/^\d+(\.\d{1,2})?$/.test(v)) return "";
    if (v.indexOf(".") < 0 && v.length >= 3) v = (parseInt(v, 10) / 100).toFixed(2);   // 185 → 1.85
    return parseFloat(v).toFixed(2);
  }

  // Новая высота: у каждого спортсмена появляется клетка под неё
  document.addEventListener("input", function (e) {
    if (e.target.id !== "op-new-height") return;
    var h = newHeight();
    document.querySelectorAll(".op-att-new").forEach(function (label) {
      label.hidden = !h;
      label.querySelector("[data-new-height]").textContent = h;
    });
  });

  // При сохранении клетка новой высоты уходит вместе с остальными
  document.addEventListener("htmx:configRequest", function (e) {
    var form = e.detail.elt;
    if (!form || !form.hasAttribute || !form.hasAttribute("data-heights")) return;
    var h = newHeight();
    if (!h) return;
    var seen = form.querySelector('input[name^="seen-"]');
    var id = seen ? seen.name.slice(5) : "";
    var cell = form.querySelector("[data-new-cell]");
    e.detail.parameters["heights"] = (e.detail.parameters["heights"] || "") + " " + h;
    if (id && cell && cell.value) e.detail.parameters["h-" + id + "-" + h] = cell.value;
  });
})();
