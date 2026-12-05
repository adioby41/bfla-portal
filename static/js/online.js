// Онлайн-результаты: обновление по WebSocket без задержки (опрос раз в 10 секунд, пока связи нет),
// таймер попытки, «Мои спортсмены» (звёздочки хранятся в браузере), фильтры расписания.
(function () {
  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  var FAV_KEY = "bfla-online-fav";
  function favs() {
    try { return JSON.parse(localStorage.getItem(FAV_KEY) || "[]").map(String); } catch (e) { return []; }
  }
  function saveFavs(list) {
    try { localStorage.setItem(FAV_KEY, JSON.stringify(list)); } catch (e) { /* приватный режим */ }
  }

  ready(function () {
    var root = document.getElementById("online-root");
    if (!root) return;
    var status = document.getElementById("live-status");
    var targets = JSON.parse(root.dataset.targets || "{}");
    var pending = {}, retry = 1000, wsOk = false, wasConnected = false;

    // force: спросить без метки (истёк срок плашки, связь вернулась). Иначе сервер, если данные не менялись,
    // отвечает 204 и страница остаётся как есть.
    // Разброс: по сигналу о новом результате обновляются все зрители сразу. Без разброса сотни запросов приходят
    // в одну секунду и стоят в очереди (даже ответ 204 ждал больше секунды). Каждый зритель ждёт случайно 0–1,5 с.
    var SPREAD_MS = 1500;
    function refresh(kind, force) {
      var t = targets[kind];
      if (!t || pending[kind] || !window.htmx) return;
      pending[kind] = true;
      if (force) t.tag = "";
      setTimeout(function () {
        pending[kind] = false;
        // X-Background: при сбое фонового запроса зрителю не показываем окно с ошибкой (см. app.js)
        var headers = { "X-Background": "1" };
        if (t.tag) headers["X-Online-Have"] = t.tag;
        htmx.ajax("GET", t.url, { target: t.target, swap: "innerHTML", headers: headers })
          .catch(function () { /* нет связи: следующий опрос повторит */ });
      }, 150 + Math.floor(Math.random() * SPREAD_MS));
    }
    function refreshAll(force) { Object.keys(targets).forEach(function (k) { refresh(k, force === true); }); }

    // метка данных из ответа: со следующим запросом отправим её обратно
    document.body.addEventListener("htmx:afterRequest", function (e) {
      var xhr = e.detail.xhr, info = e.detail.pathInfo || {};
      if (!xhr || !xhr.getResponseHeader || xhr.status !== 200) return;
      var path = info.requestPath || info.finalRequestPath;
      Object.keys(targets).forEach(function (kind) {
        if (targets[kind].url === path) targets[kind].tag = xhr.getResponseHeader("X-Online-Tag") || "";
      });
    });

    // Сервер ещё считает свежую версию и отдал предыдущую (X-Online-Stale): спрашиваем ещё раз через секунду
    document.body.addEventListener("htmx:afterRequest", function (e) {
      var xhr = e.detail.xhr, info = e.detail.pathInfo || {};
      if (!xhr || !xhr.getResponseHeader || !xhr.getResponseHeader("X-Online-Stale")) return;
      var path = info.requestPath || info.finalRequestPath;
      Object.keys(targets).forEach(function (kind) {
        if (targets[kind].url === path) setTimeout(function () { refresh(kind); }, 1000);
      });
    });

    // таймер попытки идёт сам между пакетами табло
    function showTimer(el, seconds) {
      el.dataset.seconds = seconds;
      el.textContent = Math.floor(seconds / 60) + ":" + ("0" + (seconds % 60)).slice(-2);
    }
    setInterval(function () {
      document.querySelectorAll(".live-timer").forEach(function (el) {
        var s = parseInt(el.dataset.seconds, 10);
        if (!isNaN(s) && s > 0) showTimer(el, s - 1);
      });
    }, 1000);

    function connect() {
      var ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + root.dataset.ws);
      ws.onopen = function () {
        wsOk = true; retry = 1000;
        // связь вернулась после обрыва: сразу подтягиваем то, что пришло, пока её не было
        if (wasConnected) refreshAll(true);
        wasConnected = true;
        if (status) { status.textContent = "● онлайн, без задержки"; status.className = "live-status on"; }
      };
      ws.onmessage = function (e) {
        var m = JSON.parse(e.data);
        if (m.t === "timer") {
          var el = document.querySelector('.live-timer[data-notebook="' + m.n + '"]');
          if (el && m.s !== null) showTimer(el, m.s);
        } else {
          refreshAll();
        }
      };
      ws.onclose = function () {
        wsOk = false;
        if (status) { status.textContent = "○ связь потеряна, обновляю раз в 10 секунд"; status.className = "live-status"; }
        setTimeout(connect, retry); retry = Math.min(retry * 2, 15000);
      };
    }
    if (root.dataset.ws) connect();
    setInterval(function () { if (!wsOk) refreshAll(); }, 10000);
    // забег с результатами висит в «Сейчас идёт» 30 секунд: когда срок выйдет, блок обновится сам
    var holdTimer = null;
    function watchHold() {
      clearTimeout(holdTimer);
      var s = null;
      document.querySelectorAll("[data-refresh-in]").forEach(function (el) {
        var v = parseInt(el.dataset.refreshIn, 10);
        if (isNaN(v)) v = 30;
        if (s === null || v < s) s = v;
      });
      if (s === null) return;
      holdTimer = setTimeout(function () { refreshAll(true); }, s * 1000 + 300);
    }
    document.body.addEventListener("htmx:afterSwap", watchHold);
    watchHold();
    setInterval(refreshAll, 60000);             // статусы по времени: «Идёт» сменяется на «Неофициально»

    // --- мои спортсмены ---
    function paintFavs() {
      var list = favs();
      document.querySelectorAll("[data-fav]").forEach(function (btn) {
        var on = list.indexOf(btn.dataset.fav) >= 0;
        btn.classList.toggle("on", on);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
        btn.textContent = on ? "★" : "☆";
        var row = btn.closest("tr");
        if (row) row.classList.toggle("fav-row", on);
      });
      var counter = document.getElementById("fav-count");
      if (counter) counter.textContent = list.length ? String(list.length) : "";
    }
    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-fav]");
      if (!btn) return;
      e.preventDefault();
      var list = favs(), id = btn.dataset.fav, at = list.indexOf(id);
      if (at >= 0) list.splice(at, 1); else list.push(id);
      saveFavs(list);
      paintFavs();
      applyFilters();
    });

    // --- фильтры расписания ---
    var state = { day: root.dataset.day || "", sex: "", kind: "", mine: false, q: "" };
    var defaultDay = state.day;
    // Фильтры живут в адресе (?day=&sex=&kind=&mine=1&q=): ссылкой можно поделиться, перезагрузка их не сбрасывает
    var params = new URLSearchParams(location.search);
    ["day", "sex", "kind"].forEach(function (key) {
      var value = params.get(key);
      if (value && document.querySelector('[data-filter="' + key + '"][data-value="' + CSS.escape(value) + '"]')) state[key] = value;
    });
    state.mine = params.get("mine") === "1";
    state.q = params.get("q") || "";
    function paintChips() {
      document.querySelectorAll("[data-filter]").forEach(function (b) {
        var key = b.dataset.filter;
        b.classList.toggle("on", key === "mine" ? state.mine : state[key] === b.dataset.value);
      });
    }
    function saveToUrl() {
      var p = new URLSearchParams(location.search);
      [["day", state.day !== defaultDay ? state.day : ""], ["sex", state.sex], ["kind", state.kind],
       ["mine", state.mine ? "1" : ""], ["q", state.q.trim()]].forEach(function (kv) {
        if (kv[1]) p.set(kv[0], kv[1]); else p.delete(kv[0]);
      });
      var qs = p.toString();
      history.replaceState(history.state, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
    }
    function applyFilters() {
      var rows = document.querySelectorAll(".ol-row");
      if (!rows.length) return;
      var list = favs(), q = state.q.trim().toLowerCase(), shown = 0;
      rows.forEach(function (row) {
        var ok = q ? row.dataset.search.indexOf(q) >= 0 : (!state.day || row.dataset.day === state.day);
        if (ok && state.sex) ok = row.dataset.sex === state.sex;
        if (ok && state.kind) ok = row.dataset.kind === state.kind;
        if (ok && state.mine) {
          var ids = (row.dataset.athletes || "").split(",");
          ok = ids.some(function (id) { return list.indexOf(id) >= 0; });
        }
        row.hidden = !ok;
        if (ok) shown++;
        // искали фамилию: под видом показываем, кто из его участников нашёлся; искали сам вид: строку не раскрываем
        var found = row.querySelector(".ol-found");
        if (found) {
          var people = [];
          if (ok && q.length >= 2 && (row.dataset.title || "").indexOf(q) < 0) {
            people = (row.dataset.people || "").split("|").filter(function (n) { return n && n.toLowerCase().indexOf(q) >= 0; });
          }
          found.hidden = !people.length;
          found.textContent = people.slice(0, 8).join(", ") + (people.length > 8 ? " и ещё " + (people.length - 8) : "");
        }
      });
      document.querySelectorAll(".ol-day").forEach(function (group) {
        group.hidden = !group.querySelector(".ol-row:not([hidden])");
      });
      var empty = document.getElementById("ol-empty");
      if (empty) {
        empty.hidden = shown > 0;
        empty.textContent = state.mine && !list.length
          ? "Отметьте спортсменов звёздочкой на странице вида, и здесь останутся только их виды."
          : "Ничего не нашлось.";
      }
    }
    document.querySelectorAll("[data-filter]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var key = btn.dataset.filter;
        if (key === "mine") {
          state.mine = !state.mine;
          btn.classList.toggle("on", state.mine);
        } else {
          state[key] = btn.dataset.value;
          document.querySelectorAll('[data-filter="' + key + '"]').forEach(function (b) {
            b.classList.toggle("on", b === btn);
          });
        }
        applyFilters();
        saveToUrl();
      });
    });
    var search = document.getElementById("online-search");
    if (search) {
      search.value = state.q;
      search.addEventListener("input", function () { state.q = search.value; applyFilters(); saveToUrl(); });
    }
    paintChips();

    document.body.addEventListener("htmx:afterSwap", function () { paintFavs(); applyFilters(); });
    paintFavs();
    applyFilters();

    // --- широкие таблицы (высоты, попытки) в узком окне ---
    // Полоса прокрутки у длинной таблицы внизу, за экраном: даём кнопки ◀ ▶ над таблицей и прокрутку
    // перетаскиванием мышью. Позиция прокрутки переживает обновление страницы по WebSocket.
    var scrollKeep = [];
    function wideTables() {
      document.querySelectorAll(".table-scroll").forEach(function (box, i) {
        if (scrollKeep[i]) box.scrollLeft = scrollKeep[i];
        var wide = box.scrollWidth > box.clientWidth + 2;
        box.classList.toggle("is-wide", wide);
        var bar = box.previousElementSibling;
        if (!bar || !bar.classList.contains("scroll-bar")) {
          if (!wide) return;
          bar = document.createElement("div");
          bar.className = "scroll-bar";
          bar.innerHTML = '<span class="muted small">Таблица шире окна</span>' +
            '<button type="button" class="scroll-btn" data-dir="-1" aria-label="Прокрутить влево">◀</button>' +
            '<button type="button" class="scroll-btn" data-dir="1" aria-label="Прокрутить вправо">▶</button>';
          box.parentNode.insertBefore(bar, box);
          bar.addEventListener("click", function (e) {
            var b = e.target.closest(".scroll-btn");
            if (b) box.scrollBy({ left: b.dataset.dir * box.clientWidth * 0.6, behavior: "smooth" });
          });
        }
        bar.hidden = !wide;
        if (box.dataset.drag) return;
        box.dataset.drag = "1";
        var startX = null, startLeft = 0, moved = false;
        box.addEventListener("pointerdown", function (e) {
          if (e.pointerType !== "mouse" || e.button !== 0 || !box.classList.contains("is-wide")) return;
          if (e.target.closest("a, button, input, select, summary")) return;
          startX = e.clientX; startLeft = box.scrollLeft; moved = false;
        });
        window.addEventListener("pointermove", function (e) {
          if (startX === null) return;
          var dx = e.clientX - startX;
          if (!moved && Math.abs(dx) < 4) return;
          moved = true;
          box.classList.add("dragging");
          box.scrollLeft = startLeft - dx;
          e.preventDefault();
        });
        window.addEventListener("pointerup", function () {
          if (startX === null) return;
          startX = null;
          box.classList.remove("dragging");
        });
      });
    }
    document.body.addEventListener("htmx:beforeSwap", function () {
      scrollKeep = Array.prototype.map.call(document.querySelectorAll(".table-scroll"), function (b) { return b.scrollLeft; });
    });
    document.body.addEventListener("htmx:afterSwap", wideTables);
    window.addEventListener("resize", wideTables);
    wideTables();
  });
})();
