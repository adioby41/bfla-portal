from django.db import migrations

from apps.competitions.services.disciplines import short_track_code, short_track_disciplines


def forwards(apps, schema_editor):
    Discipline = apps.get_model("competitions", "Discipline")
    CompetitionEvent = apps.get_model("competitions", "CompetitionEvent")
    for item in short_track_disciplines():
        item = dict(item)
        code = item.pop("code")
        base = Discipline.objects.filter(code=short_track_code_base(code)).first()
        if base:
            item["sort_order"] = base.sort_order + 5  # сразу за видом стадиона
        Discipline.objects.update_or_create(code=code, defaults=item)
    # Соревнования на шорт-треке: беговые виды переводим на дисциплины шорт-трека
    for event in CompetitionEvent.objects.filter(competition__season="indoor").select_related("discipline"):
        sh = short_track_code(event.discipline.code)
        if not sh:
            continue
        target = Discipline.objects.get(code=sh)
        clash = CompetitionEvent.objects.filter(competition_id=event.competition_id, discipline=target,
                                                age_group_id=event.age_group_id, sex=event.sex).exists()
        if not clash:
            event.discipline = target
            event.save(update_fields=["discipline"])


def short_track_code_base(code: str) -> str:
    base = code.removesuffix("-sh")
    return {"walk-3000": "walk-3km", "walk-5000": "walk-5km"}.get(base, base)


class Migration(migrations.Migration):
    dependencies = [("competitions", "0008_short_track")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
