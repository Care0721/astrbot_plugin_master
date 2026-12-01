"""基于 SQLite 的工单持久化。

选择 SQLite 而不是 JSON 的原因：

- 插件重载 / 机器人重启后留言不丢失；
- 支持按用户、状态、时间检索，工单列表不需要全量加载；
- 写入是事务性的，不会出现半个 JSON 文件导致数据全丢。

数据库文件位于 ``data/plugin_data/astrbot_plugin_master/tickets.db``，
遵循 AstrBot「持久化数据放 data 目录」的规范。
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .models import Direction, Ticket, TicketMessage, TicketStatus

# 去掉了容易混淆的 0/O/1/I/L，方便主人手输工单号。
_ID_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
_ID_LENGTH = 6

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    public_id   TEXT    NOT NULL UNIQUE,
    user_id     TEXT    NOT NULL,
    user_name   TEXT    NOT NULL DEFAULT '',
    umo         TEXT    NOT NULL,
    platform    TEXT    NOT NULL DEFAULT '',
    group_id    TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'open',
    created_at  REAL    NOT NULL,
    updated_at  REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tickets_user   ON tickets(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status, updated_at DESC);

CREATE TABLE IF NOT EXISTS ticket_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL,
    direction   TEXT    NOT NULL,
    content     TEXT    NOT NULL,
    created_at  REAL    NOT NULL,
    FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_ticket ON ticket_messages(ticket_id, id);

CREATE TABLE IF NOT EXISTS owner_sessions (
    umo         TEXT PRIMARY KEY,
    platform    TEXT NOT NULL DEFAULT '',
    updated_at  REAL NOT NULL
);
"""

_SELECT_TICKET = """
SELECT t.*,
       (SELECT COUNT(*) FROM ticket_messages m WHERE m.ticket_id = t.id) AS message_count
FROM tickets t
"""


class TicketStore:
    """线程安全的工单存储。

    插件的读写都在事件循环线程中发生，但主动发送、清理任务可能落在其他
    线程，因此统一用一把可重入锁保护连接。
    """

    def __init__(self, db_path: str | Path, *, ttl_days: int = 30) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            # 并发写入时等待而不是直接抛 database is locked
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._migrate_open_ticket_index()
            self._conn.commit()

        self.ttl_seconds = max(1, int(ttl_days)) * 86400

    # ------------------------------------------------------------------ 写入

    def get_or_create_ticket(
        self,
        *,
        user_id: str,
        user_name: str,
        umo: str,
        platform: str,
        group_id: str = "",
    ) -> Ticket:
        """获取用户当前打开的工单，没有则新建。

        同一用户在同一个会话（私聊或某个群）中，``ticket_ttl_days`` 天内复用
        同一张工单；超过保留期则关闭旧工单并新建。
        """
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                _SELECT_TICKET
                + """
                WHERE t.user_id = ? AND t.umo = ? AND t.status = ?
                ORDER BY t.updated_at DESC
                LIMIT 1
                """,
                (user_id, umo, TicketStatus.OPEN.value),
            ).fetchone()

            if row is not None:
                if now - float(row["updated_at"]) <= self.ttl_seconds:
                    # 昵称可能变化，顺手更新
                    if user_name and user_name != row["user_name"]:
                        self._conn.execute(
                            "UPDATE tickets SET user_name = ? WHERE id = ?",
                            (user_name, row["id"]),
                        )
                        self._conn.commit()
                        row = self._conn.execute(
                            _SELECT_TICKET + " WHERE t.id = ?", (row["id"],)
                        ).fetchone()
                    return self._row_to_ticket(row)

                self._conn.execute(
                    "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
                    (TicketStatus.CLOSED.value, now, row["id"]),
                )

            public_id = self._new_public_id_locked()
            try:
                cursor = self._conn.execute(
                    """
                    INSERT INTO tickets
                        (public_id, user_id, user_name, umo, platform, group_id,
                         status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        public_id,
                        user_id,
                        user_name,
                        umo,
                        platform,
                        group_id,
                        TicketStatus.OPEN.value,
                        now,
                        now,
                    ),
                )
                self._conn.commit()
                ticket_id = int(cursor.lastrowid or 0)
            except sqlite3.IntegrityError:
                # 并发插入触发唯一索引：回滚后复用已存在的那张工单
                self._conn.rollback()
                row = self._conn.execute(
                    _SELECT_TICKET
                    + """
                    WHERE t.user_id = ? AND t.umo = ? AND t.status = ?
                    ORDER BY t.updated_at DESC
                    LIMIT 1
                    """,
                    (user_id, umo, TicketStatus.OPEN.value),
                ).fetchone()
                if row is None:
                    raise
                return self._row_to_ticket(row)

            row = self._conn.execute(_SELECT_TICKET + " WHERE t.id = ?", (ticket_id,)).fetchone()
            return self._row_to_ticket(row)

    def add_message(
        self,
        ticket_id: int,
        direction: Direction,
        content: str,
        *,
        reopen: bool = True,
    ) -> None:
        """追加一条工单消息，并刷新工单活跃时间。

        Args:
            ticket_id: 工单内部 ID。
            direction: 消息方向。
            content: 消息内容。
            reopen: 是否把已关闭工单重新置为处理中；主人回复时传 ``False``，
                避免「关闭后又回复」把工单重新拉回待处理列表。
        """
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ticket_messages (ticket_id, direction, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (ticket_id, direction.value, content, now),
            )
            if reopen:
                self._conn.execute(
                    "UPDATE tickets SET updated_at = ?, status = ? WHERE id = ?",
                    (now, TicketStatus.OPEN.value, ticket_id),
                )
            else:
                self._conn.execute(
                    "UPDATE tickets SET updated_at = ? WHERE id = ?", (now, ticket_id)
                )
            self._conn.commit()

    def close_ticket(self, public_id: str) -> Ticket | None:
        """关闭指定工单，返回关闭后的工单对象。"""
        now = time.time()
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE public_id = ? AND status = ?",
                (TicketStatus.CLOSED.value, now, public_id.upper(), TicketStatus.OPEN.value),
            )
            self._conn.commit()
            return self.get_by_public_id(public_id)

    # ------------------------------------------------------------------ 查询

    def get_by_public_id(self, public_id: str) -> Ticket | None:
        """按工单号查询。"""
        key = (public_id or "").strip().upper()
        if not key:
            return None
        with self._lock:
            row = self._conn.execute(_SELECT_TICKET + " WHERE t.public_id = ?", (key,)).fetchone()
        return self._row_to_ticket(row) if row else None

    def latest_ticket_for_user(self, user_id: str) -> Ticket | None:
        """按用户 ID 查询最近一张打开的工单，供 ``/回复 用户ID 内容`` 使用。"""
        with self._lock:
            row = self._conn.execute(
                _SELECT_TICKET
                + """
                WHERE t.user_id = ? AND t.status = ?
                ORDER BY t.updated_at DESC
                LIMIT 1
                """,
                (user_id, TicketStatus.OPEN.value),
            ).fetchone()
        return self._row_to_ticket(row) if row else None

    def list_open(self, limit: int = 10) -> list[Ticket]:
        """按活跃时间倒序列出待处理工单。"""
        with self._lock:
            rows = self._conn.execute(
                _SELECT_TICKET
                + """
                WHERE t.status = ?
                ORDER BY t.updated_at DESC
                LIMIT ?
                """,
                (TicketStatus.OPEN.value, max(1, int(limit))),
            ).fetchall()
        return [self._row_to_ticket(row) for row in rows]

    def list_for_user(self, user_id: str, limit: int = 5) -> list[Ticket]:
        """列出某个用户最近的工单（含已关闭）。"""
        with self._lock:
            rows = self._conn.execute(
                _SELECT_TICKET
                + """
                WHERE t.user_id = ?
                ORDER BY t.updated_at DESC
                LIMIT ?
                """,
                (user_id, max(1, int(limit))),
            ).fetchall()
        return [self._row_to_ticket(row) for row in rows]

    def recent_messages(self, ticket_id: int, limit: int = 10) -> list[TicketMessage]:
        """按时间正序返回工单最近 ``limit`` 条消息。"""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ticket_id, direction, content, created_at
                FROM ticket_messages
                WHERE ticket_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (ticket_id, max(1, int(limit))),
            ).fetchall()
        messages = [
            TicketMessage(
                ticket_id=int(row["ticket_id"]),
                direction=Direction(row["direction"]),
                content=str(row["content"]),
                created_at=float(row["created_at"]),
            )
            for row in rows
        ]
        messages.reverse()
        return messages

    def count_open(self) -> int:
        """统计待处理工单数量。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM tickets WHERE status = ?",
                (TicketStatus.OPEN.value,),
            ).fetchone()
        return int(row["c"]) if row else 0

    # ------------------------------------------------------------- 主人会话

    def remember_owner_session(self, umo: str, platform: str = "") -> None:
        """记住主人的会话，解决跨平台 / 自定义适配器无法硬编码 UMO 的问题。"""
        if not umo:
            return
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO owner_sessions (umo, platform, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(umo) DO UPDATE SET
                    platform = excluded.platform,
                    updated_at = excluded.updated_at
                """,
                (umo, platform, time.time()),
            )
            self._conn.commit()

    def list_owner_sessions(self, limit: int = 5, *, max_age_days: int = 30) -> list[str]:
        """返回最近活跃的主人会话列表。

        Args:
            limit: 最多返回条数。
            max_age_days: 超过该天数未活跃的会话会被忽略，避免换号后仍推到旧会话。
        """
        cutoff = time.time() - max(1, int(max_age_days)) * 86400
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT umo FROM owner_sessions
                WHERE updated_at >= ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (cutoff, max(1, int(limit))),
            ).fetchall()
        return [str(row["umo"]) for row in rows]

    # --------------------------------------------------------------- 维护

    def purge_expired(self, ttl_days: int | None = None) -> int:
        """清理过期数据，返回删除的工单数量。

        超过保留期仍处于处理中的工单会先被关闭（避免僵尸工单长期占用列表），
        随后统一删除超过保留期的已关闭工单。
        """
        days = self.ttl_seconds // 86400 if ttl_days is None else max(1, int(ttl_days))
        cutoff = time.time() - days * 86400
        with self._lock:
            self._conn.execute(
                """
                UPDATE tickets SET status = ?
                WHERE status = ? AND updated_at < ?
                """,
                (TicketStatus.CLOSED.value, TicketStatus.OPEN.value, cutoff),
            )
            cursor = self._conn.execute(
                "DELETE FROM tickets WHERE status = ? AND updated_at < ?",
                (TicketStatus.CLOSED.value, cutoff),
            )
            self._conn.commit()
            return int(cursor.rowcount or 0)

    def close(self) -> None:
        """关闭数据库连接。"""
        with self._lock:
            try:
                self._conn.close()
            except Exception:  # pragma: no cover - 连接可能已关闭
                pass

    # --------------------------------------------------------------- 内部

    def _migrate_open_ticket_index(self) -> None:
        """保证同一 (用户, 会话) 只有一张处理中的工单。

        旧版本可能因并发写入产生重复工单，这里先关闭较旧的重复项，
        再建立部分唯一索引，从数据库层杜绝重复建单。
        """
        try:
            self._conn.execute(
                """
                UPDATE tickets SET status = ?
                WHERE status = ?
                  AND id NOT IN (
                      SELECT MAX(id) FROM tickets WHERE status = ? GROUP BY user_id, umo
                  )
                """,
                (TicketStatus.CLOSED.value, TicketStatus.OPEN.value, TicketStatus.OPEN.value),
            )
            self._conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_open_unique
                ON tickets(user_id, umo) WHERE status = 'open'
                """
            )
        except sqlite3.Error:
            # 旧库存在异常数据时不阻塞插件加载，退化为应用层去重
            pass

    def _new_public_id_locked(self) -> str:
        """生成不重复的短工单号（调用方需持有锁）。"""
        for _ in range(16):
            candidate = "".join(secrets.choice(_ID_ALPHABET) for _ in range(_ID_LENGTH))
            row = self._conn.execute(
                "SELECT 1 FROM tickets WHERE public_id = ? LIMIT 1", (candidate,)
            ).fetchone()
            if row is None:
                return candidate
        # 理论上不会走到这里；兜底用时间戳避免死循环
        return f"T{int(time.time()) % 1000000:06d}"

    @staticmethod
    def _row_to_ticket(row: sqlite3.Row) -> Ticket:
        return Ticket(
            id=int(row["id"]),
            public_id=str(row["public_id"]),
            user_id=str(row["user_id"]),
            user_name=str(row["user_name"] or ""),
            umo=str(row["umo"]),
            platform=str(row["platform"] or ""),
            group_id=str(row["group_id"] or ""),
            status=TicketStatus(str(row["status"])),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            message_count=int(row["message_count"] or 0),
        )
