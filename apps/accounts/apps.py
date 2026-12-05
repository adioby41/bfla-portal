from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"

    def ready(self):
        from django.db.models.signals import post_save

        from .models import Profile

        def sync(sender, instance, raw=False, **kwargs):
            if not raw:
                from .services.grants import sync_profile
                sync_profile(instance)

        post_save.connect(sync, sender=Profile, weak=False, dispatch_uid="accounts_sync_profile_roles")
