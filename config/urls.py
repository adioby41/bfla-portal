from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from apps.accounts import help_views
from apps.accounts import twofa_views
from apps.accounts.forms import LoginForm
from apps.athletes.doc_views import protected_media

# Заголовки, форма входа с лимитом и второй фактор: apps.accounts.admin_site.PortalAdminSite

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="accounts/login.html", authentication_form=LoginForm),
         name="login"),
    path("account/2fa/", twofa_views.setup, name="twofa"),
    path("robots.txt", help_views.robots_txt, name="robots"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("help/<slug:slug>/", help_views.guide, name="help"),
    path("help/<slug:slug>.docx", help_views.guide_docx, name="help_docx"),
    path("", include("apps.competitions.urls")),
    path("", include("apps.entries.urls")),
    path("", include("apps.protocols.urls")),
    path("", include("apps.athletes.urls")),
    path("", include("apps.lynx.urls")),
    path("", include("apps.live.urls")),
    path("", include("apps.analytics.urls")),
    # Загруженные файлы: открытые папки отдаёт Caddy, закрытые (документы, договоры) проверяются здесь
    re_path(r"^media/(?P<path>.+)$", protected_media, name="media"),
]
