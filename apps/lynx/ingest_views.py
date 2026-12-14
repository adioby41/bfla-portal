"""Страница секретаря «Приём Lynx»: ключ для Сборщика LIMIT, включение приёма, кто из ноутбуков на связи."""

import logging
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage
from apps.accounts.uploads import MAX_IMAGE
from apps.competitions.models import Competition

from .models import IngestCursor
from .services import images, ingest_key
from .services.ingest_session import BUSY_FOR

log = logging.getLogger(__name__)
REFUSAL_SHOW = timedelta(minutes=10)
CH_LABEL = {"finish": "фотофиниш", "finish_board": "фотофиниш (время)", "field": "сектор {nb}",
            "field_board": "сектор {nb} (таймер)", "reaction": "реакция"}


def notebooks(competition, now=None) -> list[dict]:
    """Ноутбуки Сборщика LIMIT по session: каналы, последний seq, подтверждение, состояние."""
    now = now or timezone.now()
    out: dict[str, dict] = {}
    for c in IngestCursor.objects.filter(competition=competition).order_by("node", "ch", "nb"):
        refused = bool(c.refused_by and c.refused_at and now - c.refused_at < REFUSAL_SHOW)
        if not refused and c.last_seen is None:
            continue
        item = out.setdefault(c.session, {"node": c.node, "app": c.app, "channels": [], "seq": 0, "acked_at": None,
                                          "seen": None, "refused": ""})
        item["channels"].append(CH_LABEL.get(c.ch, c.ch).format(nb=c.nb))
        item["seq"] = max(item["seq"], c.last_seq)
        if c.acked_at and (item["acked_at"] is None or c.acked_at > item["acked_at"]):
            item["acked_at"] = c.acked_at
        if c.last_seen and (item["seen"] is None or c.last_seen > item["seen"]):
            item["seen"] = c.last_seen
        if refused:
            item["refused"] = c.refused_by
    rows = list(out.values())
    for r in rows:
        r["live"] = bool(r["seen"] and now - r["seen"] < BUSY_FOR)
    rows.sort(key=lambda r: (not r["live"], r["node"]))
    return rows


@login_required
def page(request, pk):
    competition = get_object_or_404(Competition, pk=pk)
    if not can_manage(request.user, competition):
        raise PermissionDenied("Приём Lynx ведёт секретарь этого соревнования")
    new_key = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "key":
            new_key = ingest_key.issue(competition)          # показываем один раз, без редиректа
            messages.success(request, "Ключ выпущен. Скопируйте его сейчас: потом целиком он не показывается."
                             + (" Старый ключ больше не принимается." if request.POST.get("had_key") else ""))
        elif action == "settings":
            live = bool(request.POST.get("lynx_live"))
            ports = bool(request.POST.get("lynx_ports"))
            busy = (Competition.objects.filter(lynx_live=True, lynx_ports=True, lynx_group=competition.lynx_group)
                    .exclude(pk=competition.pk).first())
            if live and ports and busy:
                messages.error(request, f"На старых портах этой группы уже в эфире «{busy.name}». Снимите галочку "
                                        "«Старые порты» здесь или «в эфире» у того соревнования.")
            else:
                competition.lynx_live, competition.lynx_ports = live, ports
                competition.save(update_fields=["lynx_live", "lynx_ports"])
                messages.success(request, "Сохранено.")
            return redirect("lynx:ingest", pk=pk)
    context = {"competition": competition, "new_key": new_key, "rows": notebooks(competition),
               "refusal": ingest_key.refusal(competition)}
    if request.headers.get("HX-Request"):
        return render(request, "lynx/_ingest_rows.html", context)
    return render(request, "lynx/ingest.html", context)


IMAGE_STATUS = {"bad_key": 401, "not_today": 403, "not_live": 403, "bad_kind": 400, "bad_name": 400,
                "bad_image": 400, "too_big": 413, "no_target": 409}


@csrf_exempt
@require_POST
def image(request):
    """Снимок от Сборщика LIMIT: POST /lynx/ingest/image/?kind=finish|field&name=<имя файла>,
    тело — сам JPEG/PNG, ключ соревнования в заголовке «Authorization: Bearer <ключ>».
    Ответ JSON: {"ok": true, "status": "attached"|"skipped"} или {"ok": false, "error": код, "retry": bool}."""
    def refuse(code, retry=False):
        return JsonResponse({"ok": False, "error": code, "retry": retry}, status=IMAGE_STATUS.get(code, 400))

    auth = request.headers.get("Authorization", "")
    key = auth[7:].strip() if auth.startswith("Bearer ") else ""
    competition = ingest_key.find(key)
    if competition is None:
        return refuse("bad_key")
    code = ingest_key.refusal(competition)
    if code:
        return refuse(code, retry=True)
    if int(request.headers.get("Content-Length") or 0) > MAX_IMAGE:
        return refuse("too_big")
    data = request.read(MAX_IMAGE + 1)     # мимо request.body: у него предел 2,5 МБ, а длинный снимок финиша больше
    if len(data) > MAX_IMAGE:
        return refuse("too_big")
    try:
        placed = images.place(competition, request.GET.get("kind", ""), request.GET.get("name", ""), data)
    except images.ImageRefused as exc:
        return refuse(exc.code, exc.retry)
    log.info("снимок %s %s: %s (%s)", request.GET.get("kind"), request.GET.get("name"), placed.status, placed.target)
    return JsonResponse({"ok": True, "status": placed.status, "target": placed.target})
