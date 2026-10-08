import asyncio
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from django.db import close_old_connections

from apps.lynx.services import capture, ingest, ports


class Command(BaseCommand):
    help = "Тестовый приёмник Lynx: слушает порты и пишет всё пришедшее в лог (для записи настоящего потока)"

    def add_arguments(self, parser):
        default = ",".join(str(p) for p in ports.PORTS)
        parser.add_argument("--ports", default=os.environ.get("LYNX_PORTS", default))
        parser.add_argument("--host", default="0.0.0.0")
        parser.add_argument("--dir", default=str(settings.LYNX_LOG_DIR))

    def handle(self, *args, **opts):
        recorder = capture.Recorder(Path(opts["dir"]))
        port_list = ports.parse_ports(opts["ports"])

        def log(message: str) -> None:
            self.stdout.write(message)
            self.stdout.flush()

        router = ingest.Router()

        def on_data(port: int, peer: str, data: bytes) -> None:
            close_old_connections()
            try:
                router.feed(port, peer, data)
            finally:
                close_old_connections()

        async def main():
            await capture.serve(port_list, opts["host"], recorder, asyncio.Event(), log=log, on_data=on_data,
                                on_close=router.close)

        asyncio.run(main())
