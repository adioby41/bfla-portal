"""Загрузка списком из Excel в админке: спортсмены, тренеры, спортивные учреждения."""

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path, reverse

from apps.accounts.models import Region

from .models import Athlete, AthleteDocument, Coach, SportsSchool
from .services import bulk_import
from .services.athletes_db import find_duplicate, link_coaches


def _norm(name: str) -> str:
    return " ".join(str(name).split()).casefold().replace(" ", "")


def regions() -> dict[str, int]:
    return {_norm(r.name): r.pk for r in Region.objects.all()}


def schools() -> dict[str, int]:
    return {_norm(s.name): s.pk for s in SportsSchool.objects.all()}


def _region_names() -> list[str]:
    return list(Region.objects.values_list("name", flat=True))


def _school_names() -> list[str]:
    return list(SportsSchool.objects.values_list("name", flat=True))


class ExcelImportMixin:
    """Кнопка «Загрузить списком из Excel» в списке объектов: шаблон, загрузка, ошибки по строкам."""

    change_list_template = "admin/bulk_change_list.html"
    import_hint = ""

    def get_urls(self):
        info = self.model._meta.app_label, self.model._meta.model_name
        own = [
            path("import/", self.admin_site.admin_view(self.import_view), name="%s_%s_import" % info),
            path("import/template.xlsx", self.admin_site.admin_view(self.template_view),
                 name="%s_%s_import_template" % info),
        ]
        return own + super().get_urls()

    def template_view(self, request):
        response = HttpResponse(self.import_template(),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{self.model._meta.model_name}_shablon.xlsx"'
        return response

    def import_view(self, request):
        opts = self.model._meta
        context = {
            **self.admin_site.each_context(request), "opts": opts, "errors": [], "hint": self.import_hint,
            "title": f"{str(opts.verbose_name_plural).capitalize()}: загрузка списком",
            "template_url": reverse(f"admin:{opts.app_label}_{opts.model_name}_import_template"),
        }
        if request.method == "POST" and request.FILES.get("file"):
            try:
                parsed = self.import_parse(request.FILES["file"].read())
            except ValueError as exc:
                context["errors"] = [str(exc)]
            else:
                context["errors"] = parsed.errors
                if not parsed.errors:
                    with transaction.atomic():
                        created, updated = self.import_apply(parsed.rows)
                    messages.success(request, f"Добавлено: {created}, обновлено: {updated}.")
                    return redirect(f"admin:{opts.app_label}_{opts.model_name}_changelist")
        return render(request, "admin/bulk_import.html", context)


def _update(obj, values: dict):
    for key, value in values.items():
        if value not in ("", None):
            setattr(obj, key, value)
    obj.save()


class SchoolImport(ExcelImportMixin):
    import_hint = "Спортивные учреждения: название, тип (ДЮСШ, СДЮШОР, ЦОР, УОР, клуб), регион, адрес."

    def import_template(self):
        return bulk_import.template(
            bulk_import.SCHOOL_HEADER, ["СДЮШОР №1 г.Бреста", "СДЮШОР", "Брестская", "г.Брест"],
            {"B": ["ДЮСШ", "СДЮШОР", "ЦОР", "УОР", "РЦОП", "клуб"], "C": _region_names()})

    def import_parse(self, content):
        return bulk_import.parse_schools(content, regions())

    def import_apply(self, rows):
        created = updated = 0
        for row in rows:
            _, new = SportsSchool.objects.update_or_create(name=row.pop("name"), region_id=row.pop("region_id"),
                                                           defaults=row)
            created += new
            updated += not new
        return created, updated


class CoachImport(ExcelImportMixin):
    import_hint = ("Тренеры: ФИО, регион, место работы (учреждение из справочника), категория. "
                   "Совпадение по фамилии и инициалам обновляет тренера. Учреждения загрузите заранее.")

    def import_template(self):
        return bulk_import.template(bulk_import.COACH_HEADER, ["Кунац", "Леонид", "Викторович", "Брестская", "", ""],
                                    {"D": _region_names(), "E": _school_names()})

    def import_parse(self, content):
        return bulk_import.parse_coaches(content, regions(), schools())

    def import_apply(self, rows):
        created = updated = 0
        for row in rows:
            first, middle = row["first_name"], row["middle_name"]
            coach = Coach.objects.filter(last_name=row["last_name"], first_name__in=[first, first[:1]],
                                         middle_name__in=[middle, middle[:1]]).first()
            if coach is None:
                Coach.objects.create(**row)
                created += 1
            else:
                _update(coach, row)
                updated += 1
        return created, updated


class AthleteImport(ExcelImportMixin):
    import_hint = ("Спортсмены: ФИО, латиница, пол, дата рождения, регион (и второй по договору), учреждение, тренеры "
                   "через запятую («Иванов И.И., Петров П.П.»), сроки лицензии БФЛА и НАДА. Если спортсмен с такими "
                   "ФИО и датой рождения уже есть, его карточка дополняется, дубль не создаётся. "
                   "Учреждения загрузите заранее.")

    def import_template(self):
        names = _region_names()
        return bulk_import.template(
            bulk_import.ATHLETE_HEADER,
            ["Иванов", "Пётр", "Сергеевич", "IVANOU", "Piotr", "м", "05.03.2008", "Брестская", "", "", "Кунац Л.В.",
             "31.12.2027", "31.12.2027"],
            {"F": ["м", "ж"], "H": names, "I": names, "J": _school_names()})

    def import_parse(self, content):
        return bulk_import.parse_athletes(content, regions(), schools())

    def import_apply(self, rows):
        created = updated = 0
        for row in rows:
            license_until, nada_until = row.pop("license_until"), row.pop("nada_until")
            athlete = find_duplicate(row["last_name"], row["first_name"], row["birth_date"])
            if athlete is None:
                athlete = Athlete.objects.create(**row)
                created += 1
            else:
                _update(athlete, row)
                updated += 1
            link_coaches(athlete)
            for kind, until in ((AthleteDocument.Kind.LICENSE, license_until),
                                (AthleteDocument.Kind.NADA, nada_until)):
                if until:
                    AthleteDocument.objects.get_or_create(athlete=athlete, kind=kind, valid_until=until)
        return created, updated
