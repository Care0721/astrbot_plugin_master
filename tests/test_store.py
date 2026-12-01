"""SQLite 工单存储测试。"""

from __future__ import annotations

import time

import pytest
from astrbot_plugin_master.core.models import Direction, TicketStatus
from astrbot_plugin_master.core.store import TicketStore


@pytest.fixture()
def store(tmp_path):
    instance = TicketStore(tmp_path / "tickets.db", ttl_days=30)
    yield instance
    instance.close()


def _create(store: TicketStore, user_id: str = "10086", umo: str = "aiocqhttp:FriendMessage:10086"):
    return store.get_or_create_ticket(
        user_id=user_id,
        user_name="测试用户",
        umo=umo,
        platform="aiocqhttp",
        group_id="",
    )


def test_create_ticket(store):
    ticket = _create(store)
    assert ticket.is_open
    assert ticket.status is TicketStatus.OPEN
    assert len(ticket.public_id) == 6
    assert ticket.public_id == ticket.public_id.upper()
    assert ticket.message_count == 0


def test_reuse_open_ticket(store):
    first = _create(store)
    second = _create(store)
    assert first.id == second.id


def test_different_session_creates_new_ticket(store):
    first = _create(store)
    second = _create(store, umo="aiocqhttp:GroupMessage:555")
    assert first.id != second.id


def test_add_message_updates_count(store):
    ticket = _create(store)
    store.add_message(ticket.id, Direction.INBOUND, "你好")
    store.add_message(ticket.id, Direction.OUTBOUND, "收到")
    refreshed = store.get_by_public_id(ticket.public_id)
    assert refreshed is not None
    assert refreshed.message_count == 2

    messages = store.recent_messages(ticket.id)
    assert [m.content for m in messages] == ["你好", "收到"]
    assert messages[0].direction is Direction.INBOUND


def test_close_ticket(store):
    ticket = _create(store)
    closed = store.close_ticket(ticket.public_id.lower())
    assert closed is not None
    assert closed.status is TicketStatus.CLOSED
    assert store.list_open() == []


def test_list_open_orders_by_activity(store):
    first = _create(store, user_id="1", umo="aiocqhttp:FriendMessage:1")
    second = _create(store, user_id="2", umo="aiocqhttp:FriendMessage:2")
    store.add_message(first.id, Direction.INBOUND, "再次活跃")
    tickets = store.list_open()
    assert [t.id for t in tickets][0] == first.id
    assert second.id in [t.id for t in tickets]


def test_latest_ticket_for_user(store):
    ticket = _create(store)
    found = store.latest_ticket_for_user("10086")
    assert found is not None and found.id == ticket.id
    assert store.latest_ticket_for_user("404") is None


def test_purge_expired(store):
    ticket = _create(store)
    store.close_ticket(ticket.public_id)

    old = time.time() - 40 * 86400
    with store._lock:
        store._conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (old, ticket.id))
        store._conn.commit()

    assert store.purge_expired(30) == 1
    assert store.get_by_public_id(ticket.public_id) is None


def test_owner_sessions(store):
    store.remember_owner_session("aiocqhttp:FriendMessage:1", "aiocqhttp")
    store.remember_owner_session("aiocqhttp:FriendMessage:1", "aiocqhttp")
    store.remember_owner_session("telegram:FriendMessage:2", "telegram")
    sessions = store.list_owner_sessions()
    assert len(sessions) == 2
    assert "telegram:FriendMessage:2" in sessions


def test_persistence_across_reopen(tmp_path):
    path = tmp_path / "tickets.db"
    first = TicketStore(path)
    ticket = first.get_or_create_ticket(
        user_id="42", user_name="持久化", umo="aiocqhttp:FriendMessage:42", platform="aiocqhttp"
    )
    first.add_message(ticket.id, Direction.INBOUND, "重启后还在吗")
    first.close()

    second = TicketStore(path)
    try:
        restored = second.get_by_public_id(ticket.public_id)
        assert restored is not None
        assert restored.message_count == 1
    finally:
        second.close()
