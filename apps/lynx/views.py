"""Страница тестового приёмника Lynx: какие порты на связи и что на них пришло."""

from datetime import date

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from apps.accounts.roles import is_federation_admin

from .services import capture, ports


@login_required
def monitor(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Приёмник Lynx видит администратор федерации")
    status = capture.read_status(settings.LYNX_LOG_DIR)
    day = request.GET.get("day") or date.today().isoformat()
    rows = []
    for port, (label, _) in ports.PORTS.items():
        item = status.get(str(port), {})
        rows.append({"port": port, "label": label, "item": item,
                     "tail": capture.tail(settings.LYNX_LOG_DIR, port, day) if item else ""})
    template = "lynx/_monitor_rows.html" if request.headers.get("HX-Request") else "lynx/monitor.html"
    return render(request, template, {"rows": rows, "day": day})
