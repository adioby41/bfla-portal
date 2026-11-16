"""Мелкие правила для всех запросов."""

from django.http import HttpResponseBadRequest
from django.utils.cache import patch_vary_headers


class RequestHygieneMiddleware:
    """Нулевой байт в адресе или форме: PostgreSQL такую строку не принимает, страница падала с ошибкой 500.
    Отвечаем 400 сразу.

    Vary: HX-Request: один адрес отдаёт и страницу, и её фрагмент для HTMX. Без этого заголовка браузер
    по кнопке «Назад» мог показать фрагмент без оформления."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if "%00" in request.META.get("QUERY_STRING", "") or "%00" in request.path_info or "\x00" in request.path_info:
            return HttpResponseBadRequest("Некорректный запрос")
        if request.method == "POST" and request.content_type == "application/x-www-form-urlencoded":
            if b"%00" in request.body or b"\x00" in request.body:
                return HttpResponseBadRequest("Некорректный запрос")
        response = self.get_response(request)
        patch_vary_headers(response, ["HX-Request"])
        return response
