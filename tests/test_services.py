import pytest

from app.database import Database
from app.qqbot import BotEvent
from app.services import RegistrationService, parse_registration_command


def create_database(tmp_path):
    database = Database(str(tmp_path / "qq-bot.db"))
    database.connect()
    database.initialize()
    return database


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("/register 123456", "123456"),
        ("/REGISTER 123456", "123456"),
        ("/注册 123456", "123456"),
        ("/register", None),
        ("/register abc", None),
        ("register 123456", "not-command"),
    ],
)
def test_parse_registration_command(content, expected):
    result = parse_registration_command(content)
    if expected == "not-command":
        assert result is None
    else:
        assert result is not None
        assert result.qq_number == expected


@pytest.mark.asyncio
async def test_registration_command_saves_binding_and_replies(tmp_path):
    database = create_database(tmp_path)
    service = RegistrationService(database, "app-1")
    replies = []

    async def reply(content):
        replies.append(content)

    await service.handle_event(
        BotEvent(
            message_id="message-1",
            user_openid="openid-1",
            content="/注册 123456",
            reply=reply,
        )
    )

    assert database.get_user_openid("app-1", "123456") == "openid-1"
    assert replies == ["注册成功：QQ号 123456 已绑定。"]

    await service.handle_event(
        BotEvent(
            message_id="message-1",
            user_openid="openid-1",
            content="/注册 123456",
            reply=reply,
        )
    )
    assert replies == ["注册成功：QQ号 123456 已绑定。"]
    database.close()
