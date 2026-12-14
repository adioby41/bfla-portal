// Фоновое обновление (онлайн-табло помечает свои запросы заголовком X-Background) о сбое молчит:
// зритель ничего не нажимал, страница сама повторит запрос
function isBackground(e) {
  var config = e.detail && e.detail.requestConfig;
  return !!(config && config.headers && config.headers["X-Background"]);
}

// Сообщение, если запрос HTMX не прошёл: иначе кнопки выглядят «замёрзшими»
document.addEventListener("htmx:responseError", function (e) {
  if (isBackground(e)) return;
  var status = e.detail.xhr ? e.detail.xhr.status : "";
  var text = status === 403 ? "Это действие сейчас недоступно." : "Не удалось сохранить (ошибка " + status + ").";
  alert(text + " Страница будет обновлена.");
  location.reload();
});
document.addEventListener("htmx:sendError", function (e) {
  if (isBackground(e)) return;
  alert("Нет связи с сервером. Проверьте интернет и повторите.");
});

// «+ Добавить» раскрывает виды спортсмена, повторное нажатие («˄ Скрыть») сворачивает их
function togglePick(button) {
  var box = document.getElementById(button.dataset.target);
  if (box.innerHTML.trim()) {
    box.innerHTML = "";
    button.textContent = "+ Добавить";
    return;
  }
  htmx.ajax("GET", button.dataset.url, { target: "#" + button.dataset.target, swap: "innerHTML" }).then(function () {
    button.textContent = "˄ Скрыть";
  });
}

// Телефон: меню в шапке листается вбок — активный пункт сразу виден, а не спрятан за краем
document.addEventListener("DOMContentLoaded", function () {
  var nav = document.querySelector(".site-header .left > .site-nav"), a = nav && nav.querySelector("a.active");
  if (a && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = Math.max(0, a.offsetLeft - nav.offsetLeft - 16);
});

// Бургер-меню шапки на телефоне: открыть/закрыть, закрыть по Esc и по нажатию вне шапки
(function () {
  var header = document.querySelector(".site-header");
  var toggle = header && header.querySelector(".nav-toggle");
  if (!toggle) return;
  function setOpen(open) {
    header.classList.toggle("nav-open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }
  toggle.addEventListener("click", function () { setOpen(!header.classList.contains("nav-open")); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") setOpen(false); });
  document.addEventListener("click", function (e) { if (!header.contains(e.target)) setOpen(false); });
})();

// Просмотр фото (фотофиниш, кадры заступов): ссылка с data-photo открывает снимок поверх страницы.
// Длинный снимок финиша: «По размеру» вписывает в экран, «1:1» — настоящий размер с прокруткой. Стрелки — соседние снимки.
(function () {
  var dlg, img, cap, list = [], pos = 0;
  function build() {
    dlg = document.createElement("dialog");
    dlg.className = "photo-view";
    dlg.innerHTML = '<div class="pv-bar"><span class="pv-cap"></span><span class="pv-n mono"></span>' +
      '<button type="button" class="pv-ovt" aria-pressed="true">Подписи</button><button type="button" class="pv-zoom">1:1</button><a class="pv-orig" target="_blank" rel="noopener">Оригинал</a>' +
      '<button type="button" class="pv-x" aria-label="Закрыть">✕</button></div>' +
      '<div class="pv-body"><button type="button" class="pv-prev" aria-label="Предыдущий">‹</button><div class="pv-scroll"><div class="pv-frame"><img alt=""><div class="pv-ovh"></div></div></div>' +
      '<button type="button" class="pv-next" aria-label="Следующий">›</button></div>';
    document.body.appendChild(dlg);
    img = dlg.querySelector("img");
    cap = dlg.querySelector(".pv-cap");
    dlg.querySelector(".pv-x").onclick = function () { dlg.close(); };
    dlg.querySelector(".pv-zoom").onclick = function () {
      var full = dlg.classList.toggle("pv-full");
      this.textContent = full ? "По размеру" : "1:1";
      fit();
    };
    dlg.querySelector(".pv-ovt").onclick = function () {
      var off = dlg.classList.toggle("pv-noov");
      this.setAttribute("aria-pressed", off ? "false" : "true");
    };
    dlg.querySelector(".pv-prev").onclick = function () { show(pos - 1); };
    dlg.querySelector(".pv-next").onclick = function () { show(pos + 1); };
    dlg.addEventListener("click", function (e) { if (e.target === dlg || e.target.classList.contains("pv-body")) dlg.close(); });
    dlg.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") show(pos - 1);
      if (e.key === "ArrowRight") show(pos + 1);
    });
  }
  // Рамка снимка задаётся явно: наложение меряется от её ширины (cqw), а у такой рамки ширина не берётся от картинки
  function fit() {
    var frame = dlg.querySelector(".pv-frame"), w = img.naturalWidth, h = img.naturalHeight;
    if (!w || !h) return;
    var full = dlg.classList.contains("pv-full");
    var vw = window.innerWidth, vh = window.innerHeight - 56;
    frame.style.width = (full ? w : Math.min(vw, w * vh / h, Math.max(w, vw * 0.6))) + "px";
  }
  window.addEventListener("resize", function () { if (dlg && dlg.open) fit(); });
  function show(i) {
    if (i < 0 || i >= list.length) return;
    pos = i;
    var a = list[i];
    img.onload = fit;
    img.src = a.getAttribute("href");
    img.alt = a.dataset.caption || "Фото";
    cap.textContent = a.dataset.caption || "";
    dlg.querySelector(".pv-orig").href = a.getAttribute("href");
    var holder = dlg.querySelector(".pv-ovh"), tpl = a.querySelector("template.pv-ov");
    holder.innerHTML = "";
    if (tpl) holder.appendChild(tpl.content.cloneNode(true));
    dlg.querySelector(".pv-n").textContent = list.length > 1 ? (i + 1) + " / " + list.length : "";
    dlg.querySelector(".pv-prev").hidden = i === 0;
    dlg.querySelector(".pv-next").hidden = i === list.length - 1;
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-photo]");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    if (!dlg) build();
    var scope = a.closest(".ev-photos, section, details") || document;
    list = Array.prototype.slice.call(scope.querySelectorAll("a[data-photo]"));
    dlg.classList.remove("pv-full");
    dlg.querySelector(".pv-zoom").textContent = "1:1";
    show(Math.max(0, list.indexOf(a)));
    dlg.showModal();
  });
})();
