"""主人身份回退测试：owner_ids 留空时使用 AstrBot 全局管理员。"""

from __future__ import annotations

import asyncio

import astrbot_plugin_master.main as plugin_main
import pytest
from conftest import FakeContext, FakeEvent, collect

GLOBAL_ADMIN = "999"
PLUGIN_OWNER = "111"


def _run(handler, event):
    return asyncio.run(collect(handler, event))


def _make_plugin(tmp_path, monkeypatch, config: dict, admins: list[str]):
    monkeypatch.setattr(
        plugin_main.StarTools,
        "get_data_dir",
        classmethod(lambda cls, name=None: tmp_path),
    )
    context = FakeContext(admins=admins)
    instance = plugin_main.ContactOwnerPlugin(context, config)
    monkeypatch.setattr(instance, "_ensure_background_tasks", lambda: None)
    return instance


@pytest.fixture()
def empty_owner_plugin(tmp_path, monkeypatch):
    instance = _make_plugin(tmp_path, monkeypatch, {}, [GLOBAL_ADMIN])
    yield instance
    instance.store.close()


def test_global_admin_is_owner_when_owner_ids_empty(empty_owner_plugin):
    admin_event = FakeEvent("/工单", sender_id=GLOBAL_ADMIN, admin=True)
    assert empty_owner_plugin._is_owner(admin_event) is True

    normal_event = FakeEvent("/工单", sender_id="10086", admin=False)
    assert empty_owner_plugin._is_owner(normal_event) is False


def test_owner_targets_fall_back_to_global_admin(empty_owner_plugin):
    """留空时留言应推到全局管理员的私聊会话。"""
    out = _run(empty_owner_plugin.cmd_contact_owner, FakeEvent("/联系主人 有人吗"))
    assert "已送达" in out[0][1]

    umo, _chain = empty_owner_plugin.context.sent[-1]
    assert umo == f"aiocqhttp:FriendMessage:{GLOBAL_ADMIN}"


def test_admin_can_reply_when_owner_ids_empty(empty_owner_plugin):
    _run(empty_owner_plugin.cmd_contact_owner, FakeEvent("/联系主人 求助"))
    ticket = empty_owner_plugin.store.list_open()[0]

    out = _run(
        empty_owner_plugin.cmd_reply,
        FakeEvent(f"/回复 {ticket.public_id} 收到", sender_id=GLOBAL_ADMIN, admin=True),
    )
    assert "已回复" in out[0][1]


def test_explicit_owner_ids_take_priority(tmp_path, monkeypatch):
    instance = _make_plugin(
        tmp_path,
        monkeypatch,
        {"owner_ids": [PLUGIN_OWNER], "allow_global_admin": False},
        [GLOBAL_ADMIN],
    )
    try:
        assert instance._is_owner(FakeEvent("/工单", sender_id=PLUGIN_OWNER)) is True
        # 关闭 allow_global_admin 后，全局管理员不再拥有权限
        assert instance._is_owner(FakeEvent("/工单", sender_id=GLOBAL_ADMIN, admin=True)) is False
        assert instance._effective_owner_ids() == [PLUGIN_OWNER]
    finally:
        instance.store.close()


def test_allow_global_admin_with_explicit_owner_ids(tmp_path, monkeypatch):
    instance = _make_plugin(
        tmp_path,
        monkeypatch,
        {"owner_ids": [PLUGIN_OWNER], "allow_global_admin": True},
        [GLOBAL_ADMIN],
    )
    try:
        assert instance._is_owner(FakeEvent("/工单", sender_id=PLUGIN_OWNER)) is True
        assert instance._is_owner(FakeEvent("/工单", sender_id=GLOBAL_ADMIN, admin=True)) is True
    finally:
        instance.store.close()


def test_help_reports_identity_source(empty_owner_plugin):
    out = _run(
        empty_owner_plugin.cmd_help,
        FakeEvent("/留言帮助", sender_id=GLOBAL_ADMIN, admin=True),
    )
    assert "AstrBot 全局管理员" in out[0][1]
