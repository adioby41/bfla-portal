"""Тестовый ключ Сборщика LIMIT: проверить связь до соревнования.

По тестовому ключу портал отвечает как обычно (welcome, ack), но ничего не пишет ни в какое соревнование:
на странице «Приёмник Lynx» видно, какие ноутбуки и каналы на связи, сколько пришло и последние строки."""

from __future__ import annotations

import base64
import binascii
import secrets
import time

from django.utils import timezone

from ..models import IngestTestFeed, IngestTestKey
from . import field_stream as fs
from .ingest_key import ALPHABET
from .ingest_session import CHANNELS, MAX_CHUNK, RATE_LIMIT, RATE_WINDOW, SAFE, Refused, _key, _nb

PREFIX = "BFLA-TEST-"
TAIL = 3000          # символов последних данных на канал


def current() -> IngestTestKey | None:
    return IngestTestKey.objects.order_by("-pk").first()


def issue() -> str:
    """Новый тестовый ключ: старый перестаёт приниматься, прошлые данные теста стираются."""
    key = PREFIX + "".join(secrets.choice(ALPHABET) for _ in range(24))
    IngestTestKey.objects.all().delete()
    IngestTestFeed.objects.all().delete()
    IngestTestKey.objects.create(key=key)
    return key


def is_test(key: str) -> bool:
    return (key or "").strip().startswith(PREFIX)


def _valid(key: str) -> bool:
    return IngestTestKey.objects.filter(key=(key or "").strip()).exists()


def text(chunk: bytes) -> str:
    """Байты Lynx в читаемый текст: UTF-16 (нулевые байты или кириллица), UTF-8 или cp1251.
    Нулевых символов в ответе нет: PostgreSQL не принимает их в текстовом поле (иначе падает приём)."""
    if chunk and (chunk.count(0) * 3 >= len(chunk) or _utf16_cyrillic(chunk)):
        if _utf16_cyrillic(chunk[1:]) and not _utf16_cyrillic(chunk):
            chunk = chunk[1:]                       # кусок начался с середины символа UTF-16
        out = chunk.decode("utf-16-le", "replace")
    else:
        try:
            out = chunk.decode("utf-8")
        except UnicodeDecodeError:
            out = chunk.decode("cp1251", "replace")
    return out.replace("\x00", "")


def _utf16_cyrillic(chunk: bytes) -> bool:
    """UTF-16LE латиницы и кириллицы: каждый второй байт 0x00 или 0x04 (с кириллицей нулей почти нет)."""
    odd = chunk[1::2]
    return len(odd) >= 4 and (odd.count(0) + odd.count(4)) * 10 >= len(odd) * 9


class TestSession:
    """Тот же разговор, что у IngestSession, но без соревнования."""

    def __init__(self, key: str) -> None:
        self.key = (key or "").strip()
        self.valid = _valid(self.key)
        self.session = ""
        self.node = ""
        self.app = ""
        self.feeds: dict[tuple[str, int], IngestTestFeed] = {}
        self._decoders: dict[tuple[str, int], fs.StreamDecoder] = {}
        self._times: list[float] = []

    def check(self) -> None:
        if not _valid(self.key):
            raise Refused("bad_key")

    def hello(self, msg: dict) -> dict:
        self.check()
        session = SAFE.sub("", str(msg.get("session") or ""))[:64]
        if not session:
            raise Refused("bad_hello")
        self.session = session
        self.node = str(msg.get("node") or "")[:100] or "без названия"
        self.app = str(msg.get("app") or "")[:60]
        last = {}
        for item in msg.get("channels") or []:
            if not isinstance(item, dict) or item.get("ch") not in CHANNELS:
                continue
            feed = self._feed(item["ch"], _nb(item["ch"], item.get("nb")))
            last[_key(feed.ch, feed.nb)] = feed.last_seq
        return {"t": "welcome", "competition": "Тест связи (данные никуда не пишутся)", "last": last}

    def _feed(self, ch: str, nb: int) -> IngestTestFeed:
        feed, _ = IngestTestFeed.objects.get_or_create(session=self.session, ch=ch, nb=nb)
        feed.node, feed.app, feed.last_seen = self.node, self.app, timezone.now()
        feed.save(update_fields=["node", "app", "last_seen"])
        self.feeds[(ch, nb)] = feed
        return feed

    def data(self, msg: dict) -> dict:
        if not self.session:
            raise Refused("bad_hello")
        now = time.monotonic()
        self._times = [t for t in self._times if now - t < RATE_WINDOW]
        if len(self._times) >= RATE_LIMIT:
            raise Refused("too_fast")
        self._times.append(now)
        ch = msg.get("ch")
        if ch not in CHANNELS:
            raise Refused("bad_channel", ch=str(ch)[:16])
        nb = _nb(ch, msg.get("nb"))
        try:
            seq = int(msg.get("seq"))
            chunk = base64.b64decode(str(msg.get("b64") or ""), validate=True)
        except (TypeError, ValueError, binascii.Error):
            raise Refused("bad_data", ch=ch) from None
        if seq < 1 or len(chunk) > MAX_CHUNK:
            raise Refused("bad_data", ch=ch)
        feed = self.feeds.get((ch, nb)) or self._feed(ch, nb)
        ack = {"t": "ack", "ch": ch, "seq": seq, **({"nb": nb} if nb else {})}
        if seq <= feed.last_seq:
            return ack
        feed.last_seq, feed.last_seen = seq, timezone.now()
        feed.packets += 1
        feed.bytes += len(chunk)
        feed.tail = (feed.tail + text(chunk))[-TAIL:]
        fields = ["last_seq", "last_seen", "packets", "bytes", "tail"]
        if ch == "field_board" and self._timer(feed, nb, chunk):
            fields += ["timer", "timer_at"]
        feed.save(update_fields=fields)
        return ack

    def _timer(self, feed: IngestTestFeed, nb: int, chunk: bytes) -> bool:
        """Таймер попытки из табло FieldLynx: последнее значение, как его покажет онлайн."""
        decoder = self._decoders.setdefault(("field_board", nb), fs.StreamDecoder())
        found = False
        for frame in decoder.feed(chunk):
            row = fs.parse_frame(frame)
            if isinstance(row, fs.TimerRow):
                feed.timer, feed.timer_at, found = row.text.strip()[:16], timezone.now(), True
        return found

    def heartbeat(self) -> None:
        self.check()
        if self.feeds:
            IngestTestFeed.objects.filter(pk__in=[f.pk for f in self.feeds.values()]).update(last_seen=timezone.now())

    def close(self) -> None:
        pass


def open_session(key: str):
    """Сессия по ключу из заголовка: тестовая или соревнования."""
    from .ingest_session import IngestSession

    return TestSession(key) if is_test(key) else IngestSession(key)


def _frames(tail: str) -> list[str]:
    decoder = fs.StreamDecoder()
    decoder.encoding = "utf-16-le"                  # хвост уже текст: кодируем обратно и режем на кадры тем же разборщиком
    return decoder.feed(tail.encode("utf-16-le"))


def parsed(ch: str, tail: str, limit: int = 6) -> list[str]:
    """Как портал понял последние кадры канала: те же разборщики, что при приёме в соревнование."""
    from . import finish_stream as finish

    out: list[str] = []
    for frame in _frames(tail or ""):
        if ch in ("finish", "finish_board"):
            run = finish.parse_run(frame)
            if run is None:
                continue
            first = next((r for r in run.rows if r.place == 1), run.rows[0] if run.rows else None)
            lead = f" · 1) №{first.bib} {first.name} {first.time}" if first else ""
            wind = f" · ветер {run.wind_text}" if run.wind_text else ""
            out.append(f"вид {run.event_no} «{run.event_name}», забег {run.heat}: {len(run.rows)} строк{wind}{lead}"
                       + (" · ОФИЦ." if run.lynx_official else ""))
            continue
        row = fs.parse_frame(frame)
        if isinstance(row, fs.FieldRow):           # таймер показан отдельной колонкой
            what = f"попытка {row.attempt}: {row.mark}" if row.mark else "вызван на сектор"
            wind = f" ({row.wind})" if row.wind else ""
            out.append(f"вид {row.event_no} «{row.event_name}» · №{row.bib} {row.name} · {what}{wind}")
    unique = [line for i, line in enumerate(out) if i == 0 or line != out[i - 1]]   # пакет ветра повторяет строку
    return unique[-limit:]
