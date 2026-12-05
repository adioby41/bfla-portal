"""Фоновые задачи: очередь писем с повторной отправкой и журнал запусков планировщика."""

from django.db import models


class OutboxEmail(models.Model):
    to = models.JSONField("кому", default=list)
    subject = models.CharField("тема", max_length=255)
    body = models.TextField("текст")
    attempts = models.PositiveSmallIntegerField("попыток", default=0)
    next_try = models.DateTimeField("следующая попытка", null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField("отправлено", null=True, blank=True)
    failed = models.BooleanField("не отправлено окончательно", default=False)
    error = models.TextField("последняя ошибка", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "письмо в очереди"
        verbose_name_plural = "очередь писем"

    def __str__(self):
        return self.subject


class JobRun(models.Model):
    name = models.CharField("задача", max_length=50)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(default=False)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["name", "-started_at"])]
        verbose_name = "запуск задачи"
        verbose_name_plural = "журнал планировщика"
