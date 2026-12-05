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
MAX_DOCUMENT = 20 * MB

# Первые байты настоящего файла каждого типа: расширение можно переименовать, содержимое нет
SIGNATURES = {
    "pdf": (b"%PDF-",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "docx": (b"PK\x03\x04",),
    "xlsx": (b"PK\x03\x04",),
    "doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "xls": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}
HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1")


def content_matches_extension(name: str, head: bytes) -> bool:
    """Совпадает ли содержимое файла (первые 16 байт) с его расширением."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext == "heic":
        return head[4:8] == b"ftyp" and head[8:12] in HEIC_BRANDS
    return any(head.startswith(sig) for sig in SIGNATURES.get(ext, ()))


def check_document(f, limit: int = MAX_DOCUMENT) -> None:
    """Документ (PDF, Word, Excel, фото): размер и настоящее содержимое под расширением."""
    check_size(f, limit)
    f.seek(0)
    head = f.read(16)
    f.seek(0)
    if not content_matches_extension(f.name, head):
        raise UploadError("Содержимое файла не совпадает с его типом. Нужен настоящий PDF, Word, Excel или фото.")


def document_content(f) -> None:
    """Валидатор поля модели: как check_document, ошибка формы вместо UploadError."""
    from django.core.exceptions import ValidationError

    if getattr(f, "_committed", False):
        return  # уже сохранённый файл (форма без новой загрузки) не перечитываем
    try:
        check_document(f)
    except UploadError as exc:
        raise ValidationError(str(exc)) from exc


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
