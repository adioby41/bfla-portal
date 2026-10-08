import asyncio
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.lynx.services import capture, ports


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

        async def main():
            await capture.serve(port_list, opts["host"], recorder, asyncio.Event(), log=log)

        asyncio.run(main())
