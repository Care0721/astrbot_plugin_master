"""对外文案模板。

集中管理所有用户可见文本，方便统一风格与后续做多语言。
"""

from __future__ import annotations

from collections.abc import Sequence

from .models import Direction, Ticket, TicketMessage
from .parsing import format_timestamp, truncate
from .platforms import is_limited_group

_SEPARATOR = "────────────"
_MAX_LINE = 200

USAGE_CONTACT = (
    "📮 用法：/联系主人 <内容>\n例如：/联系主人 机器人刚才回复出错了\n主人回复后会在这里通知你。"
)

USAGE_REPLY = (
    "📮 用法：/回复 <工单号或用户ID> <内容>\n"
    "例如：/回复 A1B2C3 收到，我看看\n"
    "不知道工单号？发送 /工单 查看待处理列表。"
)


def scene_label(ticket: Ticket) -> str:
    """描述留言来源场景。"""
    if ticket.group_id:
        return f"群聊 {ticket.group_id}"
    return "私聊"


def new_ticket_text(ticket: Ticket, content: str) -> str:
    """推送给主人的新留言文案。"""
    footer = f"回复：/回复 {ticket.public_id} 内容"
    if is_limited_group(ticket.platform, ticket.group_id):
        footer += "\n⚠️ QQ 官方群聊只有 5 分钟被动窗口，请尽快回复。"
    return (
        f"📩 新留言 #{ticket.public_id}\n"
        f"来自：{ticket.display_user}\n"
        f"场景：{scene_label(ticket)} · {ticket.platform or '未知平台'}\n"
        f"{_SEPARATOR}\n"
        f"{content}\n"
        f"{_SEPARATOR}\n"
        f"{footer}"
    )


def owner_reply_text(ticket: Ticket, content: str) -> str:
    """发送给用户的回复文案。"""
    return f"💬 主人回复（工单 #{ticket.public_id}）：\n{content}"


def ticket_list_text(tickets: Sequence[Ticket], total: int) -> str:
    """待处理工单列表。"""
    if not tickets:
        return "📭 当前没有待处理工单。"

    lines = [f"📋 待处理工单（共 {total} 条，显示最近 {len(tickets)} 条）"]
    for ticket in tickets:
        lines.append(
            f"#{ticket.public_id} {ticket.display_user} · "
            f"{ticket.message_count} 条 · {format_timestamp(ticket.updated_at)}"
        )
    lines.append("查看详情：/工单详情 <工单号>")
    lines.append("回复用户：/回复 <工单号> <内容>")
    return "\n".join(lines)


def ticket_detail_text(ticket: Ticket, messages: Sequence[TicketMessage]) -> str:
    """工单详情，按时间正序展示最近若干条消息。"""
    status = "处理中" if ticket.is_open else "已关闭"
    header = [
        f"🧾 工单 #{ticket.public_id}",
        f"用户：{ticket.display_user} · {scene_label(ticket)}",
        f"状态：{status} · 共 {ticket.message_count} 条",
        f"创建：{format_timestamp(ticket.created_at, with_year=True)}",
        _SEPARATOR,
    ]

    if not messages:
        header.append("（暂无消息记录）")
    else:
        for message in messages:
            who = "用户" if message.direction is Direction.INBOUND else "主人"
            text = truncate(message.content.replace("\n", " "), _MAX_LINE)
            header.append(f"{format_timestamp(message.created_at)} {who}：{text}")

    header.append(_SEPARATOR)
    if ticket.is_open:
        header.append(f"回复：/回复 {ticket.public_id} 内容")
        if is_limited_group(ticket.platform, ticket.group_id):
            header.append("⚠️ QQ 官方群聊仅 5 分钟被动窗口，超时后用户可能收不到。")
    else:
        header.append("该工单已关闭，用户再次留言会创建新工单。")
    return "\n".join(header)


def my_tickets_text(tickets: Sequence[Ticket]) -> str:
    """用户查看自己的工单列表。"""
    if not tickets:
        return "📭 你还没有留言记录，发送 /联系主人 <内容> 即可联系主人。"

    lines = ["🗂 我的工单"]
    for ticket in tickets:
        status = "处理中" if ticket.is_open else "已关闭"
        lines.append(
            f"#{ticket.public_id} · {status} · "
            f"{format_timestamp(ticket.updated_at)} · {ticket.message_count} 条"
        )
    return "\n".join(lines)


def ticket_closed_text(ticket: Ticket) -> str:
    """工单关闭提示。"""
    return f"✅ 工单 #{ticket.public_id} 已关闭。"


def ticket_not_found_text(target: str) -> str:
    """找不到工单时的提示。"""
    return f"❌ 找不到工单或用户：{target}\n发送 /工单 查看待处理工单号，或使用用户 ID。"
