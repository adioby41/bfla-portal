# Проверка вкладки «Дорога к ОИ 2028» на настоящей базе (код из ветки, ничего не пишет): итоги по видам,
# кандидаты с шансом, калибровка, время расчёта, HTML страницы для скриншота.
import json
import time

DRY = True

from django.contrib.auth import get_user_model  # noqa: E402
from django.test import Client  # noqa: E402
from django.test.utils import override_settings  # noqa: E402

from apps.analytics import olympics as o  # noqa: E402

t = time.time()
data = o._olympics.__wrapped__(o.base_season())
print("ВРЕМЯ", round(time.time() - t, 1), "с; база", data["base"], "горизонт", data["horizon"], "ожидаемо", data["expected"])
for e in data["events"]:
    print("EV", e["code"], e["sex"], e["std"], e["zone"], e["leader_name"], e["best_gap"], e["expected"], e["p_any"])
for r in sorted(data["rows"], key=lambda r: -(r.get("p_sel") or 0))[:45]:
    print("ROW", json.dumps({k: r.get(k) for k in ("code", "sex", "name", "birth", "pb", "sb_prev", "sb", "gap", "need_year",
                                                   "typical_year", "expected", "lo50", "hi50", "p_std", "p_zone", "p_sel",
                                                   "p_final", "status_label")}, ensure_ascii=False))
print("CAL", json.dumps(data["calibration"], ensure_ascii=False))

from django.db import transaction  # noqa: E402

atomic = transaction.atomic()
atomic.__enter__()
admin = get_user_model().objects.filter(is_superuser=True).first()
c = Client()
c.force_login(admin)
with override_settings(ALLOWED_HOSTS=["*"]):
    resp = c.get("/analytics/progress/?tab=olympics", HTTP_HOST="portal.bfla.eu", secure=True)
print("HTTP", resp.status_code)
print("HTML-BEGIN")
print(resp.content.decode())
print("HTML-END")
transaction.set_rollback(True)          # вход в систему пишет сессию — откатываем
atomic.__exit__(None, None, None)
