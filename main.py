"""联系管理员（工单）插件。

用户通过 ``/联系主人 <内容>`` 给管理员留言，管理员用 ``/回复 <工单号> <内容>``
回复。留言会持久化到 SQLite，机器人重启或插件重载都不会丢失。

设计要点：

- 主人 ID、主人会话均可配置，不再硬编码平台名（原版写死 ``llbot``）；
- 自动学习主人的私聊会话，兼容任意适配器；
- 工单化：每条留言有短工单号，支持列表、详情、关闭；
- 滑动窗口限流，防止刷屏；
- 所有对外发送都做了异常兜底，单条失败不会影响插件运行。
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.star import Context, Star

try:  # AstrBot >= 4.5 提供 StarTools，旧版本回退到手工路径
    from astrbot.api.star import StarTools
except ImportError:  # pragma: no cover - 仅旧版本触发
    StarTools = None  # type: ignore[assignment]

from .core.config import PluginConfig
from .core.messages import (
    USAGE_CONTACT,
    USAGE_REPLY,
    content_limit,
    help_text,
    my_tickets_text,
    new_ticket_text,
    owner_reply_text,
    profile_for,
    ticket_closed_text,
    ticket_detail_text,
    ticket_list_text,
    ticket_not_found_text,
)
from .core.models import Direction, Ticket
from .core.parsing import (
    parse_reply_payload,
    sanitize_text,
    strip_command,
    summarize_components,
    truncate,
)
from .core.platforms import (
    is_limited_group,
    is_qq_official,
    normalize,
    passive_window_expired,
    platform_id_from_umo,
    supports_at,
)
from .core.ratelimit import SlidingWindowLimiter
from .core.store import TicketStore

PLUGIN_NAME = "astrbot_plugin_master"

CONTACT_COMMANDS = ("联系主人", "联系管理员", "留言", "contact")
REPLY_COMMANDS = ("回复", "reply")
DETAIL_COMMANDS = ("工单详情", "ticket")
CLOSE_COMMANDS = ("关闭工单", "close")

_CLEANUP_INTERVAL = 6 * 3600
_MAX_OWNER_SESSIONS = 5


class ContactOwnerPlugin(Star):
    """用户与管理员双向留言。

    指令：
        /联系主人 <内容>   给主人留言
        /回复 <工单号> <内容>   主人回复用户
        /工单              主人查看待处理工单
        /工单详情 <工单号>  查看工单对话记录
        /关闭工单 <工单号>  关闭工单
        /我的工单          查看自己的工单
    """

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.cfg = PluginConfig.from_mapping(dict(config) if config else None)

        data_dir = self._resolve_data_dir()
        self.store = TicketStore(data_dir / "tickets.db", ttl_days=self.cfg.ticket_ttl_days)
        self.limiter = SlidingWindowLimiter(
            self.cfg.rate_limit_count,
            self.cfg.rate_limit_window,
        )
        self._cleanup_task: asyncio.Task | None = None

        logger.info(
            "[联系管理员] 已加载，主人 ID=%s，工单库=%s",
            self.cfg.owner_ids or "未配置（使用 AstrBot 全局管理员）",
            self.store.db_path,
        )

    # ------------------------------------------------------------ 生命周期

    @filter.on_astrbot_loaded()
    async def on_astrbot_loaded(self) -> None:
        """AstrBot 启动完成后拉起后台清理任务。"""
        self._ensure_background_tasks()

    async def terminate(self) -> None:
        """插件卸载 / 停用时释放资源。"""
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._cleanup_task
            self._cleanup_task = None
        self.store.close()
        logger.info("[联系管理员] 插件已卸载")

    def _ensure_background_tasks(self) -> None:
        """惰性启动后台任务，兼容未触发 on_astrbot_loaded 的旧版本。"""
        if self._cleanup_task is not None and not self._cleanup_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # pragma: no cover - 无事件循环时直接跳过
            return
        self._cleanup_task = loop.create_task(self._cleanup_loop())

    async def _cleanup_loop(self) -> None:
        """周期性清理过期工单与限流缓存。"""
        while True:
            try:
                removed = await asyncio.to_thread(
                    self.store.purge_expired, self.cfg.ticket_ttl_days
                )
                if removed:
                    logger.info(f"[联系管理员] 已清理过期工单 {removed} 条")
                self.limiter.cleanup()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[联系管理员] 后台清理任务异常")
            await asyncio.sleep(_CLEANUP_INTERVAL)

    # ------------------------------------------------------------ 用户指令

    @filter.command("联系主人", alias={"联系管理员", "留言", "contact"})
    async def cmd_contact_owner(self, event: AstrMessageEvent):
        """给主人留言，例如：/联系主人 机器人回复出错了"""
        try:
            self._ensure_background_tasks()

            if self._is_owner(event):
                yield event.plain_result(
                    "你就是主人，无需给自己留言。\n发送 /工单 查看待处理留言。"
                )
                return

            content = self._extract_content(event)
            if not content:
                yield event.plain_result(USAGE_CONTACT)
                return

            sender_id = str(event.get_sender_id())
            # 同一用户在不同会话（私聊/不同群）独立限流
            allowed, retry_after = self.limiter.allow(f"{event.unified_msg_origin}:{sender_id}")
            if not allowed:
                yield event.plain_result(f"⏳ 发送太频繁，请 {retry_after:.0f} 秒后再试。")
                return

            ticket = self.store.get_or_create_ticket(
                user_id=sender_id,
                user_name=event.get_sender_name() or "",
                umo=event.unified_msg_origin,
                platform=normalize(event.get_platform_name()),
                group_id=event.get_group_id() or "",
            )
            self.store.add_message(ticket.id, Direction.INBOUND, content)

            delivered = await self._notify_owners(event, ticket, content)
            if not delivered:
                yield event.plain_result(
                    "❌ 留言暂未送达主人：没有可用的主人会话。\n"
                    "请让主人在私聊中随便发一条消息（插件会自动记录会话），"
                    "或在插件配置中填写「主人会话 UMO」。"
                )
                return

            yield event.plain_result(
                f"✅ 留言已送达主人（工单 #{ticket.public_id}）。\n"
                "主人回复后会在这里通知你，发送 /我的工单 可查看进度。"
            )
        except Exception:
            logger.exception("[联系管理员] 处理留言失败")
            yield event.plain_result("❌ 处理留言时出错，请稍后重试。")

    @filter.command("我的工单", alias={"my_tickets"})
    async def cmd_my_tickets(self, event: AstrMessageEvent):
        """查看自己提交过的工单"""
        try:
            tickets = self.store.list_for_user(
                str(event.get_sender_id()), limit=self.cfg.list_page_size
            )
            yield event.plain_result(
                my_tickets_text(tickets, profile_for(event.get_platform_name()))
            )
        except Exception:
            logger.exception("[联系管理员] 查询我的工单失败")
            yield event.plain_result("❌ 查询失败，请稍后重试。")

    # ------------------------------------------------------------ 主人指令

    @filter.command("回复", alias={"reply"})
    async def cmd_reply(self, event: AstrMessageEvent):
        """回复用户，例如：/回复 A1B2C3 收到，我看看"""
        try:
            if not self._is_owner(event):
                return
            self._remember_owner(event)

            parsed = parse_reply_payload(event.message_str, REPLY_COMMANDS)
            if parsed is None:
                yield event.plain_result(USAGE_REPLY)
                return

            target, raw_content = parsed
            ticket = self._resolve_ticket(target)
            if ticket is None:
                yield event.plain_result(
                    ticket_not_found_text(target, profile_for(event.get_platform_name()))
                )
                return

            # 回复渲染在用户所在平台，排版按工单记录的平台选择
            profile = profile_for(ticket.platform)
            content = truncate(
                sanitize_text(raw_content),
                content_limit(profile, self.cfg.max_content_length),
            )

            # QQ 官方群聊只有 5 分钟被动窗口，超出后主动消息会被平台丢弃
            window_warning = is_limited_group(
                ticket.platform, ticket.group_id
            ) and passive_window_expired(ticket.updated_at, time.time())

            if not await self._send_to_user(ticket, content):
                hint = ""
                if is_qq_official(ticket.platform):
                    hint = (
                        "\nQQ 官方机器人的主动消息有配额与 5 分钟窗口限制，"
                        "可让用户重新发一条留言后再回复。"
                    )
                yield event.plain_result(
                    f"❌ 回复失败：无法向 {ticket.umo} 发送消息。\n"
                    f"用户可能已删除会话或适配器离线。{hint}"
                )
                return

            self.store.add_message(ticket.id, Direction.OUTBOUND, content, reopen=False)
            message = f"🚀 已回复 #{ticket.public_id}（{ticket.display_user}）"
            if window_warning:
                message += (
                    "\n⚠️ 该工单来自 QQ 官方群聊，距用户最后发言已超过 4 分 30 秒，"
                    "被动消息窗口可能已关闭，用户未必能收到。"
                )
            yield event.plain_result(message)
        except Exception:
            logger.exception("[联系管理员] 回复用户失败")
            yield event.plain_result("❌ 回复时出错，请稍后重试。")

    @filter.command("工单", alias={"tickets", "待处理"})
    async def cmd_tickets(self, event: AstrMessageEvent):
        """查看待处理工单列表"""
        try:
            if not self._is_owner(event):
                return
            self._remember_owner(event)

            tickets = self.store.list_open(limit=self.cfg.list_page_size)
            yield event.plain_result(
                ticket_list_text(
                    tickets,
                    self.store.count_open(),
                    profile_for(event.get_platform_name()),
                )
            )
        except Exception:
            logger.exception("[联系管理员] 查询工单列表失败")
            yield event.plain_result("❌ 查询失败，请稍后重试。")

    @filter.command("工单详情", alias={"ticket"})
    async def cmd_ticket_detail(self, event: AstrMessageEvent):
        """查看工单对话记录，例如：/工单详情 A1B2C3"""
        try:
            if not self._is_owner(event):
                return
            self._remember_owner(event)

            target = strip_command(event.message_str, DETAIL_COMMANDS)
            if not target:
                yield event.plain_result("📮 用法：/工单详情 <工单号>")
                return

            ticket = self._resolve_ticket(target)
            if ticket is None:
                yield event.plain_result(
                    ticket_not_found_text(target, profile_for(event.get_platform_name()))
                )
                return

            messages = self.store.recent_messages(ticket.id, limit=self.cfg.history_limit)
            yield event.plain_result(
                ticket_detail_text(ticket, messages, profile_for(event.get_platform_name()))
            )
        except Exception:
            logger.exception("[联系管理员] 查询工单详情失败")
            yield event.plain_result("❌ 查询失败，请稍后重试。")

    @filter.command("关闭工单", alias={"close"})
    async def cmd_close_ticket(self, event: AstrMessageEvent):
        """关闭工单，例如：/关闭工单 A1B2C3"""
        try:
            target = strip_command(event.message_str, CLOSE_COMMANDS)
            if not target:
                yield event.plain_result("📮 用法：/关闭工单 <工单号>")
                return

            ticket = self._resolve_ticket(target)
            if ticket is None:
                yield event.plain_result(
                    ticket_not_found_text(target, profile_for(event.get_platform_name()))
                )
                return

            # 主人可关闭任意工单，用户只能关闭自己的
            if not self._is_owner(event) and ticket.user_id != str(event.get_sender_id()):
                return

            closed = self.store.close_ticket(ticket.public_id)
            if closed is None:
                yield event.plain_result(
                    ticket_not_found_text(target, profile_for(event.get_platform_name()))
                )
                return
            yield event.plain_result(
                ticket_closed_text(closed, profile_for(event.get_platform_name()))
            )
        except Exception:
            logger.exception("[联系管理员] 关闭工单失败")
            yield event.plain_result("❌ 操作失败，请稍后重试。")

    @filter.command("留言帮助", alias={"联系帮助"})
    async def cmd_help(self, event: AstrMessageEvent):
        """查看联系管理员插件的用法"""
        is_owner = self._is_owner(event)
        if is_owner:
            self._remember_owner(event)
        yield event.plain_result(
            help_text(
                is_owner=is_owner,
                platform_name=event.get_platform_name() or "",
                sender_id=str(event.get_sender_id()),
                umo=event.unified_msg_origin,
                identity_source=(
                    "插件 owner_ids" if self.cfg.owner_ids else "AstrBot 全局管理员（admins_id）"
                ),
                profile=profile_for(event.get_platform_name()),
            )
        )

    # ------------------------------------------------------------ 内部实现

    @staticmethod
    def _resolve_data_dir() -> Path:
        """获取插件数据目录，遵循 AstrBot 的 data 目录规范。"""
        if StarTools is not None:
            try:
                return Path(StarTools.get_data_dir(PLUGIN_NAME))
            except Exception as exc:  # pragma: no cover - 依赖运行时环境
                logger.warning(f"[联系管理员] 获取数据目录失败，回退默认路径：{exc}")
        fallback = Path("data") / "plugin_data" / PLUGIN_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    def _is_owner(self, event: AstrMessageEvent) -> bool:
        """判断发送者是否为主人或全局管理员。

        规则：
        - 配置了 ``owner_ids``：列表内账号直接通过；``allow_global_admin`` 为真时
          额外允许 AstrBot 全局管理员。
        - 未配置 ``owner_ids``（默认）：直接使用 AstrBot 全局管理员（``admins_id``），
          由框架在消息管道中判定，``event.is_admin()`` 即结果。
        """
        if str(event.get_sender_id()) in self.cfg.owner_id_set:
            return True

        try:
            is_admin = bool(event.is_admin())
        except Exception:  # pragma: no cover - 旧版本无此接口
            return False

        if self.cfg.owner_ids:
            return self.cfg.allow_global_admin and is_admin
        return is_admin

    def _effective_owner_ids(self) -> list[str]:
        """返回实际生效的主人 ID 列表。

        ``owner_ids`` 留空时读取 AstrBot 全局管理员配置（``admins_id``），
        这样插件无需重复维护一份 ID。
        """
        if self.cfg.owner_ids:
            return list(self.cfg.owner_ids)

        try:
            config = self.context.get_config()
            admins = config.get("admins_id", []) if hasattr(config, "get") else []
        except Exception:
            logger.exception("[联系管理员] 读取 AstrBot 全局管理员失败")
            return []

        result: list[str] = []
        for admin in admins or []:
            text = str(admin).strip()
            if text and text not in result:
                result.append(text)
        return result

    def _remember_owner(self, event: AstrMessageEvent) -> None:
        """只在私聊场景记录主人会话，避免把留言推到群聊里。"""
        try:
            if hasattr(event, "is_private_chat") and not event.is_private_chat():
                return
        except Exception:
            pass
        self.store.remember_owner_session(event.unified_msg_origin, event.get_platform_name() or "")

    def _owner_targets(self, event: AstrMessageEvent) -> list[str]:
        """计算留言要推送的主人会话列表。"""
        targets: list[str] = []

        def add(umo: str) -> None:
            if umo and umo not in targets:
                targets.append(umo)

        for umo in self.cfg.owner_umos:
            add(umo)

        try:
            for umo in self.store.list_owner_sessions(limit=_MAX_OWNER_SESSIONS):
                add(umo)
        except Exception:
            logger.exception("[联系管理员] 读取主人会话失败")
        if not targets:
            # 用 umo 第一段（平台实例 ID）而不是适配器类型名：
            # QQ 官方、OneBot 都允许用户自定义平台实例 ID。
            platform_id = platform_id_from_umo(event.unified_msg_origin)
            if platform_id:
                for owner_id in self._effective_owner_ids():
                    add(f"{platform_id}:FriendMessage:{owner_id}")

        return targets

    async def _notify_owners(
        self,
        event: AstrMessageEvent,
        ticket: Ticket,
        content: str,
    ) -> bool:
        """把新留言推送给所有可用的主人会话。"""
        targets = self._owner_targets(event)
        if not targets:
            logger.warning("[联系管理员] 没有可用的主人会话，留言未送达")
            return False

        text = new_ticket_text(ticket, content, profile_for(ticket.platform))
        delivered = False
        for umo in targets:
            if await self._send(umo, MessageChain().message(text)):
                delivered = True
        return delivered

    async def _send_to_user(self, ticket: Ticket, content: str) -> bool:
        """把主人回复发送给用户，优先 @，失败时自动降级为纯文本。"""
        text = owner_reply_text(ticket, content, profile_for(ticket.platform))

        if self.cfg.enable_at and self._supports_at(ticket):
            try:
                chain = MessageChain()
                chain.at(name=ticket.user_name or ticket.user_id, qq=ticket.user_id)
                chain.message(text)
                if await self._send(ticket.umo, chain):
                    return True
                logger.warning("[联系管理员] @ 回复失败，降级为纯文本重试")
            except Exception:
                logger.warning("[联系管理员] 构造 @ 消息失败，降级为纯文本", exc_info=True)

        return await self._send(ticket.umo, MessageChain().message(text))

    @staticmethod
    def _supports_at(ticket: Ticket) -> bool:
        """仅在确认支持 @ 且用户 ID 为数字时尝试 @。

        OneBot / Telegram 支持；QQ 官方机器人不支持 At 组件，
        企业微信、钉钉等同样不支持，统一走纯文本。
        """
        return supports_at(ticket.platform) and ticket.user_id.isdigit()

    async def _send(self, umo: str, chain: MessageChain) -> bool:
        """发送消息并吞掉异常；失败时重试一次，仍失败返回 False。"""
        for attempt in (1, 2):
            try:
                if await self.context.send_message(umo, chain):
                    return True
                logger.warning("[联系管理员] 发送未命中平台（第 %s 次）：%s", attempt, umo)
            except Exception:
                logger.exception(f"[联系管理员] 发送消息失败（第 {attempt} 次）：{umo}")
            if attempt == 1:
                await asyncio.sleep(0.5)
        return False

    def _extract_content(self, event: AstrMessageEvent) -> str:
        """提取用户留言内容：纯文本 + 非文本组件摘要。"""
        text = sanitize_text(strip_command(event.message_str, CONTACT_COMMANDS))

        try:
            components = event.get_messages()
        except Exception:
            components = getattr(event.message_obj, "message", [])

        media = summarize_components(components, with_links=self.cfg.forward_media_links)
        content = "\n".join(part for part in (text.strip(), media.strip()) if part)

        profile = profile_for(event.get_platform_name())
        return truncate(content, content_limit(profile, self.cfg.max_content_length))

    def _resolve_ticket(self, target: str) -> Ticket | None:
        """按工单号或用户 ID 定位工单。"""
        ticket = self.store.get_by_public_id(target)
        if ticket is not None:
            return ticket
        return self.store.latest_ticket_for_user(target.strip())
