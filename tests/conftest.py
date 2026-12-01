"""测试环境：为 AstrBot 运行时打一个最小桩。

插件本身只在 ``main.py`` 里依赖 AstrBot，核心逻辑是纯 Python。
这里用 ``types.ModuleType`` 构造 ``astrbot`` 包，让 ``main.py`` 可以在
没有安装 AstrBot 的环境中完成导入与端到端流程测试。
"""

from __future__ import annotations

import logging
import sys
import tempfile
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))


def _build_stub() -> None:
    """构造并注册 astrbot 桩模块（只执行一次）。"""
    if "astrbot" in sys.modules:
        return

    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    api_event = types.ModuleType("astrbot.api.event")
    api_filter = types.ModuleType("astrbot.api.event.filter")
    api_star = types.ModuleType("astrbot.api.star")
    message_components = types.ModuleType("astrbot.api.message_components")

    class AstrBotConfig(dict):
        """配置桩，行为等价于 dict。"""

        def save_config(self) -> None:  # pragma: no cover - 仅保持接口
            return None

    def _decorator_factory(*_args, **_kwargs):
        def wrapper(func):
            return func

        return wrapper

    class EventMessageType:
        ALL = "all"
        PRIVATE_MESSAGE = "private"
        GROUP_MESSAGE = "group"

    class MessageChain:
        """消息链桩，只记录组件。"""

        def __init__(self) -> None:
            self.chain: list[tuple] = []

        def message(self, text: str) -> MessageChain:
            self.chain.append(("plain", text))
            return self

        def at(self, name: str, qq: str | int) -> MessageChain:
            self.chain.append(("at", name, qq))
            return self

        def get_plain_text(self) -> str:
            return "".join(item[1] for item in self.chain if item[0] == "plain")

    class AstrMessageEvent:
        """事件基类桩。"""

    class Context:
        """Context 桩。"""

    class Star:
        """Star 基类桩。"""

        name = "astrbot_plugin_master"
        author = "Care"

        def __init__(self, context=None) -> None:
            self.context = context

    class StarTools:
        """StarTools 桩，数据目录指向临时目录。"""

        _data_dir = Path(tempfile.mkdtemp(prefix="astrbot-stub-"))

        @classmethod
        def get_data_dir(cls, plugin_name: str | None = None) -> Path:
            path = cls._data_dir / (plugin_name or "plugin")
            path.mkdir(parents=True, exist_ok=True)
            return path

    class _Component:
        type = "Plain"

        def __init__(self, **kwargs) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class Plain(_Component):
        type = "Plain"

        def __init__(self, text: str = "", **kwargs) -> None:
            super().__init__(text=text, **kwargs)

    class At(_Component):
        type = "At"

    class Image(_Component):
        type = "Image"

        def __init__(self, file: str = "", url: str = "", **kwargs) -> None:
            super().__init__(file=file, url=url, **kwargs)

    class Record(_Component):
        type = "Record"

    class File(_Component):
        type = "File"

    class Video(_Component):
        type = "Video"

    # 组装模块
    api.AstrBotConfig = AstrBotConfig
    api.logger = logging.getLogger("astrbot")
    api.__path__ = []

    api_filter.command = _decorator_factory
    api_filter.command_group = _decorator_factory
    api_filter.event_message_type = _decorator_factory
    api_filter.permission_type = _decorator_factory
    api_filter.on_astrbot_loaded = _decorator_factory
    api_filter.on_llm_request = _decorator_factory
    api_filter.llm_tool = _decorator_factory
    api_filter.regex = _decorator_factory
    api_filter.EventMessageType = EventMessageType

    api_event.AstrMessageEvent = AstrMessageEvent
    api_event.MessageChain = MessageChain
    api_event.filter = api_filter
    api_event.__path__ = []

    api_star.Context = Context
    api_star.Star = Star
    api_star.StarTools = StarTools
    api_star.__path__ = []

    message_components.Plain = Plain
    message_components.At = At
    message_components.Image = Image
    message_components.Record = Record
    message_components.File = File
    message_components.Video = Video

    api.event = api_event
    api.star = api_star
    astrbot.api = api
    astrbot.__path__ = []

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = api_event
    sys.modules["astrbot.api.event.filter"] = api_filter
    sys.modules["astrbot.api.star"] = api_star
    sys.modules["astrbot.api.message_components"] = message_components


_build_stub()

# 必须在桩安装完成后导入
import astrbot_plugin_master.main as plugin_main  # noqa: E402


class FakeEvent:
    """事件假对象，覆盖插件实际用到的接口。"""

    def __init__(
        self,
        text: str,
        *,
        sender_id: str = "10086",
        sender_name: str = "测试用户",
        platform: str = "aiocqhttp",
        umo: str | None = None,
        group_id: str = "",
        components: list | None = None,
        admin: bool = False,
    ) -> None:
        self.message_str = text
        self.sender_id = sender_id
        self.sender_name = sender_name
        self.platform = platform
        self.umo = umo or f"{platform}:FriendMessage:{sender_id}"
        self.group_id = group_id
        self.components = components or []
        self.admin = admin

    def get_sender_id(self) -> str:
        return self.sender_id

    def get_sender_name(self) -> str:
        return self.sender_name

    def get_platform_name(self) -> str:
        return self.platform

    def get_group_id(self) -> str:
        return self.group_id

    def get_messages(self) -> list:
        return self.components

    def is_admin(self) -> bool:
        return self.admin

    def is_private_chat(self) -> bool:
        return not self.group_id

    def plain_result(self, text: str) -> tuple[str, str]:
        return ("plain", text)

    @property
    def unified_msg_origin(self) -> str:
        return self.umo


class FakeContext:
    """Context 假对象，记录所有主动发送。"""

    def __init__(self, admins: list[str] | None = None) -> None:
        self.sent: list[tuple[str, object]] = []
        self.fail_umos: set[str] = set()
        self.config = {"admins_id": admins if admins is not None else ["3524815759"]}

    async def send_message(self, umo: str, chain) -> bool:
        if umo in self.fail_umos:
            return False
        self.sent.append((umo, chain))
        return True

    def get_config(self, umo: str | None = None) -> dict:
        return self.config


async def collect(handler, event) -> list:
    """把异步生成器 handler 的结果收集成列表。"""
    return [item async for item in handler(event)]


@pytest.fixture()
def plugin(tmp_path, monkeypatch):
    """构造一个使用临时数据库的插件实例。"""
    monkeypatch.setattr(
        plugin_main.StarTools,
        "get_data_dir",
        classmethod(lambda cls, name=None: tmp_path),
    )
    context = FakeContext()
    instance = plugin_main.ContactOwnerPlugin(context, {"owner_ids": ["3524815759"]})
    # 测试中不启动后台清理任务，避免事件循环关闭后残留任务
    monkeypatch.setattr(instance, "_ensure_background_tasks", lambda: None)
    yield instance
    instance.store.close()
