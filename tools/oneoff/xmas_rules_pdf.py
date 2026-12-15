# «Рождественские старты» (№27): регламент с bfla.eu, сжатый, в поле «регламент» (Дима, 15.12.2026)
import io
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

from django.core.files.base import ContentFile
from PIL import Image
from pypdf import PdfReader, PdfWriter

from apps.competitions.models import Competition

DRY = True

URL = ("https://bfla.eu/uploads/elfinder/" + urllib.parse.quote("Положения, регламенты, расписания") + "/"
       + urllib.parse.quote("Регламент рождественские старты 20-21.12.2026 Минск.pdf"))

req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
raw = urllib.request.urlopen(req, timeout=60).read()
src = PdfReader(io.BytesIO(raw))
print("скачано:", len(raw), "байт, страниц", len(src.pages))
print("начало текста:", (src.pages[0].extract_text() or "")[:300].replace("\n", " | "))


def by_pypdf(data: bytes) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    for page in w.pages:
        for img in page.images:
            try:
                im = img.image
                if im.width > 1700:
                    im = im.resize((1700, round(im.height * 1700 / im.width)), Image.LANCZOS)
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                img.replace(im, quality=70)
            except Exception as exc:  # картинку, которую не получилось пережать, оставляем как есть
                print("  картинка не пережата:", exc)
        page.compress_content_streams(level=9)
    w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def by_gs(data: bytes) -> bytes | None:
    gs = shutil.which("gs")
    if not gs:
        return None
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/in.pdf", "wb").write(data)
        subprocess.run([gs, "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5", "-dPDFSETTINGS=/ebook", "-dNOPAUSE",
                        "-dQUIET", "-dBATCH", f"-sOutputFile={d}/out.pdf", f"{d}/in.pdf"], check=True)
        return open(f"{d}/out.pdf", "rb").read()


variants = {"pypdf": by_pypdf(raw)}
g = by_gs(raw)
if g:
    variants["gs"] = g
for k, v in variants.items():
    print("вариант", k, len(v), "байт, страниц", len(PdfReader(io.BytesIO(v)).pages))
name, best = min(variants.items(), key=lambda kv: len(kv[1]))
if len(best) >= len(raw):
    name, best = "оригинал", raw
print("берём:", name, len(best), "байт")

c = Competition.objects.get(pk=27)
assert "Рождеств" in c.name
print("было:", c.rules_file.name or "нет регламента")
if not DRY:  # файл пишется на диск, поэтому в пробном прогоне ничего не сохраняем
    c.rules_file.save("reglament-rozhdestvenskie-starty-2026.pdf", ContentFile(best), save=True)
    print("стало:", c.rules_file.name, c.rules_file.size)
else:
    print("ПРОБНЫЙ ПРОГОН: ничего не записано")
