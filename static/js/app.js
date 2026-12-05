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
