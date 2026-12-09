# Проверка после выкладки PR 176: скрытые карточки гостю отдают 404, из WA видны. Только чтение.
DRY = True

import time
from django.test import Client
from django.test.utils import override_settings
from apps.athletes.models import Athlete
from apps.athletes.services.visibility import has_results_q

base = Athlete.objects.exclude(status__in=[Athlete.Status.GUEST, Athlete.Status.ARCHIVED])
print("видно гостю:", base.filter(has_results_q()).count(), "скрыто:", base.exclude(has_results_q()).count())
with override_settings(ALLOWED_HOSTS=["*"]):
    c = Client()
    for pk in (19058, 22302, 54442, 54445):
        print("карточка", pk, c.get(f"/athletes/{pk}/").status_code)
    t = time.time(); r = c.get("/athletes/"); print("реестр", r.status_code, round(time.time() - t, 2), "с")
    t = time.time(); r = c.get("/athletes/?q=Абакумов"); print("поиск Абакумов", r.status_code, "Абакумов Вадим" in r.content.decode(), round(time.time() - t, 2), "с")
print("DRY", DRY)
