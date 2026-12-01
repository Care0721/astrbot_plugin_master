"""纯函数工具：指令解析、消息摘要、文本截断。

本模块刻意不导入 AstrBot，任何逻辑都可以直接用假对象做单元测试。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

_LEADING_SLASH = re.compile(r"^[/／]\s*")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_BLANK_LINES = re.compile(r"\n{3,}")

# 非文本消息在转发文案中的占位标记。
_COMPONENT_LABELS: dict[str, str] = {
    "image": "[图片]",
    "record": "[语音]",
    "video": "[视频]",
    "file": "[文件]",
    "face": "[表情]",
    "forward": "[合并转发]",
    "nodes": "[合并转发]",
    "node": "",
    "poke": "[戳一戳]",
    "music": "[音乐]",
    "share": "[分享]",
    "location": "[位置]",
    "json": "[卡片消息]",
    "rps": "[猜拳]",
    "dice": "[骰子]",
    "shake": "[窗口抖动]",
}

# 这些组件本身不携带用户想表达的内容，转发时直接忽略。
_IGNORED_TYPES = {"plain", "text", "at", "atall", "reply", "", "unknown"}


def strip_command(text: str | None, commands: Sequence[str]) -> str:
    """去掉消息开头的指令名，返回剩余内容。

    同时兼容 ``/指令``、``／指令`` 以及无前缀写法；只有指令名后紧跟空白
    或字符串结束时才视为匹配，避免 ``回复我`` 被误判为 ``回复`` 指令。

    Args:
        text: 原始消息文本。
        commands: 该指令的全部名称与别名。

    Returns:
        去掉指令名后的内容（已去除首尾空白）。
    """
    raw = (text or "").strip()
    if not raw:
        return ""

    raw = _LEADING_SLASH.sub("", raw)
    for name in sorted(commands, key=len, reverse=True):
        if not name or not raw.startswith(name):
            continue
        rest = raw[len(name) :]
        if not rest or rest[0].isspace():
            return rest.strip()
    return raw


def parse_reply_payload(text: str | None, commands: Sequence[str]) -> tuple[str, str] | None:
    """解析 ``/回复 <工单号或用户ID> <内容>``。

    Returns:
        ``(目标, 内容)``；格式不完整时返回 ``None``。
    """
    payload = strip_command(text, commands)
    if not payload:
        return None

    parts = payload.split(maxsplit=1)
    if len(parts) < 2:
        return None

    target, content = parts[0].strip(), parts[1].strip()
    if not target or not content:
        return None
    return target, content


def _component_type(component: Any) -> str:
    """读取消息组件类型，兼容 ``ComponentType`` 枚举。"""
    raw = getattr(component, "type", "")
    raw = getattr(raw, "value", raw)
    return str(raw).strip().lower()


def summarize_components(
    components: Iterable[Any] | None,
    *,
    with_links: bool = True,
    max_items: int = 5,
) -> str:
    """把非文本消息组件转换为可读的文字摘要。

    例如一张图片会被转成 ``[图片]``，开启 ``with_links`` 时再补上图片链接，
    这样主人即使在纯文本平台上也能知道用户发了什么。

    Args:
        components: AstrBot 消息组件列表。
        with_links: 是否附带图片直链。
        max_items: 最多展示的组件数量，超出用省略号表示。

    Returns:
        多行文本摘要，没有可展示内容时返回空字符串。
    """
    if not components:
        return ""

    parts: list[str] = []
    for component in components:
        ctype = _component_type(component)
        if ctype in _IGNORED_TYPES:
            continue

        label = _COMPONENT_LABELS.get(ctype, f"[{ctype}]")
        if ctype == "file":
            name = str(getattr(component, "name", "") or "").strip()
            label = f"[文件: {name}]" if name else "[文件]"

        if label:
            parts.append(label)

        if with_links and ctype == "image":
            url = getattr(component, "url", "") or getattr(component, "file", "") or ""
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                parts.append(url)

        if len(parts) >= max_items:
            parts.append("…")
            break

    return "\n".join(parts)


def truncate(text: str, limit: int) -> str:
    """截断过长文本，末尾追加省略号。"""
    if limit <= 0 or len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def sanitize_text(text: str | None, *, max_blank_lines: int = 2) -> str:
    """清理用户输入中的控制字符，统一换行并压缩多余空行。

    Args:
        text: 原始文本。
        max_blank_lines: 连续换行最多保留的个数（2 表示保留一个空行）。

    Returns:
        清理后的文本（已去除首尾空白）。
    """
    if not text:
        return ""
    cleaned = _CONTROL_CHARS.sub("", str(text))
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _MULTI_BLANK_LINES.sub("\n" * max(1, max_blank_lines), cleaned)
    return cleaned.strip()


def format_timestamp(timestamp: float, *, with_year: bool = False) -> str:
    """把时间戳格式化为 ``MM-DD HH:MM`` 或 ``YYYY-MM-DD HH:MM``。"""
    import datetime

    moment = datetime.datetime.fromtimestamp(timestamp)
    return moment.strftime("%Y-%m-%d %H:%M" if with_year else "%m-%d %H:%M")
