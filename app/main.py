from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager, suppress
from time import perf_counter
from typing import Any, AsyncIterator, Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .config import Settings
from .database import Database
from .models import SendMessageRequest, SendMessageResponse
from .qqbot import BotProvider, BotpyProvider, QqProviderError
from .services import RegistrationService

logger = logging.getLogger("uvicorn.error")
REQUEST_ID_HEADER = "X-Request-ID"
SENSITIVE_LOG_KEYS = {
    "access_token",
    "app_secret",
    "authorization",
    "cookie",
    "token",
    "user_openid",
}


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


def _client_host(request: Request) -> str:
    return request.client.host if request.client else "-"


def _safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return f"<string length={len(value)}>"
    if isinstance(value, (bytes, bytearray)):
        return f"<bytes length={len(value)}>"
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in SENSITIVE_LOG_KEYS:
                result[key_text] = "<redacted>"
            else:
                result[key_text] = _safe_value(item)
        return result
    if isinstance(value, (list, tuple, set)):
        return [_safe_value(item) for item in value]
    return f"<{type(value).__name__}>"


def _request_body_summary(body: Any) -> Any:
    if not isinstance(body, Mapping):
        return _safe_value(body)

    summary = {}
    for key, value in body.items():
        key_text = str(key)
        if key_text.lower() in SENSITIVE_LOG_KEYS:
            summary[key_text] = "<redacted>"
        elif key_text.lower() in {"title", "content"}:
            summary[key_text] = {
                "type": type(value).__name__,
                "length": len(value) if isinstance(value, str) else None,
            }
        else:
            summary[key_text] = _safe_value(value)
    return summary


def _validation_details(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    details = []
    for error in errors:
        location = error.get("loc", ())
        detail = {
            "type": error.get("type"),
            "loc": list(location) if isinstance(location, (tuple, list)) else [location],
            "message": error.get("msg"),
        }
        if "input" in error:
            detail["input"] = _safe_value(error["input"])
        if "ctx" in error:
            detail["context"] = _safe_value(error["ctx"])
        details.append(detail)
    return details


def create_app(
    settings: Optional[Settings] = None,
    database: Optional[Database] = None,
    bot_provider: Optional[BotProvider] = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    app_database = database or Database(app_settings.database_path)
    provider_holder = {"provider": bot_provider}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if provider_holder["provider"] is None and not app_settings.has_qq_credentials:
            raise RuntimeError("QQ_APP_ID 和 QQ_APP_SECRET 必须配置")

        app_database.connect()
        app_database.initialize()
        registration_service = RegistrationService(
            database=app_database,
            bot_app_id=app_settings.qq_app_id,
        )
        provider = provider_holder["provider"]
        if provider is None:
            provider = BotpyProvider(
                settings=app_settings,
                on_event=registration_service.handle_event,
            )
            provider_holder["provider"] = provider

        app.state.settings = app_settings
        app.state.database = app_database
        app.state.bot_provider = provider
        app.state.registration_service = registration_service
        start_task = asyncio.create_task(provider.start())
        try:
            yield
        finally:
            await provider.stop()
            if not start_task.done():
                start_task.cancel()
            with suppress(asyncio.CancelledError):
                try:
                    await start_task
                except Exception:
                    logger.exception("QQ Bot 后台任务退出时出现异常")
            app_database.close()

    app = FastAPI(
        title="QQ Webhook Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def log_requests(http_request: Request, call_next):
        request_id = http_request.headers.get(REQUEST_ID_HEADER, "").strip()
        request_id = request_id.replace("\r", "").replace("\n", "")[:64]
        if not request_id:
            request_id = uuid4().hex
        http_request.state.request_id = request_id
        started_at = perf_counter()

        logger.info(
            "收到接口请求 request_id=%s method=%s path=%s client=%s",
            request_id,
            http_request.method,
            http_request.url.path,
            _client_host(http_request),
        )
        try:
            response = await call_next(http_request)
        except Exception:
            logger.exception(
                "接口请求异常 request_id=%s method=%s path=%s client=%s",
                request_id,
                http_request.method,
                http_request.url.path,
                _client_host(http_request),
            )
            raise

        duration_ms = (perf_counter() - started_at) * 1000
        response.headers[REQUEST_ID_HEADER] = request_id
        logger.info(
            "接口请求完成 request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
            request_id,
            http_request.method,
            http_request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(
        http_request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = _request_id(http_request)
        details = _validation_details(exc.errors())
        body_summary = _request_body_summary(exc.body)
        logger.warning(
            "请求参数校验失败 request_id=%s method=%s path=%s client=%s errors=%s body=%s",
            request_id,
            http_request.method,
            http_request.url.path,
            _client_host(http_request),
            details,
            body_summary,
        )
        return JSONResponse(
            status_code=422,
            content={
                "detail": details,
                "error": {
                    "code": "validation_error",
                    "message": "请求参数校验失败",
                    "request_id": request_id,
                },
                "request_id": request_id,
            },
            headers={REQUEST_ID_HEADER: request_id},
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        http_request: Request,
        exc: HTTPException,
    ) -> JSONResponse:
        request_id = _request_id(http_request)
        logger.warning(
            "接口业务错误 request_id=%s method=%s path=%s client=%s status=%s detail=%s",
            request_id,
            http_request.method,
            http_request.url.path,
            _client_host(http_request),
            exc.status_code,
            _safe_value(exc.detail),
        )
        headers = dict(exc.headers or {})
        headers[REQUEST_ID_HEADER] = request_id
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": jsonable_encoder(exc.detail),
                "request_id": request_id,
            },
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        http_request: Request,
        exc: Exception,
    ) -> JSONResponse:
        request_id = _request_id(http_request)
        logger.exception(
            "接口未处理异常 request_id=%s method=%s path=%s client=%s",
            request_id,
            http_request.method,
            http_request.url.path,
            _client_host(http_request),
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "internal_error",
                    "message": "服务内部错误",
                    "request_id": request_id,
                },
                "request_id": request_id,
            },
            headers={REQUEST_ID_HEADER: request_id},
        )

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict:
        provider = provider_holder["provider"]
        if not app_database.is_ready or provider is None or not provider.connected:
            raise HTTPException(
                status_code=503,
                detail={"code": "not_ready", "message": "服务尚未就绪"},
            )
        return {"status": "ready"}

    @app.post("/webhook", response_model=SendMessageResponse)
    async def webhook(
        http_request: Request,
        payload: SendMessageRequest,
    ) -> SendMessageResponse:
        request_id = _request_id(http_request)
        combined_message = payload.combined_message
        logger.info(
            "Webhook 请求参数已解析 request_id=%s qq_number=%s "
            "title_length=%d content_length=%d combined_message_length=%d",
            request_id,
            payload.qq_number,
            len(payload.title),
            len(payload.content),
            len(combined_message),
        )

        if len(combined_message) > app_settings.max_message_length:
            logger.warning(
                "Webhook 请求失败 request_id=%s code=message_too_long "
                "qq_number=%s combined_message_length=%d max_length=%d",
                request_id,
                payload.qq_number,
                len(combined_message),
                app_settings.max_message_length,
            )
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "message_too_long",
                    "message": (
                        f"标题和内容合并后长度不能超过 {app_settings.max_message_length} 个字符"
                    ),
                },
            )

        provider = provider_holder["provider"]
        if provider is None or not provider.connected:
            raise HTTPException(
                status_code=503,
                detail={"code": "qq_not_ready", "message": "QQ Bot 尚未就绪"},
            )

        user_openid = app_database.get_user_openid(
            bot_app_id=app_settings.qq_app_id,
            qq_number=payload.qq_number,
        )
        if user_openid is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "binding_not_found", "message": "QQ号尚未注册"},
            )

        try:
            message_id = await provider.send_private_message(
                user_openid=user_openid,
                content=combined_message,
            )
        except QqProviderError as exc:
            raise HTTPException(
                status_code=502,
                detail={"code": "qq_api_error", "message": "QQ消息发送失败"},
            ) from exc
        except Exception as exc:
            logger.exception("Webhook 消息发送出现未处理异常")
            raise HTTPException(
                status_code=502,
                detail={"code": "qq_api_error", "message": "QQ消息发送失败"},
            ) from exc

        return SendMessageResponse(
            qq_number=payload.qq_number,
            message_id=message_id,
        )

    return app


app = create_app()
