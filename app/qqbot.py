from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional, Protocol

from .config import Settings

logger = logging.getLogger("qq_bot_webhook.qqbot")


ReplyCallback = Callable[[str], Awaitable[None]]
EventHandler = Callable[["BotEvent"], Awaitable[None]]


@dataclass(frozen=True)
class BotEvent:
    message_id: str
    user_openid: str
    content: str
    reply: ReplyCallback


class BotProvider(Protocol):
    @property
    def connected(self) -> bool: ...

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def send_private_message(self, user_openid: str, content: str) -> str: ...


class QqProviderError(RuntimeError):
    """QQ 平台调用失败。"""


class BotpyProvider:
    """官方 botpy SDK 适配器。"""

    def __init__(self, settings: Settings, on_event: EventHandler):
        self._settings = settings
        self._on_event = on_event
        self._client = None
        self._stop_event: Optional[asyncio.Event] = None
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    async def start(self) -> None:
        if not self._settings.has_qq_credentials:
            raise RuntimeError("QQ_APP_ID 和 QQ_APP_SECRET 必须配置")

        self._stop_event = asyncio.Event()
        backoff = 1
        while not self._stop_event.is_set():
            client = self._build_client()
            self._client = client
            try:
                async with client:
                    await client.start(
                        appid=self._settings.qq_app_id,
                        secret=self._settings.qq_app_secret,
                    )
                backoff = 1
            except asyncio.CancelledError:
                raise
            except Exception:
                self._connected = False
                logger.exception("QQ Gateway 连接异常，将自动重连")
            finally:
                self._connected = False
                self._client = None

            if self._stop_event.is_set():
                break
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
            except asyncio.TimeoutError:
                backoff = min(backoff * 2, 30)

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        client = self._client
        if client is not None and not client.is_closed():
            await client.close()

    async def send_private_message(self, user_openid: str, content: str) -> str:
        client = self._client
        if not self._connected or client is None:
            raise QqProviderError("QQ Gateway 尚未就绪")
        try:
            result = await client.api.post_c2c_message(
                openid=user_openid,
                msg_type=0,
                content=content,
            )
        except Exception as exc:
            raise QqProviderError("QQ 私聊消息发送失败") from exc

        message_id = getattr(result, "id", None)
        if message_id is None and isinstance(result, dict):
            message_id = result.get("id")
        return str(message_id or "")

    def _build_client(self):
        try:
            import botpy
            from botpy.message import C2CMessage
        except ImportError as exc:
            raise RuntimeError("未安装 qq-botpy，请先安装项目依赖") from exc

        provider = self

        class Client(botpy.Client):
            async def on_ready(self):
                provider._connected = True
                logger.info("QQ Bot Gateway 已连接")

            async def on_c2c_message_create(self, message: C2CMessage):
                await provider._dispatch_message(message)

        return Client(
            intents=botpy.Intents(public_messages=True),
            bot_log=False,
        )

    async def _dispatch_message(self, message) -> None:
        author = getattr(message, "author", None)
        user_openid = getattr(author, "user_openid", None)
        if not user_openid:
            logger.warning("收到缺少 user_openid 的 C2C 消息")
            return

        async def reply(content: str) -> None:
            await message.reply(msg_type=0, content=content)

        event = BotEvent(
            message_id=str(message.id),
            user_openid=str(user_openid),
            content=str(getattr(message, "content", "") or ""),
            reply=reply,
        )
        await self._on_event(event)
