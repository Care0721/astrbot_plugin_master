"""平台能力适配。

同一个插件要同时跑在 OneBot（aiocqhttp）和 QQ 官方机器人上，两者差异明显：

============  ==========================  ==============================
能力          OneBot v11 (aiocqhttp)      QQ 官方机器人
============  ==========================  ==============================
@ 用户        支持                        不支持，发送 At 会报错或丢失
用户标识      QQ 号（数字）               openid（长字符串，按场景区分）
主动消息      无限制                      私聊有配额；群聊只能在被动窗口内
群会话 ID     group_id_user_id            group_openid
============  ==========================  ==============================

本模块把这些差异收敛成几个纯函数，主流程只问「能不能 @」「是不是 QQ 官方群聊」，
不再到处写平台名判断。
"""

from __future__ import annotations

QQ_OFFICIAL_PLATFORMS = frozenset({"qq_official", "qq_official_webhook"})
"""QQ 官方机器人适配器（WebSocket 与 Webhook 两种接入方式）。"""

ONEBOT_PLATFORMS = frozenset(
    {
        "aiocqhttp",
        "onebot",
        "onebot_v11",
        "onebot11",
        "llonebot",
        "napcat",
        "lagrange",
    }
)
"""OneBot v11 及其常见分支/别名。"""

_NO_AT_PLATFORMS = QQ_OFFICIAL_PLATFORMS | frozenset(
    {
        "dingtalk",
        "wecom",
        "wecom_ai_bot",
        "weixin_official_account",
        "weixin_oc",
    }
)
"""明确不支持发送 At 组件的平台。"""

QQ_OFFICIAL_PASSIVE_WINDOW = 270.0
"""QQ 官方被动消息窗口（秒）。官方限制为 5 分钟，这里留 30 秒余量。"""


def normalize(platform: str | None) -> str:
    """规范化平台名，便于比较。"""
    return (platform or "").strip().lower()


def is_qq_official(platform: str | None) -> bool:
    """是否为 QQ 官方机器人。"""
    return normalize(platform) in QQ_OFFICIAL_PLATFORMS


def is_onebot(platform: str | None) -> bool:
    """是否为 OneBot v11（含 NapCat / Lagrange 等分支）。"""
    return normalize(platform) in ONEBOT_PLATFORMS


def supports_at(platform: str | None) -> bool:
    """该平台是否适合发送 At 组件。

    OneBot 与 Telegram 支持；QQ 官方、企业微信、钉钉等不支持。
    未知平台一律返回 ``False``，让调用方降级为纯文本，避免发送失败。
    """
    name = normalize(platform)
    if not name or name in _NO_AT_PLATFORMS:
        return False
    return is_onebot(name) or name == "telegram"


def is_limited_group(platform: str | None, group_id: str | None) -> bool:
    """是否为「只能被动回复」的群聊场景（QQ 官方群）。"""
    return is_qq_official(platform) and bool(group_id)


def passive_window_expired(
    ticket_updated_at: float, now: float, *, window: float = QQ_OFFICIAL_PASSIVE_WINDOW
) -> bool:
    """判断 QQ 官方被动消息窗口是否已过期。

    Args:
        ticket_updated_at: 工单最后活跃时间（用户最后发言时间）。
        now: 当前时间戳。
        window: 窗口长度，默认 270 秒。

    Returns:
        超出窗口返回 ``True``。
    """
    return (now - ticket_updated_at) > window


def platform_id_from_umo(umo: str | None) -> str:
    """从 unified_msg_origin 中取出平台实例 ID。

    AstrBot 允许用户给平台实例自定义 ID（QQ 官方尤其常见），
    因此推导主人会话时必须用 ``event.unified_msg_origin`` 的第一段，
    而不是 ``event.get_platform_name()``（那是适配器类型名）。
    """
    raw = (umo or "").strip()
    if not raw:
        return ""
    return raw.split(":", 1)[0].strip()
