"""WebSocket онлайн-страницы: сервер сообщает браузеру, что появились новые данные, браузер сразу их подтягивает."""

from channels.generic.websocket import AsyncJsonWebsocketConsumer


def group_name(competition_id: int) -> str:
    return f"online-{competition_id}"


class OnlineConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.group = group_name(int(self.scope["url_route"]["kwargs"]["pk"]))
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def online_event(self, event):
        await self.send_json(event["payload"])
