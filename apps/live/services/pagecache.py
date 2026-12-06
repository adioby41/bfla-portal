"""Кеш готовых страниц для гостей: в часы соревнований одни и те же страницы открывают сотни зрителей.

Страница считается один раз на версию данных и окно времени. Пока свежую считает один запрос, остальные получают
предыдущую (с заголовком X-Online-Stale, онлайн через секунду спрашивает ещё раз), а не считают её одновременно.

Кешируется только то, что одинаково у всех гостей: GET без входа и без всплывающих сообщений. CSRF-токен в полной
странице у каждого посетителя свой: в готовую страницу подставляется токен этого посетителя."""

from __future__ import annotations

import re
import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.middleware.csrf import get_token

# {"X-CSRFToken": "..."} в <body> и скрытые поля форм
CSRF_RE = re.compile(rb'("X-CSRFToken": "|name="csrfmiddlewaretoken" value=")[A-Za-z0-9]{32,64}(")')


def cacheable(request) -> bool:
    if not getattr(settings, "GUEST_PAGE_CACHE", True):     # в тестах выключен, кроме тестов самого кеша
        return False
    if request.method != "GET" or request.user.is_authenticated:
        return False
    if "messages" in request.COOKIES:
        return False
    session = getattr(request, "session", None)
    try:
        if session is not None and session.get("_messages"):
            return False
    except Exception:  # noqa: BLE001
        return False
    return True


def with_token(request, content: bytes) -> bytes:
    """Готовая страница с CSRF-токеном этого посетителя (и куки для него, как при обычном показе)."""
    if b"csrf" not in content.lower():
        return content
    token = get_token(request).encode()
    return CSRF_RE.sub(lambda m: m.group(1) + token + m.group(2), content)


def respond(request, content: bytes, stale: bool = False) -> HttpResponse:
    response = HttpResponse(with_token(request, content), content_type="text/html; charset=utf-8")
    if stale:
        response["X-Online-Stale"] = "1"
    return response


def online_mark() -> str:
    """Какие соревнования сейчас с кнопкой «Онлайн» в шапке: кнопка появляется и исчезает по расписанию,
    и готовая страница с прежней шапкой не должна жить дольше этого.
    Считается раз в 10 секунд, а не на каждый запрос из кеша."""
    from apps.accounts.context_processors import online_now

    try:
        mark = cache.get("pc:online-mark")
        if mark is None:
            mark = "-".join(str(c.pk) for c in online_now())
            cache.set("pc:online-mark", mark, 10)
        return mark
    except Exception:  # noqa: BLE001
        return ""


def guest_cache(version=None, window: int = 10, keep: int = 60):
    """Декоратор вьюхи. version(request, *args, **kwargs) -> строка версии данных (или None: без версии).
    window: окно времени в секундах, через которое страница считается заново даже без изменений."""

    def wrap(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            if not cacheable(request):
                return view(request, *args, **kwargs)
            hx = "hx" if request.headers.get("HX-Request") else "full"
            path = request.get_full_path()
            ver = f"{version(request, *args, **kwargs) if version else ''}.{int(time.time() // window)}"
            mark = online_mark()
            if mark:
                ver += f".on{mark}"
            key, last_key, lock = f"pc:{ver}:{hx}:{path}", f"pc:last:{hx}:{path}", f"pc:lock:{ver}:{hx}:{path}"
            try:
                hit = cache.get(key)
                if hit is not None:
                    return respond(request, hit)
                if not cache.add(lock, 1, 15):
                    last = cache.get(last_key)
                    if last is not None:
                        return respond(request, last, stale=True)
            except Exception:  # noqa: BLE001  Redis недоступен: считаем как обычно
                return view(request, *args, **kwargs)
            response = view(request, *args, **kwargs)
            if response.status_code == 200 and not response.streaming and not response.has_header("Location"):
                try:
                    cache.set(key, response.content, keep)
                    cache.set(last_key, response.content, 600)
                except Exception:  # noqa: BLE001
                    pass
            return response
        return inner
    return wrap


TAG_WINDOW = 15     # метка меняется хотя бы раз в 15 секунд: статусы по времени («Идёт» → «Неофициально») доходят сами


def unchanged(tag):
    """Декоратор вьюхи для обновлений онлайна (HTMX). tag(request, *args, **kwargs) -> строка версии данных.

    Ответ несёт метку X-Online-Tag, браузер присылает её обратно в X-Online-Have. Метка та же — данных новых нет:
    ответ 204 за пару миллисекунд, страница у зрителя остаётся как есть (HTMX на 204 ничего не меняет)."""

    def wrap(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            if request.method != "GET" or not request.headers.get("HX-Request"):
                return view(request, *args, **kwargs)
            try:
                data = tag(request, *args, **kwargs)
            except Exception:  # noqa: BLE001
                data = None
            if data is None or data == "":
                return view(request, *args, **kwargs)
            value = f"{data}.{int(time.time() // TAG_WINDOW)}"
            if request.headers.get("X-Online-Have") == value:
                return HttpResponse(status=204)
            response = view(request, *args, **kwargs)
            # предыдущая версия (X-Online-Stale) меткой не помечается: следующий опрос получит свежую
            if response.status_code == 200 and not response.has_header("X-Online-Stale"):
                response["X-Online-Tag"] = value
            return response
        return inner
    return wrap
