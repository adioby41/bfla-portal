"""Операторы ввода результатов: судьи и волонтёры на секторах вводят результаты с телефона или планшета по PIN,
без учётной записи на портале."""

import secrets

from django.db import models
from django.utils import timezone


class Operator(models.Model):
    competition = models.ForeignKey("competitions.Competition", verbose_name="соревнование", on_delete=models.CASCADE,
                                    related_name="operators")
    name = models.CharField("кто", max_length=100, help_text="Например: «Сектор длины», «Судья Иванов»")
    pin = models.CharField("PIN", max_length=6)
    events = models.ManyToManyField("competitions.CompetitionEvent", verbose_name="виды", blank=True,
                                    related_name="operators", help_text="Пусто: все виды соревнования")
    chief = models.BooleanField("главный оператор", default=False,
                                 help_text="Сам выдаёт PIN операторам на сектора и вводит результаты всех видов")
    active = models.BooleanField("действует", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField("последний вход", null=True, blank=True)

    class Meta:
        ordering = ["competition", "name"]
        constraints = [models.UniqueConstraint(fields=["competition", "pin"], name="unique_operator_pin")]
        verbose_name = "оператор ввода"
        verbose_name_plural = "операторы ввода"

    def __str__(self):
        return f"{self.name} · {self.competition}"

    @classmethod
    def new_pin(cls, competition) -> str:
        """Шесть цифр, не повторяются внутри соревнования."""
        taken = set(cls.objects.filter(competition=competition).values_list("pin", flat=True))
        while True:
            pin = f"{secrets.randbelow(1_000_000):06d}"
            if pin not in taken:
                return pin

    def usable(self, now=None) -> bool:
        """PIN работает, пока оператор не отключён и соревнование не закончилось (ещё сутки после)."""
        today = timezone.localdate(now)
        return self.active and (today - self.competition.end_date).days <= 1

    def allowed_events(self):
        if self.chief:
            return self.competition.events.all()
        chosen = self.events.all()
        return chosen if chosen.exists() else self.competition.events.all()
