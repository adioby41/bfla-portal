from django.apps import AppConfig


class LiveConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.live"

    def ready(self):
        from django.db.models.signals import post_save

        from apps.competitions.models import CompetitionEvent

        def event_saved(sender, instance, **kwargs):
            # утверждение круга, номер Lynx, высоты: готовые страницы онлайна соревнования устарели
            from apps.lynx.services import push

            push.bump_version(instance.competition_id)
            push.bump_event(instance.competition_id, event_id=instance.pk)

        post_save.connect(event_saved, sender=CompetitionEvent, dispatch_uid="live_event_saved")
