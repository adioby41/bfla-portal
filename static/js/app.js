// Сообщение, если запрос HTMX не прошёл: иначе кнопки выглядят «замёрзшими»
document.addEventListener("htmx:responseError", function (e) {
  var status = e.detail.xhr ? e.detail.xhr.status : "";
  var text = status === 403 ? "Это действие сейчас недоступно." : "Не удалось сохранить (ошибка " + status + ").";
  alert(text + " Страница будет обновлена.");
  location.reload();
});
document.addEventListener("htmx:sendError", function () {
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
