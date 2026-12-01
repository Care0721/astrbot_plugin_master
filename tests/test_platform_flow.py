"""平台兼容性流程测试：OneBot 与 QQ 官方机器人。"""

from __future__ import annotations

import asyncio
import time

from conftest import FakeEvent, collect

OWNER_ID = "3524815759"


def _run(handler, event):
    return asyncio.run(collect(handler, event))


def test_onebot_custom_platform_id(plugin):
    """OneBot 平台实例自定义 ID 时，主人会话应使用实例 ID 而不是适配器名。"""
    event = FakeEvent(
        "/联系主人 自定义实例 ID",
        platform="aiocqhttp",
        umo="my_bot:FriendMessage:10086",
    )
    _run(plugin.cmd_contact_owner, event)
    umo, _chain = plugin.context.sent[-1]
    assert umo == f"my_bot:FriendMessage:{OWNER_ID}"


def test_qq_official_contact(plugin):
    """QQ 官方：openid 不是数字，也能正常建单与推送。"""
    event = FakeEvent(
        "/联系主人 官方机器人也能收到吗",
        sender_id="OPENID_ABC123",
        platform="qq_official",
        umo="qq_bot_official:FriendMessage:OPENID_ABC123",
    )
    out = _run(plugin.cmd_contact_owner, event)
    assert "已送达" in out[0][1]

    umo, _chain = plugin.context.sent[-1]
    assert umo == f"qq_bot_official:FriendMessage:{OWNER_ID}"

    ticket = plugin.store.list_open()[0]
    assert ticket.platform == "qq_official"


def test_qq_official_reply_without_at(plugin):
    """QQ 官方不支持 At 组件，回复必须降级为纯文本。"""
    user = FakeEvent(
        "/联系主人 官方机器人回复测试",
        sender_id="OPENID_ABC123",
        platform="qq_official",
        umo="qq_bot_official:FriendMessage:OPENID_ABC123",
    )
    _run(plugin.cmd_contact_owner, user)
    ticket = plugin.store.list_open()[0]

    out = _run(
        plugin.cmd_reply,
        FakeEvent(f"/回复 {ticket.public_id} 收到", sender_id=OWNER_ID, platform="qq_official"),
    )
    assert "已回复" in out[0][1]

    umo, chain = plugin.context.sent[-1]
    assert umo == "qq_bot_official:FriendMessage:OPENID_ABC123"
    assert all(item[0] != "at" for item in chain.chain)


def test_qq_official_group_window_warning(plugin):
    """QQ 官方群聊超出 5 分钟被动窗口时应提示管理员。"""
    group_event = FakeEvent(
        "/联系主人 群里的留言",
        sender_id="OPENID_GROUP_USER",
        platform="qq_official",
        umo="qq_bot_official:GroupMessage:GROUP_OPENID",
        group_id="GROUP_OPENID",
    )
    _run(plugin.cmd_contact_owner, group_event)
    ticket = plugin.store.list_open()[0]

    pushed_text = plugin.context.sent[-1][1].get_plain_text()
    assert "5 分钟被动窗口" in pushed_text

    # 把工单活跃时间改到 10 分钟前，模拟窗口过期
    with plugin.store._lock:
        plugin.store._conn.execute(
            "UPDATE tickets SET updated_at = ? WHERE id = ?",
            (time.time() - 600, ticket.id),
        )
        plugin.store._conn.commit()

    out = _run(
        plugin.cmd_reply,
        FakeEvent(f"/回复 {ticket.public_id} 迟到的回复", sender_id=OWNER_ID),
    )
    assert "被动消息窗口可能已关闭" in out[0][1]


def test_onebot_reply_uses_at(plugin):
    """OneBot 私聊回复应带 At 组件。"""
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 OneBot 回复测试"))
    ticket = plugin.store.list_open()[0]

    _run(plugin.cmd_reply, FakeEvent(f"/回复 {ticket.public_id} 收到", sender_id=OWNER_ID))
    _umo, chain = plugin.context.sent[-1]
    assert chain.chain[0][0] == "at"


def test_help_shows_identity_for_owner(plugin):
    out = _run(plugin.cmd_help, FakeEvent("/留言帮助", sender_id=OWNER_ID))
    text = out[0][1]
    assert f"你的 ID：{OWNER_ID}" in text
    assert "当前会话：" in text
    assert "管理员指令" in text


def test_help_shows_identity_but_hides_admin_commands(plugin):
    """普通用户也能看到自己的 ID（QQ 官方 openid 只能这样获取），但看不到管理指令。"""
    out = _run(plugin.cmd_help, FakeEvent("/留言帮助", sender_id="OPENID_X"))
    text = out[0][1]
    assert "你的 ID：OPENID_X" in text
    assert "管理员指令" not in text
    assert "/回复" not in text


def test_qq_official_push_uses_markdown(plugin):
    """QQ 官方走 Markdown 排版，留言卡片应带加粗与引用。"""
    event = FakeEvent(
        "/联系主人 格式测试",
        sender_id="OPENID_FMT",
        platform="qq_official",
        umo="qq_bot:FriendMessage:OPENID_FMT",
    )
    _run(plugin.cmd_contact_owner, event)
    text = plugin.context.sent[-1][1].get_plain_text()
    assert "**📩 新留言" in text
    assert "> 格式测试" in text


def test_onebot_push_stays_plain(plugin):
    """OneBot 是纯文本平台，不能出现 Markdown 标记。"""
    _run(plugin.cmd_contact_owner, FakeEvent("/联系主人 纯文本测试"))
    text = plugin.context.sent[-1][1].get_plain_text()
    assert "**" not in text
    assert "> " not in text


def test_rate_limit_is_per_session(plugin):
    """同一用户在私聊与群聊各自独立限流。"""
    for index in range(5):
        out = _run(plugin.cmd_contact_owner, FakeEvent(f"/联系主人 私聊 {index}"))
        assert "已送达" in out[0][1]

    group_event = FakeEvent(
        "/联系主人 群里的第一条",
        umo="aiocqhttp:GroupMessage:555",
        group_id="555",
    )
    out = _run(plugin.cmd_contact_owner, group_event)
    assert "已送达" in out[0][1]
