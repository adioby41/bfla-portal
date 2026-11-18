"""Проверка загружаемых файлов: размер, распакованный объём xlsx, настоящая картинка."""

import io
import zipfile

from django.core.validators import FileExtensionValidator

MB = 1024 * 1024
MAX_EXCEL = 10 * MB             # сам файл .xlsx
MAX_EXCEL_UNPACKED = 100 * MB   # содержимое архива xlsx: защита от «zip-бомбы»
MAX_LYNX = 5 * MB               # .lif, .rif, .evt
MAX_IMAGE = 15 * MB             # фотофиниш, заступы

# Положение, регламент, расписание: только документы и картинки, без html и svg
document_extensions = FileExtensionValidator(["pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png"])

# Заголовки для отдачи загруженных файлов: скрипты из них не выполняются, тип не угадывается
SAFE_HEADERS = {"Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'",
                "X-Content-Type-Options": "nosniff"}


class UploadError(ValueError):
    pass


def check_size(f, limit: int, what: str = "Файл") -> None:
    if getattr(f, "size", 0) > limit:
        raise UploadError(f"{what} больше {limit // MB} МБ.")


def open_workbook(content: bytes, **kwargs):
    """load_workbook с проверкой размера и распакованного объёма. Ошибки как у openpyxl (исключение)."""
    from openpyxl import load_workbook

    if len(content) > MAX_EXCEL:
        raise UploadError(f"Файл больше {MAX_EXCEL // MB} МБ.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            unpacked = sum(i.file_size for i in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise UploadError("Не удалось прочитать файл. Нужен Excel (.xlsx).") from exc
    if unpacked > MAX_EXCEL_UNPACKED:
        raise UploadError("Файл слишком большой после распаковки.")
    return load_workbook(io.BytesIO(content), **kwargs)


def check_image(f) -> None:
    """Настоящая картинка JPEG или PNG не больше MAX_IMAGE (а не html с расширением .jpg)."""
    from PIL import Image

    check_size(f, MAX_IMAGE, "Снимок")
    try:
        f.seek(0)
        with Image.open(f) as image:
            kind = image.format
            image.verify()
    except Exception as exc:  # noqa: BLE001
        raise UploadError("это не картинка JPG или PNG") from exc
    finally:
        f.seek(0)
    if kind not in ("JPEG", "PNG"):
        raise UploadError("это не картинка JPG или PNG")
