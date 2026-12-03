"""Формы входа на портал и в админку с ограничением числа попыток."""

from django import forms
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .services import throttle


class ThrottledLoginMixin:
    throttled = False

    def clean(self):
        ip = throttle.client_ip(self.request) if self.request else ""
        username = str(self.data.get("username", ""))
        if throttle.blocked(ip, username):
            self.throttled = True
            raise ValidationError(throttle.MESSAGE, code="throttled")
        try:
            data = super().clean()
        except ValidationError:
            throttle.failed(ip, username)
            raise
        throttle.succeeded(ip, username)
        return data


class LoginForm(ThrottledLoginMixin, AuthenticationForm):
    pass


class AdminLoginForm(ThrottledLoginMixin, AdminAuthenticationForm):
    """Вход в админку. Если у сотрудника включён второй фактор, нужен ещё код из приложения."""

    otp_token = forms.CharField(label="Код из приложения", required=False, max_length=8,
                                widget=forms.TextInput(attrs={"autocomplete": "one-time-code",
                                                              "inputmode": "numeric"}))

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        from django_otp import DEVICE_ID_SESSION_KEY, match_token, user_has_device

        if user_has_device(user, confirmed=True):
            token = (self.data.get("otp_token") or "").strip().replace(" ", "")
            device = match_token(user, token) if token else None
            if device is None:
                raise forms.ValidationError(
                    "Нужен верный код из приложения-аутентификатора." if token else
                    "Введите код из приложения-аутентификатора.", code="otp")
            # Сессия ещё гостевая: django.contrib.auth.login() сохранит этот ключ при входе
            self.request.session[DEVICE_ID_SESSION_KEY] = device.persistent_id
        elif settings.ADMIN_2FA_REQUIRED:
            raise forms.ValidationError(
                "Для админки нужен второй фактор. Войдите на портал и включите его на странице /account/2fa/.",
                code="otp_required")
