"""Страницы второго фактора: настройка кода из приложения и ввод кода после пароля."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .services import throttle
from .services import totp
from .services import two_factor as tf


def _next(request) -> str:
    nxt = request.POST.get("next") or request.GET.get("next") or "/"
    return nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()) else "/"


@login_required
def setup(request):
    user = request.user
    state = tf.get(user)
    ctx = {"needs": tf.needs(user), "on": bool(state and state.active), "enforced": tf.enforced()}
    action = request.POST.get("action") if request.method == "POST" else None
    if ctx["on"] and not request.session.get(tf.SESSION_KEY) == user.pk:
        return redirect("two_factor_verify")
    if action == "start" and not ctx["on"]:
        state = tf.start(user)
        ctx.update(secret=state.secret, uri=totp.uri(state.secret, user.username))
    elif action == "confirm" and not ctx["on"]:
        codes = tf.confirm(user, request.POST.get("code", ""))
        if codes is None:
            state = tf.get(user)
            messages.error(request, "Код не подошёл. Проверьте время на телефоне и введите свежий код.")
            if state:
                ctx.update(secret=state.secret, uri=totp.uri(state.secret, user.username))
        else:
            request.session[tf.SESSION_KEY] = user.pk
            ctx.update(on=True, codes=codes)
    elif action == "codes" and ctx["on"]:
        if tf.check(user, request.POST.get("code", "")):
            state.refresh_from_db()
            codes = totp.new_backup_codes()
            state.backup_hashes = [totp.hash_code(c, str(user.pk)) for c in codes]
            state.save(update_fields=["backup_hashes"])
            ctx["codes"] = codes
        else:
            messages.error(request, "Код не подошёл.")
    elif action == "disable" and ctx["on"]:
        if tf.check(user, request.POST.get("code", "")):
            tf.disable(user)
            request.session.pop(tf.SESSION_KEY, None)
            messages.success(request, "Вход по коду отключён.")
            return redirect("two_factor")
        messages.error(request, "Код не подошёл.")
    if ctx["on"]:
        ctx["left"] = len(tf.get(user).backup_hashes)
    return render(request, "accounts/two_factor.html", ctx)


@login_required
def verify(request):
    user = request.user
    if not tf.is_on(user) or request.session.get(tf.SESSION_KEY) == user.pk:
        return redirect(_next(request))
    ip = throttle.client_ip(request)
    key = f"2fa:{user.username}"
    error = ""
    if request.method == "POST":
        if throttle.blocked(ip, key):
            error = throttle.MESSAGE
        elif tf.check(user, request.POST.get("code", "")):
            throttle.succeeded(ip, key)
            request.session[tf.SESSION_KEY] = user.pk
            response = redirect(_next(request))
            if request.POST.get("remember"):
                token = tf.remember(user, request.META.get("HTTP_USER_AGENT", ""))
                response.set_cookie(tf.COOKIE, token, max_age=tf.REMEMBER_DAYS * 86400, httponly=True,
                                    secure=request.is_secure(), samesite="Lax")
            return response
        else:
            throttle.failed(ip, key)
            error = "Код не подошёл. Введите свежий код из приложения или один из запасных кодов."
    return render(request, "accounts/two_factor_verify.html", {"error": error, "next": _next(request)})
