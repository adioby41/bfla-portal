"""Мелкие правила для всех запросов."""

from django.conf import settings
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


# Откуда странице можно грузить скрипты, стили, шрифты и картинки. Встроенные <script> и onclick в шаблонах
# пока есть, поэтому 'unsafe-inline' для скриптов остаётся; главное здесь: чужие сайты не встраивают портал
# в рамку, формы не уходят на чужой адрес, плагины и <base> запрещены, скрипты только с перечисленных адресов.
YANDEX = "https://mc.yandex.ru https://mc.yandex.by https://mc.yandex.com"
CSP = {
    "default-src": "'self'",
    "script-src": f"'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://yastatic.net {YANDEX}",
    "style-src": "'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src": "'self' https://fonts.gstatic.com data:",
    "img-src": f"'self' data: blob: {YANDEX}",
    "connect-src": f"'self' {{ws}} {YANDEX}",
    "frame-src": f"blob: {YANDEX}",
    "child-src": f"blob: {YANDEX}",
    "worker-src": "'self' blob:",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}


def content_security_policy(host: str, secure: bool) -> str:
    """Политика для страницы на этом адресе. WebSocket онлайна идёт на тот же адрес (ws:// или wss://)."""
    ws = f"{'wss' if secure else 'ws'}://{host}" if host else ""
    return "; ".join(f"{k} {v.replace('{ws}', ws)}".replace("  ", " ") for k, v in CSP.items())


class SecurityHeadersMiddleware:
    """CSP и запрет лишних возможностей браузера для страниц сайта. Ответ, где CSP уже задан, не трогаем."""

    PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Только для страниц: у PDF политика с object-src 'none' не даёт Chrome показать файл
        is_html = response.get("Content-Type", "").startswith("text/html")
        if is_html and "Content-Security-Policy" not in response:
            try:
                host = request.get_host()
            except Exception:  # noqa: BLE001 — чужой Host: ответ уже 400, адрес для WebSocket не нужен
                host = ""
            # DJANGO_CSP_REPORT_ONLY=1 в .env: браузер только пишет нарушения в консоль и ничего не блокирует.
            # Быстрый выключатель, если на соревновании что-то перестанет грузиться (правка .env и перезапуск web).
            header = ("Content-Security-Policy-Report-Only" if settings.CSP_REPORT_ONLY
                      else "Content-Security-Policy")
            response[header] = content_security_policy(host, request.is_secure())
        response.setdefault("Permissions-Policy", self.PERMISSIONS)
        return response


class TwoFactorMiddleware:
    """Второй фактор. Кто его настроил, после пароля вводит код (или заходит с доверенного устройства).
    Пока код не введён, user.two_factor_ok = False, и при включённом TWO_FACTOR_ENFORCE роли председателей,
    членов РКС и администраторов не действуют (services.grants)."""

    EXEMPT = ("/2fa/", "/logout/", "/static/", "/robots.txt", "/favicon")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            from django.shortcuts import redirect
            from django.urls import reverse
            from urllib.parse import quote

            from .services import two_factor as tf

            ok = request.session.get(tf.SESSION_KEY) == user.pk
            if not ok and tf.is_on(user):
                if tf.trusted(user, request.COOKIES.get(tf.COOKIE)):
                    request.session[tf.SESSION_KEY] = user.pk
                    ok = True
                elif not request.path.startswith(self.EXEMPT):
                    return redirect(reverse("two_factor_verify") + "?next=" + quote(request.get_full_path()))
            user.two_factor_ok = ok
        return self.get_response(request)
