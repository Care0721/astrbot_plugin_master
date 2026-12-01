"""对外文案模板（按平台格式自适应）。

不同平台对排版的支持差异很大：

- **OneBot / Telegram**：纯文本，Markdown 会被原样显示，只能用分隔线和缩进；
- **QQ 官方机器人**：走 Markdown 渲染，支持加粗与引用，但单条消息长度更紧。

因此这里用 :class:`FormatProfile` 描述「排版能力」，模板函数按 profile 生成文案，
主流程只需传 ``profile_for(platform)``，不再关心平台细节。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .models import Direction, Ticket, TicketMessage
from .parsing import format_timestamp, truncate
from .platforms import is_limited_group, is_qq_official

_SEPARATOR = "────────────"
_MAX_LINE = 200


@dataclass(frozen=True, slots=True)
class FormatProfile:
    """平台排版能力描述。"""

    name: str
    """profile 名称，仅用于调试。"""
    separator: str
    """分区分隔线。"""
    bold_mark: str
    """加粗标记，空字符串表示不支持加粗。"""
    quote_mark: str
    """引用前缀，空字符串表示不支持引用。"""
    max_length: int
    """该平台单条消息建议的最大字符数。"""

    @property
    def supports_markdown(self) -> bool:
        return bool(self.bold_mark or self.quote_mark)

    def bold(self, text: str) -> str:
        """按平台能力加粗文本。"""
        if not self.bold_mark:
            return text
        return f"{self.bold_mark}{text}{self.bold_mark}"

    def quote(self, text: str) -> str:
        """按平台能力引用文本（多行逐行加前缀）。"""
        if not self.quote_mark or not text:
            return text
        prefix = self.quote_mark
        return "\n".join(
            f"{prefix}{line}" if line else prefix.rstrip() for line in text.split("\n")
        )


PLAIN_PROFILE = FormatProfile(
    name="plain",
    separator=_SEPARATOR,
    bold_mark="",
    quote_mark="",
    max_length=1500,
)

MARKDOWN_PROFILE = FormatProfile(
    name="markdown",
    separator=_SEPARATOR,
    bold_mark="**",
    quote_mark="> ",
    max_length=900,
)


def profile_for(platform: str | None) -> FormatProfile:
    """根据平台选择排版 profile。"""
    return MARKDOWN_PROFILE if is_qq_official(platform) else PLAIN_PROFILE


def content_limit(profile: FormatProfile, configured: int) -> int:
    """取「用户配置上限」与「平台建议上限」的较小值。"""
    if configured <= 0:
        return profile.max_length
    return min(configured, profile.max_length)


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


def new_ticket_text(
    ticket: Ticket,
    content: str,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """推送给主人的新留言文案。"""
    footer = f"回复：/回复 {ticket.public_id} 内容"
    if is_limited_group(ticket.platform, ticket.group_id):
        footer += "\n⚠️ QQ 官方群聊只有 5 分钟被动窗口，请尽快回复。"

    return "\n".join(
        [
            profile.bold(f"📩 新留言 #{ticket.public_id}"),
            f"来自：{ticket.display_user}",
            f"场景：{scene_label(ticket)} · {ticket.platform or '未知平台'}",
            profile.separator,
            profile.quote(content),
            profile.separator,
            footer,
        ]
    )


def owner_reply_text(
    ticket: Ticket,
    content: str,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """发送给用户的回复文案。"""
    head = profile.bold(f"💬 主人回复（工单 #{ticket.public_id}）")
    return f"{head}\n{content}"


def ticket_list_text(
    tickets: Sequence[Ticket],
    total: int,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """待处理工单列表。"""
    if not tickets:
        return "📭 当前没有待处理工单。"

    lines = [profile.bold(f"📋 待处理工单（共 {total} 条，显示最近 {len(tickets)} 条）")]
    for ticket in tickets:
        lines.append(
            f"#{ticket.public_id} {ticket.display_user} · "
            f"{ticket.message_count} 条 · {format_timestamp(ticket.updated_at)}"
        )
    lines.append(profile.separator)
    lines.append("查看详情：/工单详情 <工单号>")
    lines.append("回复用户：/回复 <工单号> <内容>")
    return "\n".join(lines)


def ticket_detail_text(
    ticket: Ticket,
    messages: Sequence[TicketMessage],
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """工单详情，按时间正序展示最近若干条消息。"""
    status = "处理中" if ticket.is_open else "已关闭"
    lines = [
        profile.bold(f"🧾 工单 #{ticket.public_id}"),
        f"用户：{ticket.display_user} · {scene_label(ticket)}",
        f"状态：{status} · 共 {ticket.message_count} 条",
        f"创建：{format_timestamp(ticket.created_at, with_year=True)}",
        profile.separator,
    ]

    if not messages:
        lines.append("（暂无消息记录）")
    else:
        for message in messages:
            who = "用户" if message.direction is Direction.INBOUND else "主人"
            text = truncate(message.content.replace("\n", " "), _MAX_LINE)
            lines.append(f"{format_timestamp(message.created_at)} {who}：{text}")

    lines.append(profile.separator)
    if ticket.is_open:
        lines.append(f"回复：/回复 {ticket.public_id} 内容")
        if is_limited_group(ticket.platform, ticket.group_id):
            lines.append("⚠️ QQ 官方群聊仅 5 分钟被动窗口，超时后用户可能收不到。")
    else:
        lines.append("该工单已关闭，用户再次留言会创建新工单。")
    return "\n".join(lines)


def my_tickets_text(
    tickets: Sequence[Ticket],
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """用户查看自己的工单列表。"""
    if not tickets:
        return "📭 你还没有留言记录，发送 /联系主人 <内容> 即可联系主人。"

    lines = [profile.bold("🗂 我的工单")]
    for ticket in tickets:
        status = "处理中" if ticket.is_open else "已关闭"
        lines.append(
            f"#{ticket.public_id} · {status} · "
            f"{format_timestamp(ticket.updated_at)} · {ticket.message_count} 条"
        )
    return "\n".join(lines)


def ticket_closed_text(
    ticket: Ticket,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """工单关闭提示。"""
    return profile.bold(f"✅ 工单 #{ticket.public_id} 已关闭。")


def ticket_not_found_text(
    target: str,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """找不到工单时的提示。"""
    return f"❌ 找不到工单或用户：{target}\n发送 /工单 查看待处理工单号，或使用用户 ID。"


def help_text(
    *,
    is_owner: bool,
    platform_name: str,
    sender_id: str,
    umo: str,
    identity_source: str,
    profile: FormatProfile = PLAIN_PROFILE,
) -> str:
    """帮助信息，按身份展示不同指令。"""
    lines = [
        profile.bold("📖 联系管理员（工单）"),
        "用户：/联系主人 <内容> 发起留言",
        "用户：/我的工单 查看自己的工单",
        "用户：/关闭工单 <工单号> 结束自己的工单",
        profile.separator,
        profile.bold("— 你的身份信息 —"),
        f"平台：{platform_name or '未知'}",
        f"你的 ID：{sender_id}",
        f"当前会话：{umo}",
    ]
    if is_owner:
        lines.extend(
            [
                profile.separator,
                profile.bold("— 管理员指令 —"),
                "主人：/工单 查看待处理列表",
                "主人：/工单详情 <工单号> 查看对话",
                "主人：/回复 <工单号|用户ID> <内容> 回复用户",
                "主人：/关闭工单 <工单号> 关闭工单",
                f"身份来源：{identity_source}",
            ]
        )
    return "\n".join(lines)
