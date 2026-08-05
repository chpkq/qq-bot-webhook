from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping, Optional


@dataclass(frozen=True)
class Settings:
    """应用运行配置。"""

    qq_app_id: str = ""
    qq_app_secret: str = ""
    app_host: str = "0.0.0.0"
    app_port: int = 9002
    database_path: str = "/data/qq-bot.db"
    max_message_length: int = 2000

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Settings":
        values = env if env is not None else os.environ
        return cls(
            qq_app_id=values.get("QQ_APP_ID", ""),
            qq_app_secret=values.get("QQ_APP_SECRET", ""),
            app_host=values.get("APP_HOST", "0.0.0.0"),
            app_port=int(values.get("APP_PORT", "9002")),
            database_path=values.get("DATABASE_PATH", "/data/qq-bot.db"),
            max_message_length=int(values.get("MAX_MESSAGE_LENGTH", "2000")),
        )

    @property
    def has_qq_credentials(self) -> bool:
        return bool(self.qq_app_id.strip() and self.qq_app_secret.strip())
