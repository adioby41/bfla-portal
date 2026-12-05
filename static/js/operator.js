// Ввод результатов оператором: сохранение при уходе из поля, ввод не теряется, пока сохраняется соседнее поле.
(function () {
  // Следующее после el поле по порядку на странице (селектор), пропуская закрытые
  function nextField(el, selector) {
    var all = document.querySelectorAll(selector);
    for (var i = 0; i < all.length; i++) {
      if (all[i] !== el && !all[i].disabled && (el.compareDocumentPosition(all[i]) & Node.DOCUMENT_POSITION_FOLLOWING)) return all[i];
    }
    return null;
  }
  function focusEnd(el) {
    el.focus();
    try { var n = el.value.length; el.setSelectionRange(n, n); } catch (err) { /* type=number */ }
  }

  // После сохранения карточка приходит с сервера заново: куда поставить фокус.
  // focusId — конкретное поле (бег: следующая дорожка), focusNow — поле спортсмена «Сейчас» (техника)
  var focusId = null, focusNow = false, focusTimer = null;
  function want(id, now) {
    focusId = id; focusNow = now;
    clearTimeout(focusTimer);
    focusTimer = setTimeout(function () { focusId = null; focusNow = false; }, 15000);
  }

  // Отправить поле сейчас. Браузер шлёт change только на то, что напечатали руками: значение, перенесённое
  // в пришедшую заново карточку (см. ниже), иначе так и не ушло бы на сервер. Следом браузер может прислать
  // свой change на то же значение — его пропускаем, чтобы не сохранять дважды
  function send(el) {
    el.dataset.sent = el.value;
    if (window.htmx) htmx.trigger(el, "change");
  }
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!e.isTrusted || !t.dataset || t.dataset.sent === undefined) return;
    var dup = t.dataset.sent === t.value;
    delete t.dataset.sent;
    if (dup) e.stopImmediatePropagation();
  }, true);

  // Enter (и «Готово»/«Далее» на телефоне): сохраняем и переходим к следующему спортсмену
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    var el = e.target;
    if (el.id === "op-new-height") {
      e.preventDefault();
      var add = document.getElementById("op-add-height");
      if (add) add.click();
      return;
    }
    if (el.tagName !== "INPUT" || !el.closest(".op-card")) return;
    e.preventDefault();
    var changed = el.value !== el.defaultValue, next = null;
    if (el.classList.contains("op-time-in") || el.closest(".op-wind")) {
      // бег: следующее поле времени ниже (ветер забега — к первой дорожке этого забега)
      next = nextField(el, ".op-time-in");
      if (changed) send(el);
      if (!next) { el.blur(); return; }
      if (changed) want(next.id, false);   // карточка забега придёт заново — вернём фокус сюда
      focusEnd(next);
      return;
    }
    if (el.classList.contains("op-now-wind")) {
      // ветер попытки — к результату той же попытки
      var mark = el.closest(".op-card").querySelector(".op-now-mark");
      if (changed) send(el);
      if (!mark) { el.blur(); return; }
      if (changed) want(mark.id, false);
      focusEnd(mark);
      return;
    }
    if (el.classList.contains("op-now-mark")) {
      if (changed) {
        // попытка уйдёт на сервер, очередь пересчитается — фокус к новому «Сейчас»
        want(null, true);
        send(el);
        el.blur();
      } else {
        // нечего сохранять: просто к следующему спортсмену
        next = nextField(el, ".op-now-mark");
        if (next) focusEnd(next); else el.blur();
      }
      return;
    }
    el.blur();
  });

  // Одна карточка — одно сохранение за раз. Ответ приходит всей карточкой заново: если второе поле ушло, пока
  // летит первое, первый ответ заменяет карточку, ответ второго уже некуда положить, и в поле снова пусто.
  // Поэтому пока карточка сохраняется, следующее поле ждёт и уходит сразу после ответа (из новой карточки)
  var busyCards = {}, waiting = {};
  function cardOf(el) { return el && el.closest ? el.closest(".op-card") : null; }
  function flush(cardId) {
    var list = waiting[cardId] || [];
    delete waiting[cardId];
    list.forEach(function (w) {
      var el = document.getElementById(w.id);
      if (!el || el.disabled) return;
      var card = cardOf(el);
      if (card && window.htmx) htmx.process(card);
      if (el.value !== w.value && document.activeElement !== el) el.value = w.value;
      send(el);
    });
  }
  document.body.addEventListener("htmx:confirm", function (e) {
    var el = e.detail.elt, card = cardOf(el);
    if (!card || !card.id || !el.id || (e.detail.verb || "").toLowerCase() !== "post") return;
    if (!busyCards[card.id]) return;
    e.preventDefault();
    var list = (waiting[card.id] = (waiting[card.id] || []).filter(function (w) { return w.id !== el.id; }));
    list.push({id: el.id, value: el.value});
  });
  document.body.addEventListener("htmx:beforeRequest", function (e) {
    var card = cardOf(e.detail.elt), xhr = e.detail.xhr;
    if (!card || !card.id || !xhr) return;
    var id = card.id;
    busyCards[id] = true;
    xhr.addEventListener("loadend", function () {
      // ответ уже лёг в страницу (htmx меняет карточку сразу при получении)
      setTimeout(function () { delete busyCards[id]; flush(id); }, 0);
    });
  });

  // после «settle»: раньше новое поле ещё не принимает фокус
  document.body.addEventListener("htmx:afterSettle", function (e) {
    if (!focusId && !focusNow) return;
    // фоновое обновление экрана (GET) не считаем: ждём ответ на само сохранение
    var cfg = e.detail.requestConfig;
    if (cfg && cfg.verb && cfg.verb.toLowerCase() !== "post") return;
    var el = null;
    if (focusNow) {
      el = document.querySelector("#op-body .op-card.q-now .op-now-mark") || document.querySelector("#op-body .op-now-mark");
    } else {
      el = document.getElementById(focusId);
    }
    focusId = null; focusNow = false; clearTimeout(focusTimer);
    if (!el || el.disabled) return;
    var active = document.activeElement;
    if (active === el) return;
    // оператор уже сам ушёл в другое поле — не перехватываем
    if (active && active !== document.body && active.tagName === "INPUT") return;
    focusEnd(el);
  });
  ["htmx:responseError", "htmx:sendError"].forEach(function (name) {
    document.body.addEventListener(name, function () { focusNow = false; });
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
    // метка данных вида: если с прошлого раза для этого вида ничего не пришло, сервер ответит 204 и экран не тронет
    var headers = { "X-Background": "1" };
    if (tag) headers["X-Online-Have"] = tag;
    htmx.ajax("GET", url, { target: "#op-body", swap: "innerHTML", headers: headers })
      .catch(function () { /* нет связи: обновится по следующему сигналу */ });
  }
  var tag = "";
  document.body.addEventListener("htmx:afterRequest", function (e) {
    var xhr = e.detail.xhr, info = e.detail.pathInfo || {};
    if (!xhr || xhr.status !== 200 || (info.requestPath || info.finalRequestPath) !== url) return;
    tag = xhr.getResponseHeader("X-Online-Tag") || "";
  });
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
