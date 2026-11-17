// Ввод результатов оператором: сохранение при уходе из поля, ввод не теряется, пока сохраняется соседнее поле.
(function () {
  // Enter на телефоне («Готово», «Далее»): уходим из поля — срабатывает сохранение
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    var el = e.target;
    if (el.id === "op-new-height") {
      e.preventDefault();
      var add = document.getElementById("op-add-height");
      if (add) add.click();
      return;
    }
    if (el.tagName === "INPUT" && el.closest(".op-card")) { e.preventDefault(); el.blur(); }
  });

  // Выбрали статус (DNS, DNF, DQ, NM) или клетку высоты: снимаем фокус со списка. Иначе после сохранения
  // карточка приходит заново, htmx возвращает фокус на тот же список, и телефон открывает его ещё раз
  document.addEventListener("change", function (e) {
    if (e.target.tagName === "SELECT" && e.target.closest(".op-card")) e.target.blur();
  });

  // Пока сохраняется одно поле, оператор уже печатает в другом той же карточки: карточка придёт с сервера заново,
  // поэтому набранное в активном поле переносим в новую карточку
  // «Все попытки» / «Все высоты»: раскрытые остаются раскрытыми после сохранения этого спортсмена;
  // начали вводить другому — у остальных сворачиваем
  document.body.addEventListener("htmx:beforeRequest", function (e) {
    var card = e.detail.elt && e.detail.elt.closest && e.detail.elt.closest(".op-card");
    if (!card) return;
    document.querySelectorAll(".op-card details.op-all[open]").forEach(function (d) {
      if (!card.contains(d)) d.open = false;
    });
  });
  var openCards = [];
  document.body.addEventListener("htmx:beforeSwap", function (e) {
    var target = e.detail.target;
    openCards = [];
    if (!target || !target.querySelectorAll) return;
    var cards = target.classList && target.classList.contains("op-card") ? [target] : target.querySelectorAll(".op-card");
    cards.forEach(function (card) {
      var d = card.querySelector("details.op-all");
      if (d && d.open && card.id) openCards.push(card.id);
    });
  });
  document.body.addEventListener("htmx:afterSwap", function () {
    openCards.forEach(function (id) {
      var card = document.getElementById(id);
      var d = card && card.querySelector("details.op-all");
      if (d) d.open = true;
    });
    openCards = [];
  });

  var typing = null;
  document.body.addEventListener("htmx:beforeSwap", function () {
    var el = document.activeElement;
    if (el && (el.tagName === "SELECT" || el.tagName === "BUTTON")) { el.blur(); typing = null; return; }
    typing = (el && el.tagName === "INPUT" && el.id) ? {id: el.id, value: el.value,
      start: el.selectionStart, end: el.selectionEnd} : null;
  });
  document.body.addEventListener("htmx:afterSwap", function () {
    if (!typing) return;
    var el = document.getElementById(typing.id);
    if (el && el.tagName === "INPUT" && el.value !== typing.value) {
      el.value = typing.value;
      el.focus();
      try { el.setSelectionRange(typing.start, typing.end); } catch (err) { /* type=number */ }
    }
    typing = null;
  });
})();

// Ввод с нескольких устройств: другой оператор, секретарь или Lynx что-то сохранил — экран вида обновляется сам.
// Пока оператор печатает в поле, обновление ждёт, чтобы не сбить ввод.
(function () {
  var body = document.getElementById("op-body");
  if (!body || !window.htmx) return;
  var url = body.dataset.refresh, pending = false, timer = null, wsOk = false;

  function busy() {
    var el = document.activeElement;
    return el && body.contains(el) && (el.tagName === "INPUT" || el.tagName === "SELECT");
  }
  function refresh() {
    timer = null;
    if (busy()) { pending = true; return; }
    pending = false;
    htmx.ajax("GET", url, { target: "#op-body", swap: "innerHTML", headers: { "X-Background": "1" } })
      .catch(function () { /* нет связи: обновится по следующему сигналу */ });
  }
  function later(ms) { if (!timer) timer = setTimeout(refresh, ms); }

  body.addEventListener("focusout", function () { if (pending) later(600); });

  function connect() {
    if (!body.dataset.ws || !window.WebSocket) return;
    var ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + body.dataset.ws);
    ws.onopen = function () { wsOk = true; };
    ws.onmessage = function (e) {
      try { if (JSON.parse(e.data).t !== "tables") return; } catch (err) { return; }
      later(700);           // собственное сохранение тоже приходит сигналом: даём ответу лечь первым
    };
    ws.onclose = function () { wsOk = false; setTimeout(connect, 3000); };
  }
  connect();
  setInterval(function () { if (!wsOk) later(0); }, 15000);   // без WebSocket — раз в 15 секунд
})();
