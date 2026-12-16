"""API зрительского голосования «Легкоатлет года» (vote.bfla.eu).

Python без зависимостей, голоса в SQLite (/data/votes.db, том vote_data).
Страница и список номинантов лежат в deploy/reports/vote (смонтирована в /site):
сервер читает /site/nominations.json, чтобы проверять, за кого голосуют.

Один человек = один аккаунт Telegram = один голос в каждой номинации.
Одно устройство = один аккаунт: браузер получает метку устройства (cookie bfla_dev и копия
в localStorage, приходит заголовком X-Device). Первый аккаунт, проголосовавший с устройства,
закрепляется за ним; другие аккаунты с этого устройства голосовать не могут.
Режим инкогнито или другой браузер дают новую метку, это ограничение защищает от простой накрутки.
Вход через Telegram Login Widget: подпись данных проверяется токеном бота.

Переменные окружения (.env):
  VOTE_BOT_TOKEN       токен бота @vote_bfla_bot (без него вход выключен)
  VOTE_BOT_NAME        имя бота без @, по умолчанию vote_bfla_bot
  VOTE_SECRET          ключ подписи cookie; если пусто, выводится из токена
  VOTE_ADMIN_PASSWORD  пароль страницы итогов /api/admin (логин admin)
  VOTE_START, VOTE_END начало и конец приёма голосов, ISO 8601 с поясом
                       (по умолчанию 2026-12-14T00:00:00+03:00 и 2026-12-22T23:59:59+03:00)

Команды обслуживания (внутри контейнера):
  python /app/server.py stats   сводка голосов в консоль
  python /app/server.py reset   удалить все голоса, пользователей и привязки устройств (после тестов, перед стартом)
"""
import base64
import csv
import hashlib
import re
import hmac
import io
import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BOT_TOKEN = os.environ.get("VOTE_BOT_TOKEN", "").strip()
BOT_NAME = os.environ.get("VOTE_BOT_NAME", "vote_bfla_bot").strip().lstrip("@")
SECRET = (os.environ.get("VOTE_SECRET", "").strip() or hashlib.sha256(("vote:" + BOT_TOKEN).encode()).hexdigest()).encode()
ADMIN_PASSWORD = os.environ.get("VOTE_ADMIN_PASSWORD", "")
START = os.environ.get("VOTE_START", "") or "2026-12-14T00:00:00+03:00"
END = os.environ.get("VOTE_END", "") or "2026-12-22T23:59:59+03:00"
# Тестовое окно (по желанию): голосование открыто и в эти даты; тестовые голоса потом сбрасывают командой reset.
# Дата старта, которую показывает сайт (официальная), если приём открывается раньше неё.
SHOW_START = os.environ.get("VOTE_SHOW_START", "")
# Если задано: при запуске удаляются голоса, привязки устройств и пользователи, созданные до этой даты (тестовые).
PURGE_BEFORE = os.environ.get("VOTE_PURGE_BEFORE", "")


def parse_annul(text):
    """VOTE_ANNUL: снятые федерацией голоса «tg_id:номинация» через запятую. Голос остаётся в базе
    (аккаунт не может проголосовать заново), но не идёт в итоги; в админке помечен «снят»."""
    out = set()
    for part in (text or "").replace(";", ",").split(","):
        tid, _, nom = part.strip().partition(":")
        if tid.strip().isdigit() and nom.strip():
            out.add((int(tid), nom.strip()))
    return out


ANNUL = parse_annul(os.environ.get("VOTE_ANNUL", ""))
TEST_START = os.environ.get("VOTE_TEST_START", "")
TEST_END = os.environ.get("VOTE_TEST_END", "")
SITE = os.environ.get("VOTE_SITE", "/site")
DB_PATH = os.environ.get("VOTE_DB", "/data/votes.db")
COOKIE = "bfla_vote"
DEVICE_COOKIE = "bfla_dev"
DEVICE_DAYS = 400
DEVICE_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")
ADMIN_COOKIE = "bfla_vote_admin"
ADMIN_DAYS = 7
SESSION_DAYS = 30
AUTH_MAX_AGE = 86400  # данные входа Telegram старше суток не принимаем

_db_lock = threading.Lock()
_conn = None


def ts(iso):
    return datetime.fromisoformat(iso).timestamp()


def db():
    global _conn
    if _conn is None:
        d = os.path.dirname(DB_PATH)
        if d:
            os.makedirs(d, exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users(
              tg_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, last_name TEXT,
              created_at REAL, ip TEXT);
            CREATE TABLE IF NOT EXISTS votes(
              tg_id INTEGER NOT NULL, nomination TEXT NOT NULL, nominee TEXT NOT NULL,
              created_at REAL NOT NULL, ip TEXT, ua TEXT,
              PRIMARY KEY(tg_id, nomination));
            CREATE TABLE IF NOT EXISTS devices(
              device TEXT PRIMARY KEY, tg_id INTEGER NOT NULL, created_at REAL NOT NULL);
            """
        )
        cols = [r[1] for r in _conn.execute("PRAGMA table_info(votes)")]
        if "device" not in cols:  # база, созданная до появления метки устройства
            _conn.execute("ALTER TABLE votes ADD COLUMN device TEXT")
    return _conn


MINSK = timezone(timedelta(hours=3))


# --- номинации -------------------------------------------------------------
_noms = {"mtime": None, "data": {}}


def nominations():
    """{nomination_id: {"title":..., "nominees": {nominee_id: name}}} из /site/nominations.json."""
    path = os.path.join(SITE, "nominations.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    if _noms["mtime"] != mt:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        _noms["data"] = {
            n["id"]: {"title": n.get("title", n["id"]), "nominees": {x["id"]: x.get("name", x["id"]) for x in n.get("nominees", [])}}
            for n in raw.get("nominations", [])
        }
        _noms["mtime"] = mt
    return _noms["data"]


# --- Telegram и сессии -----------------------------------------------------
TG_FIELDS = ("id", "first_name", "last_name", "username", "photo_url", "auth_date", "hash")


def check_telegram(data, token=None, now=None):
    """Проверка подписи Telegram Login Widget. Возвращает tg_id или None."""
    token = BOT_TOKEN if token is None else token
    if not token or not isinstance(data, dict):
        return None
    got = str(data.get("hash", ""))
    fields = {k: str(v) for k, v in data.items() if k != "hash" and v is not None}
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hashlib.sha256(token.encode()).digest()
    want = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not got or not hmac.compare_digest(want, got):
        return None
    try:
        auth_date = int(fields.get("auth_date", "0"))
        tg_id = int(fields["id"])
    except (KeyError, ValueError):
        return None
    if (now or time.time()) - auth_date > AUTH_MAX_AGE:
        return None
    return tg_id


def make_session(tg_id, now=None):
    exp = int((now or time.time()) + SESSION_DAYS * 86400)
    body = f"{tg_id}.{exp}"
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{sig}"


def read_session(value, now=None):
    try:
        tg_id, exp, sig = value.split(".")
        want = hmac.new(SECRET, f"{tg_id}.{exp}".encode(), hashlib.sha256).hexdigest()[:32]
        if hmac.compare_digest(want, sig) and int(exp) > (now or time.time()):
            return int(tg_id)
    except (ValueError, AttributeError):
        pass
    return None


def make_admin_session(now=None):
    exp = int((now or time.time()) + ADMIN_DAYS * 86400)
    sig = hmac.new(SECRET, f"admin.{exp}.{ADMIN_PASSWORD}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{exp}.{sig}"


def read_admin_session(value, now=None):
    """Cookie страницы итогов; после смены пароля старые cookie перестают действовать."""
    if not ADMIN_PASSWORD:
        return False
    try:
        exp, sig = value.split(".")
        want = hmac.new(SECRET, f"admin.{exp}.{ADMIN_PASSWORD}".encode(), hashlib.sha256).hexdigest()[:32]
        return hmac.compare_digest(want, sig) and int(exp) > (now or time.time())
    except (ValueError, AttributeError):
        return False


# --- ограничение частоты ---------------------------------------------------
_hits = {}
_hits_lock = threading.Lock()
_hits_gc = [time.time()]


def limited(key, limit, window):
    now = time.time()
    with _hits_lock:
        # раз в 10 минут выбрасываем старые ключи, иначе словарь растёт с каждым новым IP
        if now - _hits_gc[0] > 600:
            for k in [k for k, q in _hits.items() if not q or now - q[-1] > 3600]:
                del _hits[k]
            _hits_gc[0] = now
        q = [t for t in _hits.get(key, []) if now - t < window]
        if len(q) >= limit:
            _hits[key] = q
            return True
        q.append(now)
        _hits[key] = q
        return False


# --- логика голосования ----------------------------------------------------
def test_active(now=None):
    if not (TEST_START and TEST_END):
        return False
    now = now or time.time()
    return ts(TEST_START) <= now <= ts(TEST_END)


def window_state(now=None):
    now = now or time.time()
    if test_active(now):
        return True, ""
    s, e = ts(START), ts(END)
    if now < s:
        return False, "Голосование ещё не началось"
    if now > e:
        return False, "Голосование завершено"
    return True, ""


def user_votes(tg_id):
    with _db_lock:
        rows = db().execute("SELECT nomination, nominee FROM votes WHERE tg_id=?", (tg_id,)).fetchall()
    return {n: x for n, x in rows}


def state(tg_id):
    is_open, msg = window_state()
    user = None
    if tg_id:
        with _db_lock:
            row = db().execute("SELECT first_name, last_name, username FROM users WHERE tg_id=?", (tg_id,)).fetchone()
        if row:
            user = {"name": " ".join(x for x in row[:2] if x) or (row[2] or "")}
    return {
        "configured": bool(BOT_TOKEN),
        "bot": BOT_NAME,
        "bot_id": BOT_TOKEN.split(":")[0] if BOT_TOKEN else "",
        "start": TEST_START if test_active() else (SHOW_START or START),
        "end": TEST_END if test_active() else END,
        "test": test_active(),
        "open": is_open,
        "message": msg,
        "user": user,
        "votes": user_votes(tg_id) if user else {},
    }


DEVICE_TAKEN = "С этого устройства уже голосовали через другой аккаунт Telegram. Одно устройство, один голос."


def cast_vote(tg_id, nomination, nominee, ip="", ua="", now=None, device=""):
    """Возвращает (ok, сообщение). device: метка устройства; без неё голос не принимается."""
    is_open, msg = window_state(now)
    if not is_open:
        return False, msg
    noms = nominations()
    if nomination not in noms or nominee not in noms[nomination]["nominees"]:
        return False, "Такого номинанта нет"
    if not DEVICE_RE.fullmatch(device or ""):
        return False, "Не удалось определить устройство, обновите страницу"
    t = now or time.time()
    with _db_lock:
        c = db()
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute("INSERT OR IGNORE INTO devices(device, tg_id, created_at) VALUES(?,?,?)", (device, tg_id, t))
            owner = c.execute("SELECT tg_id FROM devices WHERE device=?", (device,)).fetchone()[0]
            if owner != tg_id:
                c.execute("ROLLBACK")
                return False, DEVICE_TAKEN
            try:
                c.execute(
                    "INSERT INTO votes(tg_id, nomination, nominee, created_at, ip, ua, device) VALUES(?,?,?,?,?,?,?)",
                    (tg_id, nomination, nominee, t, ip, ua[:200], device),
                )
            except sqlite3.IntegrityError:
                c.execute("ROLLBACK")
                return False, "Вы уже проголосовали в этой номинации"
            c.execute("COMMIT")
        except Exception:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
    return True, ""


def results():
    noms = nominations()
    with _db_lock:
        rows = db().execute("SELECT nomination, nominee, COUNT(*) FROM votes GROUP BY nomination, nominee").fetchall()
        annulled = [db().execute("SELECT nomination, nominee FROM votes WHERE tg_id=? AND nomination=?", a).fetchone()
                    for a in ANNUL]
        users = db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
        voters = db().execute("SELECT COUNT(DISTINCT tg_id) FROM votes").fetchone()[0]
        busy_ips = db().execute(
            "SELECT ip, COUNT(DISTINCT tg_id) c FROM votes GROUP BY ip HAVING c >= 5 ORDER BY c DESC LIMIT 20"
        ).fetchall()
    counts = {(n, x): c for n, x, c in rows}
    gone = {}
    for a in annulled:
        if a:
            counts[a] = counts.get(a, 0) - 1
            gone[a[0]] = gone.get(a[0], 0) + 1
    out = []
    for nid, n in noms.items():
        total = sum(c for (nn, _), c in counts.items() if nn == nid)
        items = sorted(
            ({"id": xid, "name": name, "votes": counts.get((nid, xid), 0)} for xid, name in n["nominees"].items()),
            key=lambda r: -r["votes"],
        )
        for r in items:
            r["percent"] = round(100 * r["votes"] / total, 1) if total else 0.0
        out.append({"id": nid, "title": n["title"], "total": total, "annulled": gone.get(nid, 0), "nominees": items})
    return {"users": users, "voters": voters, "nominations": out, "busy_ips": [{"ip": i, "accounts": c} for i, c in busy_ips]}


def ballots():
    """Кто за кого голосовал: по строке на аккаунт Telegram, по столбцу на номинацию."""
    noms = nominations()
    with _db_lock:
        rows = db().execute(
            "SELECT v.tg_id, u.first_name, u.last_name, u.username, v.nomination, v.nominee, v.created_at, v.ip "
            "FROM votes v LEFT JOIN users u ON u.tg_id = v.tg_id ORDER BY v.created_at"
        ).fetchall()
    people = {}
    for tg_id, fn, ln, un, nom, nid, ts, ip in rows:
        p = people.setdefault(tg_id, {
            "tg_id": tg_id, "name": " ".join(x for x in (fn, ln) if x), "username": un or "",
            "first": ts, "ip": ip or "", "votes": {},
        })
        p["votes"][nom] = noms.get(nom, {}).get("nominees", {}).get(nid, nid) + (" (снят)" if (tg_id, nom) in ANNUL else "")
    cols = [{"id": k, "title": v["title"]} for k, v in noms.items()]
    return {"columns": cols, "people": list(people.values())}


def _when(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(MINSK).strftime("%d.%m %H:%M")


def ballots_html(b):
    def e(s):
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    parts = [
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>",
        "<title>Кто за кого голосовал</title><style>body{font:14px system-ui;margin:24px}"
        ".wrap{overflow-x:auto}table{border-collapse:collapse;min-width:100%}td,th{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top;white-space:nowrap}"
        "th{position:sticky;top:0;background:#fff}small{color:#777}</style>",
        f"<h1>Кто за кого голосовал</h1><p>Аккаунтов: {len(b['people'])}. "
        "<a href='/api/admin'>Итоги</a> · <a href='/api/admin/voters?format=voters_csv'>Скачать CSV</a> · <a href='/api/admin/logout'>Выйти</a></p>"
        "<p><small>Telegram не передаёт сайтам номер телефона. Видны имя, ник и номер аккаунта Telegram.</small></p>",
        "<div class='wrap'><table><tr><th>Первый голос</th><th>Аккаунт Telegram</th><th>ID</th><th>IP</th>",
    ]
    parts += [f"<th>{e(c['title'])}</th>" for c in b["columns"]]
    parts.append("</tr>")
    for p in b["people"]:
        un = f"<br><a href='https://t.me/{e(p['username'])}'>@{e(p['username'])}</a>" if p["username"] else ""
        parts.append(f"<tr><td>{_when(p['first'])}</td><td>{e(p['name'])}{un}</td><td>{p['tg_id']}</td><td>{e(p['ip'])}</td>")
        parts += [f"<td>{e(p['votes'].get(c['id'], ''))}</td>" for c in b["columns"]]
        parts.append("</tr>")
    parts.append("</table></div>")
    return "".join(parts)


def ballots_csv(b):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Первый голос", "Имя", "Ник", "ID Telegram", "IP"] + [c["title"] for c in b["columns"]])
    for p in b["people"]:
        w.writerow([_when(p["first"]), p["name"], ("@" + p["username"]) if p["username"] else "", p["tg_id"], p["ip"]]
                   + [p["votes"].get(c["id"], "") for c in b["columns"]])
    return "\ufeff" + buf.getvalue()


def results_html(r):
    def e(s):
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    parts = [
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>",
        "<title>Итоги голосования</title><style>body{font:15px system-ui;margin:24px;max-width:900px}"
        "table{border-collapse:collapse;width:100%;margin:8px 0 28px}td,th{border-bottom:1px solid #ddd;padding:6px 8px;text-align:left}"
        "td.n{text-align:right;font-variant-numeric:tabular-nums}</style>",
        f"<h1>Итоги зрительского голосования</h1><p>Вошли через Telegram: {r['users']}. Проголосовали: {r['voters']}. "
        f"<a href='/api/admin/voters'>Кто за кого голосовал</a> · <a href='/api/admin?format=csv'>Скачать CSV</a> · <a href='/api/admin/logout'>Выйти</a></p>",
    ]
    for n in r["nominations"]:
        parts.append(f"<h2>{e(n['title'])}</h2><p>Голосов: {n['total']}{f" (снято федерацией: {n['annulled']})" if n.get('annulled') else ""}</p><table><tr><th>Номинант</th><th>Голоса</th><th>%</th></tr>")
        for x in n["nominees"]:
            parts.append(f"<tr><td>{e(x['name'])}</td><td class='n'>{x['votes']}</td><td class='n'>{x['percent']}</td></tr>")
        parts.append("</table>")
    if r["busy_ips"]:
        parts.append("<h2>Адреса, с которых голосовало 5 и больше аккаунтов</h2><table><tr><th>IP</th><th>Аккаунтов</th></tr>")
        for b in r["busy_ips"]:
            parts.append(f"<tr><td>{e(b['ip'])}</td><td class='n'>{b['accounts']}</td></tr>")
        parts.append("</table>")
    return "".join(parts)


def admin_login_html(error=""):
    err = f"<p class='err'>{error}</p>" if error else ""
    return (
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Итоги голосования: вход</title><style>body{font:16px system-ui;margin:0;min-height:100vh;display:grid;place-items:center;background:#060b1d;color:#eef}"
        "form{background:#0f1a3d;padding:28px;border-radius:16px;width:min(340px,90vw);display:grid;gap:12px}"
        "h1{font-size:20px;margin:0 0 4px}input,button{font:inherit;padding:10px 12px;border-radius:10px;border:1px solid #33416e}"
        "input{background:#060b1d;color:#eef}button{background:#e9c98b;color:#060b1d;border:0;font-weight:600;cursor:pointer}.err{color:#ff8a7a;margin:0}</style>"
        "<form method='post' action='/api/admin/login'><h1>Итоги голосования</h1>"
        f"{err}<input type='password' name='password' placeholder='Пароль' autocomplete='current-password' autofocus required>"
        "<button type='submit'>Войти</button></form>"
    )


def results_csv(r):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Номинация", "Номинант", "Голоса", "Процент"])
    for n in r["nominations"]:
        for x in n["nominees"]:
            w.writerow([n["title"], x["name"], x["votes"], x["percent"]])
    return "﻿" + buf.getvalue()


# --- HTTP ------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "bfla-vote"
    # HTTP/1.1: Caddy держит соединения открытыми и не открывает новое на каждый запрос.
    # Все ответы идут через send() с Content-Length, поэтому keep-alive безопасен.
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.client_ip(), fmt % args))

    def client_ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

    def device(self):
        """Метка устройства: cookie, а если её стёрли, копия из localStorage (заголовок X-Device)."""
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == DEVICE_COOKIE and DEVICE_RE.fullmatch(v):
                return v, False
        v = (self.headers.get("X-Device") or "").strip()
        if DEVICE_RE.fullmatch(v):
            return v, True
        return base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("="), True

    def device_cookie(self, dev):
        return f"{DEVICE_COOKIE}={dev}; Max-Age={DEVICE_DAYS * 86400}; Path=/; HttpOnly; Secure; SameSite=Lax"

    def session(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return read_session(v)
        return None

    def send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers.items() if isinstance(headers, dict) else headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        """Читаем тело POST сразу целиком: при keep-alive непрочитанный остаток сломал бы следующий запрос."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 10000:
            self.close_connection = True
            return b""
        return self.rfile.read(n) if n else b""

    def body_json(self):
        if not self._raw:
            return None
        try:
            return json.loads(self._raw)
        except ValueError:
            return None

    def same_origin(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        return not origin or urlparse(origin).netloc == host

    def login_user(self, tg_id, data, ip):
        with _db_lock:
            db().execute(
                "INSERT INTO users(tg_id, username, first_name, last_name, created_at, ip) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name, last_name=excluded.last_name",
                (tg_id, data.get("username"), data.get("first_name"), data.get("last_name"), time.time(), ip),
            )
        return f"{COOKIE}={make_session(tg_id)}; Max-Age={SESSION_DAYS * 86400}; Path=/; HttpOnly; Secure; SameSite=Lax"

    def tg_callback(self, q):
        """Вход с перенаправлением (data-auth-url): Telegram возвращает браузер сюда с полями в адресе.
        Нужен для телефонов, где всплывающее окно виджета теряет связь со страницей."""
        ip = self.client_ip()
        nom = (q.get("nom") or [""])[0]
        nid = (q.get("nid") or [""])[0]
        back = ""
        if re.fullmatch(r"[a-z0-9-]{1,64}", nom) and re.fullmatch(r"[a-z0-9-]{1,64}", nid):
            back = f"&nom={nom}&nid={nid}"
        if limited("login:" + ip, 30, 600):
            return self.send(302, "", headers={"Location": "/?login=fail#vote"})
        data = {k: q[k][0] for k in TG_FIELDS if k in q}
        tg_id = check_telegram(data)
        if not tg_id:
            return self.send(302, "", headers={"Location": "/?login=fail#vote"})
        cookie = self.login_user(tg_id, data, ip)
        return self.send(302, "", headers={"Location": f"/?login=ok{back}#vote", "Set-Cookie": cookie})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/tg-callback":
            return self.tg_callback(parse_qs(url.query))
        if url.path == "/api/state":
            dev, new = self.device()
            st = dict(state(self.session()), device=dev)
            return self.send(200, st, headers={"Set-Cookie": self.device_cookie(dev)} if new else None)
        if url.path == "/api/admin/voters":
            q = parse_qs(url.query)
            q["view"] = ["voters"]
            return self.admin(q)
        if url.path == "/api/admin":
            return self.admin(parse_qs(url.query))
        if url.path == "/api/admin/logout":
            return self.send(303, "", "text/plain; charset=utf-8", {"Location": "/api/admin", "Set-Cookie": f"{ADMIN_COOKIE}=; Max-Age=0; Path=/api/admin; HttpOnly; Secure; SameSite=Strict"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        ip = self.client_ip()
        self._raw = self.read_body()
        if not self.same_origin():
            return self.send(403, {"error": "Запрос с чужого сайта"})
        if url.path == "/api/admin/login":
            if limited("admin:" + ip, 10, 600):
                return self.send(429, admin_login_html("Слишком много попыток, подождите 10 минут"), "text/html; charset=utf-8")
            form = parse_qs(self._raw.decode("utf-8", "replace")) if 0 < len(self._raw) <= 2000 else {}
            pw = (form.get("password") or [""])[0]
            if not ADMIN_PASSWORD or not hmac.compare_digest(pw.encode(), ADMIN_PASSWORD.encode()):
                return self.send(401, admin_login_html("Неверный пароль"), "text/html; charset=utf-8")
            cookie = f"{ADMIN_COOKIE}={make_admin_session()}; Max-Age={ADMIN_DAYS * 86400}; Path=/api/admin; HttpOnly; Secure; SameSite=Strict"
            return self.send(303, "", "text/plain; charset=utf-8", {"Location": "/api/admin", "Set-Cookie": cookie})
        if url.path == "/api/login":
            if limited("login:" + ip, 30, 600):
                return self.send(429, {"error": "Слишком много попыток, подождите несколько минут"})
            data = self.body_json()
            tg_id = check_telegram(data)
            if not tg_id:
                return self.send(403, {"error": "Не удалось подтвердить вход через Telegram"})
            cookie = self.login_user(tg_id, data, ip)   # сначала запись пользователя, потом state (иначе user=null)
            return self.send(200, state(tg_id), headers={"Set-Cookie": cookie})
        if url.path == "/api/logout":
            return self.send(200, state(None), headers={"Set-Cookie": f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Lax"})
        if url.path == "/api/vote":
            tg_id = self.session()
            if not tg_id:
                return self.send(401, {"error": "Войдите через Telegram"})
            if limited("vote:" + ip, 120, 600) or limited("voteu:%d" % tg_id, 20, 600):
                return self.send(429, {"error": "Слишком много запросов, подождите несколько минут"})
            data = self.body_json() or {}
            dev, new = self.device()
            hdr = {"Set-Cookie": self.device_cookie(dev)} if new else None
            ok, msg = cast_vote(tg_id, str(data.get("nomination", "")), str(data.get("nominee", "")), ip, self.headers.get("User-Agent", ""), device=dev)
            st = dict(state(tg_id), device=dev)
            if not ok:
                return self.send(409, {"error": msg, "state": st}, headers=hdr)
            return self.send(200, {"ok": True, "state": st}, headers=hdr)
        self.send(404, {"error": "not found"})

    def admin(self, q):
        auth = self.headers.get("Authorization", "")
        ok = False
        if ADMIN_PASSWORD and auth.startswith("Basic "):
            try:
                user, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
                ok = user == "admin" and hmac.compare_digest(pw, ADMIN_PASSWORD)
            except ValueError:
                ok = False
            # Подбор пароля через заголовок Authorization ограничен так же, как через форму входа
            if not ok and limited("admin:" + self.client_ip(), 10, 600):
                return self.send(429, admin_login_html("Слишком много попыток, подождите 10 минут"), "text/html; charset=utf-8")
        if not ok:
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == ADMIN_COOKIE and read_admin_session(v):
                    ok = True
        if not ok:
            return self.send(401, admin_login_html(), "text/html; charset=utf-8")
        fmt = (q.get("format") or [""])[0]
        if (q.get("view") or [""])[0] == "voters":
            return self.send(200, ballots_html(ballots()), "text/html; charset=utf-8")
        if fmt == "voters_csv":
            return self.send(200, ballots_csv(ballots()), "text/csv; charset=utf-8", {"Content-Disposition": "attachment; filename=vote-voters.csv"})
        r = results()
        if fmt == "csv":
            return self.send(200, results_csv(r), "text/csv; charset=utf-8", {"Content-Disposition": "attachment; filename=vote-results.csv"})
        if fmt == "json":
            return self.send(200, r)
        return self.send(200, results_html(r), "text/html; charset=utf-8")


class Server(ThreadingHTTPServer):
    # По умолчанию очередь входящих соединений 5: при наплыве лишние ждут повтора 1-3 с.
    request_queue_size = 1024
    daemon_threads = True


def purge_before(cutoff=None):
    """Стирает тестовые данные старше даты: голоса, привязки устройств и пользователей без голосов."""
    cutoff = cutoff or PURGE_BEFORE
    if not cutoff:
        return 0
    t = ts(cutoff)
    with _db_lock:
        c = db()
        n = c.execute("DELETE FROM votes WHERE created_at < ?", (t,)).rowcount
        c.execute("DELETE FROM devices WHERE created_at < ?", (t,))
        c.execute("DELETE FROM users WHERE created_at < ? AND tg_id NOT IN (SELECT tg_id FROM votes)", (t,))
    if n:
        print(f"удалено тестовых голосов: {n}", file=sys.stderr)
    return n


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "stats":
        print(json.dumps(results(), ensure_ascii=False, indent=1))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        with _db_lock:
            db().executescript("DELETE FROM votes; DELETE FROM users; DELETE FROM devices;")
        print("Голоса и пользователи удалены")
        return
    db()
    purge_before()
    port = int(os.environ.get("PORT", "8091"))
    if not BOT_TOKEN:
        print("VOTE_BOT_TOKEN не задан: вход через Telegram выключен", file=sys.stderr)
    print(f"vote api on :{port}", file=sys.stderr)
    Server(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
