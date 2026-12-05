"""Единая карточка человека: спортсмен, тренер и судья, если это один человек, ссылаются на одну запись Person."""

from django.conf import settings
from django.db import models


class Person(models.Model):
    last_name = models.CharField("фамилия", max_length=100)
    first_name = models.CharField("имя", max_length=100, blank=True)
    middle_name = models.CharField("отчество", max_length=100, blank=True)
    birth_date = models.DateField("дата рождения", null=True, blank=True)
    sex = models.CharField("пол", max_length=1, blank=True)
    # Фамилия для поиска: строчными, ё→е. Заполняется при сохранении
    last_norm = models.CharField(max_length=100, db_index=True, editable=False, default="")
    user = models.OneToOneField(settings.AUTH_USER_MODEL, verbose_name="учётная запись", on_delete=models.SET_NULL,
                                null=True, blank=True, related_name="person")
    # Запись влита в другую при ручном объединении: не удаляется, чтобы объединение можно было отменить
    merged_into = models.ForeignKey("self", verbose_name="объединена с", on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="merged_from")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["last_name", "first_name", "birth_date"])]
        verbose_name = "человек"
        verbose_name_plural = "люди"

    def save(self, *args, **kwargs):
        from .services.matching import norm
        self.last_norm = norm(self.last_name)
        super().save(*args, **kwargs)

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)

    def __str__(self):
        name = " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)
        return f"{name} ({self.birth_date:%d.%m.%Y})" if self.birth_date else name


class PersonMatch(models.Model):
    """Очередь «Правки»: две записи похожи, но связать их сам портал не решился."""

    class Status(models.TextChoices):
        OPEN = "open", "Ждёт решения"
        SAME = "same", "Один человек"
        DIFFERENT = "different", "Разные люди"

    first = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="+")
    second = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField("почему не связано", max_length=100)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.OPEN)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["first", "second"], name="unique_person_match")]
        verbose_name = "похожая пара"
        verbose_name_plural = "очередь «Правки»"

    @staticmethod
    def pair(a_id: int, b_id: int) -> tuple[int, int]:
        return (a_id, b_id) if a_id < b_id else (b_id, a_id)


class PersonLog(models.Model):
    """Журнал связей: что к кому привязано и кем. По нему связь можно отменить."""

    class Action(models.TextChoices):
        LINKED = "linked", "Связано"
        UNLINKED = "unlinked", "Связь отменена"
        MERGED = "merged", "Записи объединены"
        UNMERGED = "unmerged", "Объединение отменено"

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="log")
    action = models.CharField("действие", max_length=10, choices=Action.choices)
    role = models.CharField("роль", max_length=10, blank=True)  # athlete / coach / person
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    other = models.ForeignKey(Person, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    auto = models.BooleanField("автоматически", default=False)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                           related_name="+")
    note = models.CharField("описание", max_length=255, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]
        verbose_name = "запись журнала связей"
        verbose_name_plural = "журнал связей"
