"""Уменьшенные обложки соревнований: WebP шириной 640 px для календаря и шапки.

Оригинал остаётся как загружен (для превью ссылок и скачивания), а в списках телефон
качает файл на 30–60 КБ вместо мегабайтного JPG. Превью делается при первом показе и
кладётся рядом в competitions/thumbs/, поэтому старые обложки тоже получают его сами.
"""
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

THUMB_WIDTH = 640
THUMB_DIR = "competitions/thumbs"


def thumb_name(source_name: str, width: int = THUMB_WIDTH) -> str:
    """Имя файла превью для исходного имени: competitions/images/a.jpg → competitions/thumbs/a-640.webp."""
    return f"{THUMB_DIR}/{PurePosixPath(source_name).stem}-{width}.webp"


def make_thumb(fileobj, width: int = THUMB_WIDTH) -> bytes:
    """WebP шириной не больше width, с поворотом по EXIF. Меньшие картинки не растягиваются."""
    from io import BytesIO

    from PIL import Image, ImageOps

    with Image.open(fileobj) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info or im.mode in ("LA", "P") else "RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        out = BytesIO()
        im.save(out, "WEBP", quality=80, method=6)
        return out.getvalue()


def cover_url(image) -> str:
    """URL превью обложки; если сделать его не вышло (битый файл, нет доступа), URL оригинала."""
    if not image:
        return ""
    name = thumb_name(image.name)
    try:
        stale = default_storage.exists(name) and (
            default_storage.get_modified_time(name) < image.storage.get_modified_time(image.name))
        if stale:
            default_storage.delete(name)
        if stale or not default_storage.exists(name):
            with image.open("rb") as f:
                data = make_thumb(f)
            default_storage.save(name, ContentFile(data))
        return default_storage.url(name)
    except Exception:  # noqa: BLE001 — обложка не должна ронять страницу
        return image.url
