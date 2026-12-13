"""Только чтение: самые большие файлы в media/competitions."""
DRY = True
import os
from django.conf import settings
root = os.path.join(settings.MEDIA_ROOT, "competitions")
files = []
for r, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(r, f)
        files.append((os.path.getsize(p), os.path.relpath(p, settings.MEDIA_ROOT)))
print("FILES", len(files), round(sum(s for s, _ in files) / 1e6, 1), "МБ")
for s, p in sorted(files, reverse=True)[:25]:
    print("F", round(s / 1e6, 2), "МБ", p)
