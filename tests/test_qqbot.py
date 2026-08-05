import pytest

from app.config import Settings
from app.qqbot import BotpyProvider


class FakeAuthor:
    user_openid = "openid-1"


class FakeMessage:
    id = "message-1"
    content = "hello"
    author = FakeAuthor()

    def __init__(self):
        self.replies = []

    async def reply(self, **kwargs):
        self.replies.append(kwargs)


@pytest.mark.asyncio
async def test_botpy_event_is_normalized_and_reply_is_available():
    received = []

    async def on_event(event):
        received.append(event)
        await event.reply("收到")

    provider = BotpyProvider(
        Settings(qq_app_id="app-1", qq_app_secret="secret"),
        on_event,
    )
    message = FakeMessage()

    await provider._dispatch_message(message)

    assert len(received) == 1
    assert received[0].message_id == "message-1"
    assert received[0].user_openid == "openid-1"
    assert received[0].content == "hello"
    assert message.replies == [{"msg_type": 0, "content": "收到"}]


@pytest.mark.asyncio
async def test_botpy_event_without_openid_is_ignored():
    received = []

    async def on_event(event):
        received.append(event)

    provider = BotpyProvider(
        Settings(qq_app_id="app-1", qq_app_secret="secret"),
        on_event,
    )
    message = FakeMessage()
    message.author.user_openid = None

    await provider._dispatch_message(message)

    assert received == []
