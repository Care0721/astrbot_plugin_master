"""平台能力测试：OneBot 与 QQ 官方机器人的差异。"""

from __future__ import annotations

from astrbot_plugin_master.core.platforms import (
    is_limited_group,
    is_onebot,
    is_qq_official,
    normalize,
    passive_window_expired,
    platform_id_from_umo,
    supports_at,
)


def test_normalize():
    assert normalize(" QQ_Official ") == "qq_official"
    assert normalize(None) == ""


def test_platform_detection():
    assert is_onebot("aiocqhttp")
    assert is_onebot("napcat")
    assert is_onebot("OneBot_V11")
    assert not is_onebot("qq_official")

    assert is_qq_official("qq_official")
    assert is_qq_official("qq_official_webhook")
    assert not is_qq_official("aiocqhttp")


def test_supports_at():
    # OneBot / Telegram 支持 @
    assert supports_at("aiocqhttp") is True
    assert supports_at("napcat") is True
    assert supports_at("telegram") is True
    # QQ 官方、企业微信、钉钉不支持
    assert supports_at("qq_official") is False
    assert supports_at("qq_official_webhook") is False
    assert supports_at("wecom") is False
    assert supports_at("dingtalk") is False
    # 未知平台保守处理
    assert supports_at("") is False
    assert supports_at("some_new_platform") is False


def test_is_limited_group():
    assert is_limited_group("qq_official", "GROUP_OPENID") is True
    assert is_limited_group("qq_official", "") is False
    assert is_limited_group("aiocqhttp", "123456") is False


def test_passive_window_expired():
    assert passive_window_expired(1000.0, 1000.0 + 60) is False
    assert passive_window_expired(1000.0, 1000.0 + 300) is True


def test_platform_id_from_umo():
    assert platform_id_from_umo("aiocqhttp:FriendMessage:10086") == "aiocqhttp"
    assert platform_id_from_umo("my_qq_bot:FriendMessage:OPENID") == "my_qq_bot"
    assert platform_id_from_umo("") == ""
    assert platform_id_from_umo(None) == ""
