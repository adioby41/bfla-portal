"""Формы входа на портал и в админку с ограничением числа попыток."""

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
    pass
