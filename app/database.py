from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from typing import Optional


@dataclass(frozen=True)
class RegistrationResult:
    status: str
    qq_number: str
    user_openid: str


class Database:
    """使用 SQLite 保存 QQ 号、OpenID 和事件去重记录。"""

    def __init__(self, path: str):
        self.path = path
        self._connection: Optional[sqlite3.Connection] = None
        self._lock = RLock()

    @property
    def is_ready(self) -> bool:
        return self._connection is not None

    def connect(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            if self.path != ":memory:":
                parent = os.path.dirname(os.path.abspath(self.path))
                os.makedirs(parent, exist_ok=True)
            self._connection = sqlite3.connect(
                self.path,
                check_same_thread=False,
            )
            self._connection.row_factory = sqlite3.Row

    def initialize(self) -> None:
        connection = self._require_connection()
        with self._lock:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS qq_bindings (
                    bot_app_id TEXT NOT NULL,
                    qq_number TEXT NOT NULL,
                    user_openid TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (bot_app_id, qq_number),
                    UNIQUE (bot_app_id, user_openid)
                );

                CREATE TABLE IF NOT EXISTS processed_events (
                    bot_app_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    processed_at TEXT NOT NULL,
                    PRIMARY KEY (bot_app_id, message_id)
                );
                """
            )
            connection.commit()

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def get_user_openid(self, bot_app_id: str, qq_number: str) -> Optional[str]:
        connection = self._require_connection()
        with self._lock:
            row = connection.execute(
                """
                SELECT user_openid
                FROM qq_bindings
                WHERE bot_app_id = ? AND qq_number = ?
                """,
                (bot_app_id, qq_number),
            ).fetchone()
            return str(row["user_openid"]) if row else None

    def mark_event_processed(self, bot_app_id: str, message_id: str) -> bool:
        connection = self._require_connection()
        with self._lock:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO processed_events
                    (bot_app_id, message_id, processed_at)
                VALUES (?, ?, ?)
                """,
                (bot_app_id, message_id, _now()),
            )
            connection.commit()
            return cursor.rowcount == 1

    def register_binding(
        self,
        bot_app_id: str,
        qq_number: str,
        user_openid: str,
    ) -> RegistrationResult:
        connection = self._require_connection()
        with self._lock:
            qq_row = connection.execute(
                """
                SELECT user_openid
                FROM qq_bindings
                WHERE bot_app_id = ? AND qq_number = ?
                """,
                (bot_app_id, qq_number),
            ).fetchone()
            openid_row = connection.execute(
                """
                SELECT qq_number
                FROM qq_bindings
                WHERE bot_app_id = ? AND user_openid = ?
                """,
                (bot_app_id, user_openid),
            ).fetchone()

            if qq_row and str(qq_row["user_openid"]) != user_openid:
                return RegistrationResult("qq_conflict", qq_number, user_openid)
            if openid_row and str(openid_row["qq_number"]) != qq_number:
                return RegistrationResult("openid_conflict", qq_number, user_openid)
            if qq_row and openid_row:
                return RegistrationResult("unchanged", qq_number, user_openid)

            now = _now()
            connection.execute(
                """
                INSERT INTO qq_bindings
                    (bot_app_id, qq_number, user_openid, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (bot_app_id, qq_number, user_openid, now, now),
            )
            connection.commit()
            return RegistrationResult("created", qq_number, user_openid)

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("数据库尚未连接")
        return self._connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
