"""端到端流程测试：留言 -> 推送 -> 回复 -> 关闭。"""

from __future__ import annotations

import asyncio

from conftest import FakeEvent, collect

OWNER_ID = "3524815759"
USER_ID = "10086"


def _run(handler, event):
    return asyncio.run(collect(handler, event))


def test_contact_forwards_to_owner(plugin):
    event = FakeEvent("/联系主人 机器人刚才回复出错了")
    out = _run(plugin.cmd_contact_owner, event)

    assert out and "已送达" in out[0][1]
    ticket = plugin.store.list_open()[0]
    assert ticket.public_id in out[0][1]

    umo, chain = plugin.context.sent[-1]
    assert umo == f"aiocqhttp:FriendMessage:{OWNER_ID}"
    text = chain.get_plain_text()
    assert "机器人刚才回复出错了" in text
    assert "联系主人" not in text
    assert ticket.public_id in text


def test_contact_requires_content(plugin):
    out = _run(plugin.cmd_contact_owner, FakeEvent("/联系主人"))
    assert "用法" in out[0][1]
    assert plugin.context.sent == []


def test_owner_reply_reaches_user_with_at(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 在吗"))
    ticket = plugin.store.list_open()[0]

    out = _run(plugin.cmd_reply, FakeEvent(f"/回复 {ticket.public_id} 我在", sender_id=OWNER_ID))
    assert "已回复" in out[0][1]

    umo, chain = plugin.context.sent[-1]
    assert umo == f"aiocqhttp:FriendMessage:{USER_ID}"
    assert chain.chain[0][0] == "at"
    assert "我在" in chain.get_plain_text()

    refreshed = plugin.store.get_by_public_id(ticket.public_id)
    assert refreshed is not None and refreshed.message_count == 2


def test_owner_reply_by_user_id(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 支持按用户ID回复吗"))
    out = _run(plugin.cmd_reply, FakeEvent(f"/回复 {USER_ID} 可以的", sender_id=OWNER_ID))
    assert "已回复" in out[0][1]


def test_non_owner_cannot_reply(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 测试"))
    ticket = plugin.store.list_open()[0]
    out = _run(plugin.cmd_reply, FakeEvent(f"/回复 {ticket.public_id} 伪造回复", sender_id="999"))
    assert out == []


def test_global_admin_allowed(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 管理员回复测试"))
    ticket = plugin.store.list_open()[0]
    admin_event = FakeEvent(f"/回复 {ticket.public_id} 管理员来了", sender_id="777", admin=True)
    out = _run(plugin.cmd_reply, admin_event)
    assert "已回复" in out[0][1]


def test_rate_limit(plugin):
    for index in range(5):
        out = _run(plugin.cmd_contact_owner, FakeEvent(f"/联系主人 第 {index} 条"))
        assert "已送达" in out[0][1]

    blocked = _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 第六条"))
    assert "太频繁" in blocked[0][1]


def test_delivery_failure_message(plugin):
    plugin.context.fail_umos.add(f"aiocqhttp:FriendMessage:{OWNER_ID}")
    out = _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 送达失败测试"))
    assert "暂未送达" in out[0][1]


def test_group_session_reply_goes_to_group(plugin):
    group_event = FakeEvent(
        "/联系主人 群里也能留言吗",
        umo="aiocqhttp:GroupMessage:555",
        group_id="555",
    )
    _run(plugin.cmd_contact_owner, group_event)
    ticket = plugin.store.list_open()[0]
    assert ticket.group_id == "555"

    _run(plugin.cmd_reply, FakeEvent(f"/回复 {ticket.public_id} 可以", sender_id=OWNER_ID))
    umo, _chain = plugin.context.sent[-1]
    assert umo == "aiocqhttp:GroupMessage:555"


def test_ticket_list_and_detail(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 第一条"))
    ticket = plugin.store.list_open()[0]

    listing = _run(plugin.cmd_tickets, FakeEvent("/工单", sender_id=OWNER_ID))
    assert ticket.public_id in listing[0][1]

    detail = _run(
        plugin.cmd_ticket_detail,
        FakeEvent(f"/工单详情 {ticket.public_id}", sender_id=OWNER_ID),
    )
    assert "第一条" in detail[0][1]


def test_user_can_close_own_ticket(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 我要关闭它"))
    ticket = plugin.store.list_open()[0]

    out = _run(plugin.cmd_close_ticket, FakeEvent(f"/关闭工单 {ticket.public_id}"))
    assert "已关闭" in out[0][1]
    assert plugin.store.list_open() == []


def test_user_cannot_close_others_ticket(plugin):
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 别人的工单"))
    ticket = plugin.store.list_open()[0]

    out = _run(
        plugin.cmd_close_ticket,
        FakeEvent(f"/关闭工单 {ticket.public_id}", sender_id="999"),
    )
    assert out == []
    assert len(plugin.store.list_open()) == 1


def test_owner_session_is_remembered(plugin):
    _run(plugin.cmd_tickets, FakeEvent("/工单", sender_id=OWNER_ID))
    sessions = plugin.store.list_owner_sessions()
    assert f"aiocqhttp:FriendMessage:{OWNER_ID}" in sessions


def test_owner_contact_gets_hint(plugin):
    out = _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 自己给自己", sender_id=OWNER_ID))
    assert "无需给自己留言" in out[0][1]
