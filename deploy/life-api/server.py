"""Личное приложение «Жизнь» на life.dziamidzik.online.

Один процесс без зависимостей:
- отдаёт страницу из SITE_DIR (deploy/reports/life);
- хранит состояние приложения одним JSON-файлом: GET/PUT /api/state.
  У базы есть номер версии rev: сохранение поверх устаревшей версии получает 409
  и свежие данные, приложение сливает изменения и сохраняет ещё раз;
- закрывает всё паролем из LIFE_PASSWORD (.env), вход запоминается в cookie на год;
- раз в день кладёт копию данных в /data/backups (хранит 60 последних);
- GET /api/calendar, POST /api/calendar/url: встречи из Google Календаря по ссылке iCal (cal.py);
- POST /api/ai/review: ИИ-разбор недели (ai.py, ключ LIFE_GEMINI_KEY или LIFE_ANTHROPIC_KEY);
- Telegram-бот с вечерней карточкой дня (tgbot.py, токен LIFE_TG_TOKEN).

Если LIFE_PASSWORD не задан, сайт показывает подсказку и никого не пускает.
"""
import hashlib
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ai  # noqa: E402
import store  # noqa: E402
import tgbot  # noqa: E402
import cal  # noqa: E402
from urllib.parse import urlparse, parse_qs as qs  # noqa: E402

DATA_DIR = store.DATA_DIR
SITE_DIR = os.environ.get("LIFE_SITE", "/site")
PASSWORD = os.environ.get("LIFE_PASSWORD", "")
MAX_BYTES = 5 * 1024 * 1024
COOKIE = "life_auth"
PUBLIC_FILES = {
    "/apple-touch-icon.png": "image/png",
    "/apple-touch-icon-precomposed.png": "image/png",
    "/icon-192.png": "image/png",
    "/icon-512.png": "image/png",
    "/icon-maskable.png": "image/png",
    "/favicon.ico": "image/png",
    "/manifest.webmanifest": "application/manifest+json",
}


# Неудачные входы по адресам: больше LOGIN_TRIES за LOGIN_WINDOW секунд — пауза
LOGIN_TRIES = 10
LOGIN_WINDOW = 15 * 60
_fails = {}
_fails_lock = threading.Lock()


def login_blocked(ip, now=None, add=False):
    now = now or time.time()
    with _fails_lock:
        recent = [t for t in _fails.get(ip, []) if now - t < LOGIN_WINDOW]
        if add:
            recent.append(now)
        _fails[ip] = recent
        return len(recent) >= LOGIN_TRIES


def token():
    # Токен зависит от пароля: смена пароля разлогинивает все устройства.
    return hmac.new(PASSWORD.encode(), b"life-session-v1", hashlib.sha256).hexdigest()


LOGIN_PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>Жизнь</title>
<link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="manifest" href="/manifest.webmanifest">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Жизнь">
<link href="https://fonts.googleapis.com/css2?family=Onest:wght@400;600;800&display=swap" rel="stylesheet">
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;font-family:Onest,system-ui,sans-serif;background:#ece6ef;color:#1d1a26;overflow:hidden}
.b{position:fixed;border-radius:50%;filter:blur(70px);opacity:.75;z-index:-1}
form{width:min(360px,calc(100vw - 32px));padding:30px;border-radius:28px;background:rgba(255,255,255,.45);
backdrop-filter:blur(26px) saturate(170%);-webkit-backdrop-filter:blur(26px) saturate(170%);
border:1px solid rgba(255,255,255,.75);box-shadow:inset 0 1px 0 rgba(255,255,255,.6),0 24px 48px -28px rgba(70,50,110,.4)}
h1{margin:0 0 6px;font-size:26px;letter-spacing:-.02em}p{margin:0 0 20px;color:#7a7490;font-size:14px}
input{width:100%;box-sizing:border-box;height:48px;border-radius:999px;border:1px solid rgba(255,255,255,.8);background:rgba(255,255,255,.6);padding:0 20px;font:inherit;outline:none}
button{margin-top:12px;width:100%;height:48px;border:0;border-radius:999px;font:inherit;font-weight:800;color:#fff;cursor:pointer;
background:linear-gradient(135deg,#a597ff,#7563f2);box-shadow:0 12px 24px -14px #6a58f0,inset 0 1px 0 rgba(255,255,255,.4)}
.e{color:#c23a50;font-size:13px;margin-top:10px}
</style></head><body>
<i class="b" style="width:46vmax;height:46vmax;left:-12vmax;top:-14vmax;background:#c8b8ff"></i>
<i class="b" style="width:40vmax;height:40vmax;right:-12vmax;top:8vh;background:#9fe8da"></i>
<i class="b" style="width:38vmax;height:38vmax;left:22vw;bottom:-18vmax;background:#ffd0bf"></i>
<form method="post" action="/login"><h1>Жизнь</h1><p>%MSG%</p>
<input type="password" name="password" placeholder="Пароль" autofocus autocomplete="current-password" %DIS%>
<button %DIS%>Войти</button>%ERR%</form></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "life/1"

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        extra = extra or {}
        self.send_header("Cache-Control", extra.pop("Cache-Control", "no-store"))
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        for k, v in extra.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _authed(self):
        if not PASSWORD:
            return False
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and hmac.compare_digest(v, token()):
                return True
        return False

    def _login_page(self, code=200, err=""):
        if PASSWORD:
            html = LOGIN_PAGE.replace("%MSG%", "Личное пространство. Введи пароль").replace("%DIS%", "")
        else:
            html = LOGIN_PAGE.replace("%MSG%", "Пароль не задан: добавь LIFE_PASSWORD в .env на сервере").replace("%DIS%", "disabled")
        html = html.replace("%ERR%", f'<div class="e">{err}</div>' if err else "")
        return self._send(code, html.encode(), "text/html; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self._send(200, b"ok", "text/plain")
        # Иконки и манифест отдаются без пароля: iPhone скачивает их без cookie,
        # когда добавляешь сайт на экран «Домой».
        if path in PUBLIC_FILES:
            name = {"/apple-touch-icon-precomposed.png": "apple-touch-icon.png",
                    "/favicon.ico": "icon-192.png"}.get(path, path.lstrip("/"))
            with open(os.path.join(SITE_DIR, name), "rb") as f:
                return self._send(200, f.read(), PUBLIC_FILES[path],
                                  {"Cache-Control": "public, max-age=604800"})
        if not self._authed():
            if path.startswith("/api/"):
                return self._send(401, b'{"error":"auth"}')
            return self._login_page()
        if path == "/api/state":
            return self._send(200, json.dumps(store.read_state(), ensure_ascii=False).encode())
        if path == "/api/calendar":
            q = qs(urlparse(self.path).query)
            d1 = (q.get("from") or [store.today()])[0]
            d2 = (q.get("to") or [store.add_days(d1, 6)])[0]
            if not cal.get_url():
                return self._send(200, b'{"connected":false}')
            try:
                evs = cal.events(d1, d2)
            except Exception as e:
                return self._send(200, json.dumps({"connected": True, "error": f"Не удалось прочитать календарь: {e}"}, ensure_ascii=False).encode())
            return self._send(200, json.dumps({"connected": True, "events": evs}, ensure_ascii=False).encode())
        if path == "/api/status":
            c = tgbot.cfg()
            return self._send(200, json.dumps({
                "ai": ai.provider(), "cal": bool(cal.get_url()), "tg": bool(tgbot.TOKEN), "tgBound": bool(c.get("chat")), "tgTime": tgbot.REMIND_AT,
            }).encode())
        if path in ("/", "/index.html"):
            with open(os.path.join(SITE_DIR, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path.split("?")[0] == "/api/calendar/url":
            if not self._authed():
                return self._send(401, b'{"error":"auth"}')
            n = min(int(self.headers.get("Content-Length") or 0), 8192)
            try:
                url = json.loads(self.rfile.read(n) or b"{}").get("url", "")
                cal.set_url(url)
                if url:
                    cal.fetch(force=True)
            except Exception as e:
                cal.set_url("")
                return self._send(400, json.dumps({"error": str(e) if isinstance(e, ValueError) else f"Не получилось прочитать календарь по этой ссылке: {e}"}, ensure_ascii=False).encode())
            return self._send(200, b'{"ok":true}')
        if self.path.split("?")[0] == "/api/ai/review":
            if not self._authed():
                return self._send(401, b'{"error":"auth"}')
            try:
                text = ai.review(store.read_state())
            except ai.AIError as e:
                return self._send(503, json.dumps({"error": str(e)}, ensure_ascii=False).encode())
            return self._send(200, json.dumps({"text": text, "summary": ai.summary(store.read_state())}, ensure_ascii=False).encode())
        if self.path.split("?")[0] != "/login" or not PASSWORD:
            return self._send(404, b"not found", "text/plain")
        n = min(int(self.headers.get("Content-Length") or 0), 4096)
        form = parse_qs(self.rfile.read(n).decode("utf-8", "replace"))
        given = (form.get("password") or [""])[0]
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        if login_blocked(ip):
            return self._login_page(429, "Слишком много попыток, подождите 15 минут")
        if not hmac.compare_digest(given.encode(), PASSWORD.encode()):
            login_blocked(ip, add=True)
            time.sleep(1.5)  # медленные попытки подбора
            return self._login_page(401, "Неверный пароль")
        cookie = f"{COOKIE}={token()}; Max-Age=31536000; Path=/; HttpOnly; Secure; SameSite=Lax"
        return self._send(303, b"", "text/plain", {"Location": "/", "Set-Cookie": cookie})

    def do_PUT(self):
        if self.path.split("?")[0] != "/api/state":
            return self._send(404, b'{"error":"not found"}')
        if not self._authed():
            return self._send(401, b'{"error":"auth"}')
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BYTES:
            return self._send(413, b'{"error":"size"}')
        raw = self.rfile.read(n)
        try:
            data = json.loads(raw)
            assert isinstance(data, dict) and data.get("v")
        except Exception:
            return self._send(400, b'{"error":"bad json"}')
        # Сохраняем только поверх той версии, которую видело устройство.
        # Иначе отдаём свежую базу: старая вкладка не затрёт чужие изменения (и отметки бота).
        try:
            rev = store.write_state(data, data.get("rev"))
        except store.Conflict as c:
            body = json.dumps({"error": "conflict", "state": c.current}, ensure_ascii=False).encode()
            return self._send(409, body)
        return self._send(200, json.dumps({"ok": True, "rev": rev}).encode())

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8090"))
    print(f"life on :{port}, data in {DATA_DIR}, password {'set' if PASSWORD else 'NOT SET'}, ai {ai.provider() or 'off'}", flush=True)
    tgbot.start()
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
