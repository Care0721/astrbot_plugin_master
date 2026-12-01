"""模板与平台排版测试。"""

from __future__ import annotations

import time

from astrbot_plugin_master.core.messages import (
    MARKDOWN_PROFILE,
    PLAIN_PROFILE,
    content_limit,
    help_text,
    new_ticket_text,
    owner_reply_text,
    profile_for,
    ticket_detail_text,
    ticket_list_text,
)
from astrbot_plugin_master.core.models import Direction, Ticket, TicketMessage, TicketStatus


def _ticket(platform: str = "aiocqhttp", group_id: str = "") -> Ticket:
    now = time.time()
    return Ticket(
        id=1,
        public_id="A1B2C3",
        user_id="10086",
        user_name="小明",
        umo=f"{platform}:FriendMessage:10086",
        platform=platform,
        group_id=group_id,
        status=TicketStatus.OPEN,
        created_at=now,
        updated_at=now,
        message_count=2,
    )


def test_profile_selection():
    assert profile_for("qq_official") is MARKDOWN_PROFILE
    assert profile_for("qq_official_webhook") is MARKDOWN_PROFILE
    assert profile_for("aiocqhttp") is PLAIN_PROFILE
    assert profile_for("telegram") is PLAIN_PROFILE
    assert profile_for(None) is PLAIN_PROFILE


def test_plain_profile_has_no_markdown():
    text = new_ticket_text(_ticket(), "内容", PLAIN_PROFILE)
    assert "**" not in text
    assert not text.startswith("> ")


def test_markdown_profile_uses_bold_and_quote():
    text = new_ticket_text(_ticket("qq_official"), "第一行\n第二行", MARKDOWN_PROFILE)
    assert "**📩 新留言 #A1B2C3**" in text
    assert "> 第一行" in text
    assert "> 第二行" in text


def test_owner_reply_profile():
    plain = owner_reply_text(_ticket(), "收到", PLAIN_PROFILE)
    markdown = owner_reply_text(_ticket("qq_official"), "收到", MARKDOWN_PROFILE)
    assert plain.startswith("💬 主人回复")
    assert markdown.startswith("**💬 主人回复")


def test_content_limit_takes_minimum():
    assert content_limit(PLAIN_PROFILE, 1000) == 1000
    assert content_limit(MARKDOWN_PROFILE, 2000) == MARKDOWN_PROFILE.max_length
    assert content_limit(PLAIN_PROFILE, 0) == PLAIN_PROFILE.max_length


def test_ticket_list_and_detail_markdown():
    ticket = _ticket("qq_official")
    messages = [
        TicketMessage(
            ticket_id=1, direction=Direction.INBOUND, content="你好", created_at=time.time()
        ),
    ]
    listing = ticket_list_text([ticket], 1, MARKDOWN_PROFILE)
    detail = ticket_detail_text(ticket, messages, MARKDOWN_PROFILE)
    assert listing.startswith("**📋 待处理工单")
    assert "**🧾 工单 #A1B2C3**" in detail
    assert "你好" in detail


def test_help_text_owner_and_member():
    owner_text = help_text(
        is_owner=True,
        platform_name="aiocqhttp",
        sender_id="1",
        umo="aiocqhttp:FriendMessage:1",
        identity_source="插件 owner_ids",
        profile=PLAIN_PROFILE,
    )
    member_text = help_text(
        is_owner=False,
        platform_name="aiocqhttp",
        sender_id="2",
        umo="aiocqhttp:FriendMessage:2",
        identity_source="插件 owner_ids",
        profile=PLAIN_PROFILE,
    )
    assert "管理员指令" in owner_text
    assert "身份来源：插件 owner_ids" in owner_text
    assert "管理员指令" not in member_text
    assert "你的 ID：2" in member_text
