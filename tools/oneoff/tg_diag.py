"""Почему бот не видит чат: имя бота, вебхук, сколько обновлений (токен не печатается)."""
DRY = True
from apps.analytics import health

t = health._token()
me = health._call(t, "getMe", {}) or {}
wh = health._call(t, "getWebhookInfo", {}) or {}
up = health._call(t, "getUpdates", {}) or {}
print("TGTEST me_ok=%s user=%s" % (me.get("ok"), (me.get("result") or {}).get("username")))
print("TGTEST webhook=%s" % bool((wh.get("result") or {}).get("url")))
print("TGTEST updates_ok=%s n=%s kinds=%s" % (up.get("ok"), len(up.get("result") or []),
      [sorted(k for k in u if k != "update_id") for u in (up.get("result") or [])][:5]))
print("TGTEST err=%s" % (up.get("description") or me.get("description")))
