"""Новые спортсмены и тренеры сразу получают карточку человека."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.athletes.models import Athlete, Coach


@receiver(post_save, sender=Athlete)
@receiver(post_save, sender=Coach)
def link_new(sender, instance, created, raw=False, **kwargs):
    if raw or instance.person_id:
        return
    from .services.linking import ensure_person
    ensure_person(instance)


@receiver(post_delete, sender=Athlete)
@receiver(post_delete, sender=Coach)
def drop_orphan(sender, instance, **kwargs):
    from .services.linking import drop_if_orphan
    drop_if_orphan(instance.person_id)
