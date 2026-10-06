"""PDF протоколов через WeasyPrint."""

from django.template.loader import render_to_string


class PdfUnavailable(RuntimeError):
    """WeasyPrint не установлен или нет системных библиотек (Pango)."""


def render_pdf(template: str, context: dict, base_url: str | None = None) -> bytes:
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        raise PdfUnavailable(str(exc)) from exc
    html = render_to_string(template, context)
    return HTML(string=html, base_url=base_url).write_pdf()
