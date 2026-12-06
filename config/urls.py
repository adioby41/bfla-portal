from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from apps.accounts import help_views, role_views, two_factor_views
from apps.accounts.forms import AdminLoginForm, LoginForm
from apps.athletes.doc_views import protected_media

admin.site.site_header = "Портал БФЛА"
admin.site.site_title = "Портал БФЛА"
admin.site.index_title = "Данные портала"
admin.site.login_form = AdminLoginForm  # ограничение попыток входа

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="accounts/login.html", authentication_form=LoginForm),
         name="login"),
    path("robots.txt", help_views.robots_txt, name="robots"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/reset/", auth_views.PasswordResetView.as_view(
        template_name="accounts/password_reset.html", email_template_name="accounts/password_reset_email.txt",
        subject_template_name="accounts/password_reset_subject.txt"), name="password_reset"),
    path("password/reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/password_reset_done.html"), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/password_reset_confirm.html"), name="password_reset_confirm"),
    path("password/reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/password_reset_complete.html"), name="password_reset_complete"),
    path("help/<slug:slug>/", help_views.guide, name="help"),
    path("help/<slug:slug>.docx", help_views.guide_docx, name="help_docx"),
    path("", include("apps.competitions.urls")),
    path("", include("apps.entries.urls")),
    path("", include("apps.protocols.urls")),
    path("", include("apps.athletes.urls")),
    path("", include("apps.lynx.urls")),
    path("", include("apps.live.urls")),
    path("", include("apps.analytics.urls")),
    path("", include("apps.people.urls")),
    path("", include("apps.judging.urls")),
    path("federation/roles/", role_views.roles, name="roles"),
    path("2fa/", two_factor_views.setup, name="two_factor"),
    path("2fa/verify/", two_factor_views.verify, name="two_factor_verify"),
    path("federation/roles/<int:pk>/revoke/", role_views.revoke, name="roles_revoke"),
    # Загруженные файлы: открытые папки отдаёт Caddy, закрытые (документы, договоры) проверяются здесь
    re_path(r"^media/(?P<path>.+)$", protected_media, name="media"),
]
