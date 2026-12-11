"""WebSocket /ws/lynx-ingest/: приём потока Lynx от Сборщика LIMIT. Логика в services/ingest_session.py."""

from __future__ import annotations

import asyncio
import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from .services.ingest_session import MAX_MESSAGE, Refused
from .services.ingest_test import open_session

log = logging.getLogger(__name__)

HEARTBEAT = 20  # секунд


def _bearer(scope) -> str:
    for name, value in scope.get("headers") or []:
        if name.lower() == b"authorization":
            text = value.decode("latin1").strip()
            return text[7:].strip() if text.lower().startswith("bearer ") else ""
    return ""


class IngestConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.ingest = None
        self.beat = None
        await self.accept()
        self.ingest = await database_sync_to_async(open_session)(_bearer(self.scope))
        if not self.ingest.valid:
            await self._refuse(Refused("bad_key"))

    async def receive(self, text_data=None, bytes_data=None):
        if self.ingest is None or not self.ingest.valid:
            return
        raw = text_data if text_data is not None else (bytes_data or b"").decode("utf-8", "replace")
        if len(raw) > MAX_MESSAGE:
            return await self._refuse(Refused("too_big"))
        try:
            msg = json.loads(raw)
        except ValueError:
            return await self._refuse(Refused("bad_data"))
        kind = msg.get("t") if isinstance(msg, dict) else None
        try:
            if kind == "hello":
                reply = await database_sync_to_async(self.ingest.hello)(msg)
                if self.beat is None:
                    self.beat = asyncio.ensure_future(self._heartbeat())
            elif kind == "data":
                reply = await database_sync_to_async(self.ingest.data)(msg)
            else:
                return
        except Refused as exc:
            return await self._refuse(exc)
        except Exception:  # noqa: BLE001 сбой на портале: в лог, Сборщик переподключится и пришлёт кусок снова
            log.exception("Сборщик: сообщение %s не обработано", kind)
            return await self.close(code=1011)
        await self.send(text_data=json.dumps(reply, ensure_ascii=False))

    async def _heartbeat(self):
        while True:
            await asyncio.sleep(HEARTBEAT)
            try:
                await database_sync_to_async(self.ingest.heartbeat)()
            except Refused as exc:
                await self._refuse(exc)
                return
            except Exception:  # noqa: BLE001 база недоступна на мгновение: попробуем в следующий раз
                log.warning("Сборщик: проверка соединения не прошла", exc_info=True)

    async def _refuse(self, exc: Refused):
        try:
            await self.send(text_data=json.dumps(exc.message, ensure_ascii=False))
        finally:
            await self.close(code=4000)

    async def disconnect(self, code):
        if self.beat is not None:
            self.beat.cancel()
        if self.ingest is not None and self.ingest.session:
            await database_sync_to_async(self.ingest.close)()
