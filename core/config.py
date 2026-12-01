"""配置读取与校验。

AstrBot 会把 ``_conf_schema.json`` 声明的配置注入插件 ``__init__``。
本模块负责把任意（可能缺项、类型错误、手写）的配置字典收敛成强类型对象，
避免插件在运行期因为一个错误配置直接崩溃。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

# 默认主人 ID：保持与原版行为一致，用户可在 WebUI 中修改。
DEFAULT_OWNER_IDS: tuple[str, ...] = ("3524815759",)

_SPLIT_PATTERN = re.compile(r"[,，;；\s]+")

_TRUE_WORDS = {"1", "true", "yes", "on", "y", "是", "开", "开启"}
_FALSE_WORDS = {"0", "false", "no", "off", "n", "否", "关", "关闭"}


def _as_int(
    raw: Any, default: int, *, minimum: int | None = None, maximum: int | None = None
) -> int:
    """把配置值转换为整数，非法值回退默认值并做上下界裁剪。"""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _as_bool(raw: Any, default: bool) -> bool:
    """把配置值转换为布尔值，兼容 ``"true"`` / ``"是"`` 等写法。"""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        text = raw.strip().lower()
        if text in _TRUE_WORDS:
            return True
        if text in _FALSE_WORDS:
            return False
    return default


def _as_str_list(raw: Any) -> list[str]:
    """把配置值收敛为去重后的字符串列表，兼容字符串、列表、数字。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        items: Iterable[Any] = _SPLIT_PATTERN.split(raw)
    elif isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = [raw]

    result: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
    return result


@dataclass(slots=True)
class PluginConfig:
    """插件运行期配置。

    所有字段都有安全默认值，配置缺失时插件仍可正常启动。
    """

    owner_ids: list[str] = field(default_factory=lambda: list(DEFAULT_OWNER_IDS))
    """主人 / 管理员 ID 列表。"""
    owner_umos: list[str] = field(default_factory=list)
    """主人会话 UMO 列表，格式 ``platform:message_type:session_id``。"""
    allow_global_admin: bool = True
    """是否允许 AstrBot 全局管理员使用管理指令。"""
    enable_at: bool = True
    """回复用户时是否尝试 @ 用户。"""
    max_content_length: int = 1000
    """单条留言最大字符数。"""
    rate_limit_count: int = 5
    """限流窗口内允许的留言条数，<=0 表示关闭限流。"""
    rate_limit_window: int = 60
    """限流窗口长度（秒）。"""
    ticket_ttl_days: int = 30
    """工单保留天数，超期自动清理。"""
    forward_media_links: bool = True
    """转发留言时是否附带图片链接。"""
    list_page_size: int = 10
    """工单列表单页数量。"""
    history_limit: int = 10
    """工单详情展示的历史消息条数。"""

    @property
    def owner_id_set(self) -> set[str]:
        """主人 ID 的集合形式，便于 O(1) 判断。"""
        return set(self.owner_ids)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> PluginConfig:
        """从 AstrBot 配置字典构造配置对象。"""
        data: Mapping[str, Any] = raw or {}

        owner_ids = _as_str_list(data.get("owner_ids")) or list(DEFAULT_OWNER_IDS)
        owner_umos = _as_str_list(data.get("owner_umos"))

        return cls(
            owner_ids=owner_ids,
            owner_umos=owner_umos,
            allow_global_admin=_as_bool(data.get("allow_global_admin"), True),
            enable_at=_as_bool(data.get("enable_at"), True),
            max_content_length=_as_int(
                data.get("max_content_length"), 1000, minimum=50, maximum=5000
            ),
            rate_limit_count=_as_int(data.get("rate_limit_count"), 5, minimum=0, maximum=100),
            rate_limit_window=_as_int(data.get("rate_limit_window"), 60, minimum=1, maximum=86400),
            ticket_ttl_days=_as_int(data.get("ticket_ttl_days"), 30, minimum=1, maximum=3650),
            forward_media_links=_as_bool(data.get("forward_media_links"), True),
            list_page_size=_as_int(data.get("list_page_size"), 10, minimum=1, maximum=50),
            history_limit=_as_int(data.get("history_limit"), 10, minimum=1, maximum=50),
        )
