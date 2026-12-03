from django.apps import AppConfig
from django.contrib.admin import apps as admin_apps


class AccountsConfig(AppConfig):
    default = True
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"


class PortalAdminConfig(admin_apps.AdminConfig):
    default = False
    default_site = "apps.accounts.admin_site.PortalAdminSite"
