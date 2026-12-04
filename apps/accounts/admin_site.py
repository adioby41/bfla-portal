"""Админка портала: вход с ограничением попыток и вторым фактором (код из приложения)."""

from django.conf import settings
from django.contrib.admin import AdminSite
from django_otp import user_has_device


def admin_allowed(user) -> bool:
    """Сотрудник проходит в админку, если ввёл код второго фактора (когда он включён),
    или фактор у него не включён и это пока не обязательно (DJANGO_ADMIN_2FA_REQUIRED)."""
    if user_has_device(user, confirmed=True):
        return user.is_verified()
    return not settings.ADMIN_2FA_REQUIRED


class PortalAdminSite(AdminSite):
    site_header = "Портал БФЛА"
    site_title = "Портал БФЛА"
    index_title = "Данные портала"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .forms import AdminLoginForm

        self.login_form = AdminLoginForm  # лимит попыток и код второго фактора
        self.login_template = "admin/portal_login.html"

    def has_permission(self, request):
        return super().has_permission(request) and admin_allowed(request.user)
