"""Приёмник /ws/lynx-ingest/: одно соединение Сборщика LIMIT (ТЗ «Портал: приём Lynx от Сборщиков LIMIT»).

Вся логика здесь, синхронно и без WebSocket: проверка ключа, hello → welcome, data → ack, повторы по seq,
занятость канала, сырой поток в файл. Потребитель WebSocket (apps/lynx/consumers.py) только передаёт сообщения."""

from __future__ import annotations

import base64
import binascii
import logging
import re
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.competitions.models import Competition

from ..models import IngestCursor
from . import ingest, ingest_key

log = logging.getLogger(__name__)

CHANNELS = ("finish", "finish_board", "field", "field_board", "reaction")
SECTOR_CHANNELS = ("field", "field_board")
BOARD = ("finish_board", "field_board")
MAX_NB = 15                       # автопоиск Сборщика нумерует секторы 1–15
BUSY_FOR = timedelta(seconds=60)  # канал занят ноутбуком, который был на связи меньше минуты назад
MAX_MESSAGE = 128 * 1024          # сообщение JSON целиком
MAX_CHUNK = 64 * 1024             # байтов Lynx в одном куске
RATE_WINDOW = 10.0                # секунд
RATE_LIMIT = 3000                 # сообщений за окно: догон очереди после обрыва укладывается с запасом
SAFE = re.compile(r"[^A-Za-z0-9_-]")


class Refused(Exception):
    """Ответ ошибкой и закрытие соединения."""

    def __init__(self, code: str, **extra) -> None:
        super().__init__(code)
        self.message = {"t": "error", "code": code, **extra}


def _nb(ch: str, value) -> int:
    if ch not in SECTOR_CHANNELS:
        return 0
    try:
        nb = int(value)
    except (TypeError, ValueError):
        raise Refused("bad_channel", ch=ch) from None
    if not 1 <= nb <= MAX_NB:
        raise Refused("bad_channel", ch=ch, nb=nb)
    return nb


def _key(ch: str, nb: int) -> str:
    return f"{ch}:{nb}" if nb else ch


class IngestSession:
    def __init__(self, key: str) -> None:
        self.competition: Competition | None = ingest_key.find(key)
        self.key_hash = ingest_key.digest(key) if self.competition else ""
        self.session = ""
        self.node = ""
        self.app = ""
        self.cursors: dict[tuple[str, int], IngestCursor] = {}
        self.feeder: ingest.StreamFeeder | None = None
        self._times: list[float] = []
        self.replay_due = False           # кусок не разобрался: на ближайшей проверке связи сверить с сырым потоком

    @property
    def valid(self) -> bool:
        return self.competition is not None

    # ── подключение ──────────────────────────────────────────────────────────────────────────────────────────
    def check(self) -> None:
        """Ключ ещё действует, соревнование сегодня, приём включён. Иначе Refused."""
        if self.competition is None:
            raise Refused("bad_key")
        comp = Competition.objects.filter(pk=self.competition.pk).first()
        if comp is None or comp.lynx_key_hash != self.key_hash:
            raise Refused("bad_key")                 # выпущен новый ключ: старый больше не принимается
        self.competition = comp
        if self.feeder is not None:
            self.feeder.competition = comp
        code = ingest_key.refusal(comp)
        if code:
            raise Refused(code)

    def hello(self, msg: dict) -> dict:
        self.check()
        session = SAFE.sub("", str(msg.get("session") or ""))[:64]
        if not session:
            raise Refused("bad_hello")
        self.session = session
        self.node = str(msg.get("node") or "")[:100] or "без названия"
        self.app = str(msg.get("app") or "")[:60]
        self.feeder = ingest.StreamFeeder(self.competition, self.node)
        last = {}
        for item in msg.get("channels") or []:
            if not isinstance(item, dict) or item.get("ch") not in CHANNELS:
                continue
            ch = item["ch"]
            cursor = self._claim(ch, _nb(ch, item.get("nb")))
            last[_key(ch, cursor.nb)] = cursor.last_seq
        self.replay()                    # переподключение (в том числе после перезапуска портала): дочитать несохранённое
        return {"t": "welcome", "competition": self.competition.name, "last": last}

    def replay(self) -> None:
        """Сверка с сырым потоком: что сохранено в файл, но не попало в базу, дописывается само."""
        from . import raw_replay

        self.replay_due = False
        try:
            raw_replay.reconcile(self.competition)
        except Exception:  # noqa: BLE001 сверка не должна мешать приёму
            log.exception("Сборщик %s: сверка с сырым потоком не прошла", self.node)

    def _claim(self, ch: str, nb: int) -> IngestCursor:
        """Занять канал за этим ноутбуком. Занят другим, кто на связи: channel_busy."""
        now = timezone.now()
        busy = (IngestCursor.objects.filter(competition=self.competition, ch=ch, nb=nb, refused_by="",
                                            last_seen__gte=now - BUSY_FOR)
                .exclude(session=self.session).order_by("-last_seen").first())
        cursor, _ = IngestCursor.objects.get_or_create(competition=self.competition, session=self.session, ch=ch,
                                                       nb=nb)
        if busy is not None:
            cursor.refused_by, cursor.refused_at, cursor.node, cursor.app = busy.node, now, self.node, self.app
            cursor.save(update_fields=["refused_by", "refused_at", "node", "app"])
            raise Refused("channel_busy", ch=ch, **({"nb": nb} if nb else {}), by=busy.node)
        cursor.node, cursor.app, cursor.last_seen, cursor.refused_by, cursor.refused_at = (
            self.node, self.app, now, "", None)
        cursor.save(update_fields=["node", "app", "last_seen", "refused_by", "refused_at"])
        if self.feeder is not None:
            # своё продолжение (обрыв связи): кадр мог прерваться на последнем куске, буфер берём из сырого потока;
            # новый ноутбук на канале начинает с чистого буфера
            tail = self._raw_tail(ch, nb) if cursor.last_seq else b""
            self.feeder.prime(ch, nb, tail) if tail else self.feeder.reset(ch, nb)
        self.cursors[(ch, nb)] = cursor
        return cursor

    # ── данные ───────────────────────────────────────────────────────────────────────────────────────────────
    def data(self, msg: dict) -> dict:
        if not self.session:
            raise Refused("bad_hello")
        self._rate()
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
        cursor = self.cursors.get((ch, nb)) or self._claim(ch, nb)
        ack = {"t": "ack", "ch": ch, "seq": seq, **({"nb": nb} if nb else {})}
        if seq <= cursor.last_seq:
            return ack                             # повтор: уже принят, только подтвердить
        if seq != cursor.last_seq + 1 and ch not in BOARD:
            log.warning("Сборщик %s: %s пропуск %s → %s", self.node, _key(ch, nb), cursor.last_seq, seq)
        self._save_raw(ch, nb, chunk)
        note = ""
        try:
            self.feeder.last_frames = []
            self.feeder.feed(ch, nb, chunk)
        except Exception as exc:  # noqa: BLE001 ошибка разбора не должна останавливать приём: сырой поток сохранён
            log.exception("Сборщик %s: не разобран кусок %s #%s", self.node, _key(ch, nb), seq)
            self.replay_due = True
            note = f"ОШИБКА РАЗБОРА: {type(exc).__name__}"
        self._save_log(ch, nb, seq, len(chunk), note)
        now = timezone.now()
        cursor.last_seq, cursor.last_seen, cursor.acked_at = seq, now, now
        cursor.save(update_fields=["last_seq", "last_seen", "acked_at"])
        return ack

    def _rate(self) -> None:
        now = time.monotonic()
        self._times = [t for t in self._times if now - t < RATE_WINDOW]
        if len(self._times) >= RATE_LIMIT:
            raise Refused("too_fast")
        self._times.append(now)

    def _raw_path(self, ch: str, nb: int) -> Path:
        day = timezone.localdate().isoformat()
        return (Path(settings.LYNX_LOG_DIR) / "ingest" / day
                / f"c{self.competition.pk}-{ch}{nb or ''}-{self.session[:32]}.raw")

    def _save_raw(self, ch: str, nb: int, chunk: bytes) -> None:
        """Сырой поток по каналу в файл: для повторного разбора и спорных случаев."""
        try:
            path = self._raw_path(ch, nb)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "ab") as f:
                f.write(chunk)
        except OSError:
            log.warning("Сборщик: сырой поток не записан", exc_info=True)

    def _save_log(self, ch: str, nb: int, seq: int, size: int, note: str = "") -> None:
        """Журнал прихода рядом с сырым потоком (тот же файл .log): когда пришёл кусок и что в нём было.
        Табло (таймеры) пишется только при кадрах, отличных от таймера: их сотни в минуту."""
        frames = [f for f in (self.feeder.last_frames if self.feeder else []) if not f.startswith("таймер")]
        if ch in BOARD and not frames and not note:
            return
        try:
            stamp = timezone.localtime().strftime("%H:%M:%S.%f")[:-3]
            line = f"{stamp} #{seq} {size} байт"
            if frames:
                line += " | " + "; ".join(dict.fromkeys(frames))
            if note:
                line += " | " + note
            with open(self._raw_path(ch, nb).with_suffix(".log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            log.warning("Сборщик: журнал прихода не записан", exc_info=True)

    def _raw_tail(self, ch: str, nb: int) -> bytes:
        """Конец уже принятого потока (до 64 КБ, с чётного байта: UTF-16 не сбивается). Для реакции пусто."""
        try:
            path = self._raw_path(ch, nb)
            if not path.is_file():
                return b""
            if ch == "reaction":                     # блоки RIF законченные, хвост не нужен
                return b""
            size = path.stat().st_size
            start = max(0, size - MAX_CHUNK) & ~1
            with open(path, "rb") as f:
                f.seek(start)
                return f.read()
        except OSError:
            return b""

    # ── пока соединение открыто ──────────────────────────────────────────────────────────────────────────────
    def heartbeat(self) -> None:
        """Раз в 20 секунд: ключ и приём ещё действуют, каналы отмечены «на связи» (даже без данных)."""
        self.check()
        if self.replay_due:
            self.replay()
        if self.cursors:
            IngestCursor.objects.filter(pk__in=[c.pk for c in self.cursors.values()]).update(
                last_seen=timezone.now())

    def close(self) -> None:
        """Ноутбук отключился: канал освобождается через минуту (BUSY_FOR), запасной может его занять."""
