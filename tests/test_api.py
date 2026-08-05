import logging

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import Database
from app.main import create_app
from app.qqbot import QqProviderError


class FakeProvider:
    def __init__(self):
        self.connected = False
        self.sent = []

    async def start(self):
        self.connected = True

    async def stop(self):
        self.connected = False

    async def send_private_message(self, user_openid, content):
        self.sent.append((user_openid, content))
        return "message-1"


class FailingProvider(FakeProvider):
    async def send_private_message(self, user_openid, content):
        raise QqProviderError("模拟 QQ API 错误")


def create_test_app(tmp_path, provider=None):
    database = Database(str(tmp_path / "qq-bot.db"))
    database.connect()
    database.initialize()
    database.register_binding("app-1", "123456", "openid-1")
    provider = provider or FakeProvider()
    settings = Settings(
        qq_app_id="app-1",
        qq_app_secret="secret",
        database_path=str(tmp_path / "qq-bot.db"),
        app_port=9002,
    )
    return create_app(settings, database, provider), provider


def test_webhook_sends_to_registered_user(tmp_path):
    app, provider = create_test_app(tmp_path)

    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            json={"qq_number": "123456", "title": "问候", "content": "你好"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "qq_number": "123456",
        "message_id": "message-1",
    }
    assert provider.sent == [("openid-1", "问候\n你好")]


def test_webhook_rejects_unknown_user_and_invalid_payload(tmp_path):
    app, _ = create_test_app(tmp_path)

    with TestClient(app) as client:
        unknown = client.post(
            "/webhook",
            json={"qq_number": "654321", "title": "问候", "content": "你好"},
        )
        invalid = client.post(
            "/webhook",
            json={"qq_number": "12", "title": "标题", "content": " "},
        )
        too_long = client.post(
            "/webhook",
            json={"qq_number": "123456", "title": "标题", "content": "a" * 2000},
        )

    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "binding_not_found"
    assert invalid.status_code == 422
    assert too_long.status_code == 422
    assert too_long.json()["detail"]["code"] == "message_too_long"


def test_health_and_readiness(tmp_path):
    app, _ = create_test_app(tmp_path)

    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ready"}


def test_webhook_maps_qq_provider_failure_to_502(tmp_path):
    app, _ = create_test_app(tmp_path, FailingProvider())

    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            json={"qq_number": "123456", "title": "问候", "content": "你好"},
        )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "qq_api_error"


def test_validation_error_returns_details_and_is_logged(tmp_path, caplog):
    app, _ = create_test_app(tmp_path)

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with TestClient(app) as client:
            response = client.post(
                "/webhook",
                headers={"X-Request-ID": "debug-422"},
                json={"qq_number": "12", "title": "标题", "content": " "},
            )

    body = response.json()
    assert response.status_code == 422
    assert response.headers["X-Request-ID"] == "debug-422"
    assert body["error"] == {
        "code": "validation_error",
        "message": "请求参数校验失败",
        "request_id": "debug-422",
    }
    assert any(
        "请求参数校验失败" in record.message and "debug-422" in record.message
        for record in caplog.records
    )
    assert {tuple(detail["loc"]) for detail in body["detail"]} == {
        ("body", "qq_number"),
        ("body", "content"),
    }


def test_real_provider_requires_qq_credentials(tmp_path):
    app = create_app(
        Settings(
            database_path=str(tmp_path / "qq-bot.db"),
            qq_app_id="",
            qq_app_secret="",
        )
    )

    with pytest.raises(RuntimeError, match="QQ_APP_ID"):
        with TestClient(app):
            pass
