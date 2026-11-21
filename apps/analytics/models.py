from django.db import models

from apps.competitions.models import Discipline


class QualifyingStandard(models.Model):
    """Норматив отбора (на ЧЕ, ЧМ, в сборную): вид, пол, возрастная группа и результат, который надо выполнить."""

    class Group(models.TextChoices):
        U16 = "U16", "U16"
        U18 = "U18", "U18"
        U20 = "U20", "U20"
        U23 = "U23", "U23"
        SEN = "SEN", "Взрослые"

    name = models.CharField("отбор", max_length=120, help_text="Например: ЧЕ U18 2027")
    discipline = models.ForeignKey(Discipline, verbose_name="вид", on_delete=models.CASCADE, related_name="+")
    sex = models.CharField("пол", max_length=1, choices=[("M", "Мужчины"), ("F", "Женщины")])
    group = models.CharField("группа", max_length=3, choices=Group.choices, default=Group.SEN)
    result = models.CharField("норматив", max_length=20, help_text="Как в протоколе: 10.45, 1:52.30, 7.45")
    value = models.DecimalField("значение", max_digits=10, decimal_places=3, editable=False, null=True)
    season = models.PositiveSmallIntegerField("сезон отбора", help_text="Результаты какого года засчитываются")

    class Meta:
        ordering = ["name", "sex", "discipline__sort_order"]
        verbose_name = "норматив отбора"
        verbose_name_plural = "нормативы отбора"

    def __str__(self):
        return f"{self.name}: {self.discipline} {self.get_sex_display().lower()} {self.result}"

    def save(self, *args, **kwargs):
        from apps.entries.services.validation import parse_result

        try:
            self.value = parse_result(self.result, self.discipline.unit)
        except ValueError:
            self.value = None
        super().save(*args, **kwargs)
