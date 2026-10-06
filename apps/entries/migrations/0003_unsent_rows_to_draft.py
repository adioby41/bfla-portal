from django.db import migrations
from django.db.models import F


def forwards(apps, schema_editor):
    EntryRow = apps.get_model("entries", "EntryRow")
    # Строки черновиков и строки, добавленные после последней отправки, ещё не отправлены
    EntryRow.objects.filter(entry__status="draft", status="pending").update(status="draft")
    EntryRow.objects.filter(entry__submitted_at__isnull=False, created_at__gt=F("entry__submitted_at"),
                            status="pending").update(status="draft")


class Migration(migrations.Migration):
    dependencies = [("entries", "0002_row_draft_status")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
