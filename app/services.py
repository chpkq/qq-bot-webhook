from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional

from .database import Database, RegistrationResult
from .qqbot import BotEvent

logger = logging.getLogger("qq_bot_webhook.services")

QQ_NUMBER_PATTERN = re.compile(r"^[1-9]\d{4,11}$")
REGISTER_PREFIX_PATTERN = re.compile(r"^/(?:register|注册)(?:\s+|$)", re.IGNORECASE)


@dataclass(frozen=True)
class RegistrationCommand:
    qq_number: Optional[str]


def parse_registration_command(content: str) -> Optional[RegistrationCommand]:
    normalized = content.strip()
    match = REGISTER_PREFIX_PATTERN.match(normalized)
    if not match:
        return None
    argument = normalized[match.end() :].strip()
    if QQ_NUMBER_PATTERN.fullmatch(argument):
        return RegistrationCommand(argument)
    return RegistrationCommand(None)


class RegistrationService:
    def __init__(self, database: Database, bot_app_id: str):
        self._database = database
        self._bot_app_id = bot_app_id

    async def handle_event(self, event: BotEvent) -> None:
        command = parse_registration_command(event.content)
        if command is None:
            return

        if not self._database.mark_event_processed(
            self._bot_app_id,
            event.message_id,
        ):
            return

        if command.qq_number is None:
            await self._reply_safely(event, "用法：/register <QQ号> 或 /注册 <QQ号>")
            return

        result = self._database.register_binding(
            bot_app_id=self._bot_app_id,
            qq_number=command.qq_number,
            user_openid=event.user_openid,
        )
        await self._reply_safely(event, _registration_message(result))

    async def _reply_safely(self, event: BotEvent, content: str) -> None:
        try:
            await event.reply(content)
        except Exception:
            logger.exception("QQ 注册结果回复失败")


def _registration_message(result: RegistrationResult) -> str:
    if result.status == "created":
        return f"注册成功：QQ号 {result.qq_number} 已绑定。"
    if result.status == "unchanged":
        return f"QQ号 {result.qq_number} 已完成注册。"
    if result.status == "qq_conflict":
        return "注册失败：该 QQ 号已经绑定其他用户。"
    if result.status == "openid_conflict":
        return "注册失败：当前 QQ 用户已经绑定其他 QQ 号。"
    return "注册失败，请稍后重试。"
