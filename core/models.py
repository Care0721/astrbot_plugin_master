"""数据模型。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TicketStatus(str, Enum):
    """工单状态。"""

    OPEN = "open"
    CLOSED = "closed"


class Direction(str, Enum):
    """消息方向。"""

    INBOUND = "in"
    """用户 -> 主人"""
    OUTBOUND = "out"
    """主人 -> 用户"""


@dataclass(slots=True)
class Ticket:
    """一条留言工单。"""

    id: int
    public_id: str
    """对外展示的短工单号，例如 ``A1B2C3``。"""
    user_id: str
    user_name: str
    umo: str
    """用户会话的 unified_msg_origin，用于主动回复。"""
    platform: str
    group_id: str
    status: TicketStatus
    created_at: float
    updated_at: float
    message_count: int = 0

    @property
    def is_open(self) -> bool:
        return self.status is TicketStatus.OPEN

    @property
    def display_user(self) -> str:
        """用于文案展示的用户标识，优先昵称。"""
        name = (self.user_name or "").strip()
        return f"{name}({self.user_id})" if name else self.user_id


@dataclass(slots=True)
class TicketMessage:
    """工单中的一条消息。"""

    ticket_id: int
    direction: Direction
    content: str
    created_at: float
