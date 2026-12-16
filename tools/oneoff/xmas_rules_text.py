# «Рождественские старты» (№27): текст регламента (rules_file) в лог, чтобы взять высоты. Только чтение.
import io

from pypdf import PdfReader

from apps.competitions.models import Competition

DRY = True
c = Competition.objects.get(pk=27)
print("файл:", c.rules_file.name)
with c.rules_file.open("rb") as f:
    reader = PdfReader(io.BytesIO(f.read()))
for i, page in enumerate(reader.pages, 1):
    print(f"===== стр. {i}")
    print(page.extract_text())
for ev in c.events.filter(discipline__group="jump_v").select_related("discipline"):
    print("ВИД", ev.pk, ev.discipline.code, ev.sex, "| высоты:", ev.bar_heights or "-")
