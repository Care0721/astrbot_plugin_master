# ChangeLog

本文件记录 astrbot_plugin_master 的所有版本变更，格式参考 AstrBot 插件社区惯例：
`# 日期 版本号` + 分类小节。版本号遵循语义化版本（SemVer）。

# 2026/12/01 v8.0.0

## 🚀 重构：从「转发脚本」到「留言工单系统」

v7.10.0 是一个 81 行的单文件脚本：主人 ID 与平台名写死在代码里，会话只存在内存，
用户留言只要机器人重启就再也无法回复。v8.0.0 对整个插件做了重写，在保持指令兼容的
前提下补齐了持久化、工单管理、限流与跨平台能力。

### ✨ New Features（新功能）

- 新增工单机制：每条留言生成 6 位短工单号（如 `A2K7QM`），管理员回复、查询都基于工单号
- 留言持久化到 SQLite（`data/plugin_data/astrbot_plugin_master/tickets.db`），重启 / 重载不丢消息
- 新增 `/工单`：按活跃时间列出待处理工单
- 新增 `/工单详情 <工单号>`：查看完整对话记录（含用户与管理员双方消息）
- 新增 `/关闭工单 <工单号>`：管理员可关闭任意工单，用户可关闭自己的工单
- 新增 `/我的工单`：用户查看自己提交过的工单与处理状态
- 新增 `/留言帮助`：按身份展示可用指令
- 支持多个管理员：`owner_ids` 列表内所有账号均可使用管理指令
- 管理员会话自动学习：管理员私聊机器人发任意消息即被记录，无需手写 UMO
- 富媒体摘要：图片 / 语音 / 视频 / 文件会转为 `[图片]`、`[文件: log.txt]` 等摘要，图片可附带直链
- 滑动窗口限流：默认 60 秒 5 条，超出提示剩余等待时间，可在配置中关闭
- 后台清理任务：按 `ticket_ttl_days` 自动清理过期已关闭工单

### 🐛 Bug Fixes（修复）

- 修复转发给主人的内容包含指令前缀的问题（原版会把 `/联系主人` 一起转发）
- 修复平台名硬编码 `llbot` 导致更换适配器后无法推送的问题
- 修复机器人重启后 `/回复` 提示「找不到联系记录」的问题（会话现已持久化）
- 修复非数字用户 ID（Telegram、飞书等）在 `int(sender_id)` 处抛异常的问题
- 修复 @ 失败时整条回复失败的问题，现自动降级为纯文本重发
- 修复管理员回复时未校验发送者身份、任何人输入 `/回复` 都能触发的问题
- 修复同一用户在不同群 / 私聊的会话互相覆盖的问题，现按 UMO 分别建单
- 修复缺少异常兜底导致单条消息发送失败即中断整个处理流程的问题

### ⚙️ Configuration（配置）

- 新增 `_conf_schema.json`，全部配置项可在 WebUI 中修改：
  `owner_ids`、`owner_umos`、`allow_global_admin`、`enable_at`、`max_content_length`、
  `rate_limit_count`、`rate_limit_window`、`ticket_ttl_days`、`forward_media_links`、
  `list_page_size`、`history_limit`

### ♻️ Refactor（重构）

- 拆分 `core/` 模块：`config` / `models` / `parsing` / `ratelimit` / `store` / `messages`
- 移除已废弃的 `@register` 装饰器，插件元数据统一由 `metadata.yaml` 提供
- 移除 `from astrbot.api.all import *` 通配导入，改为显式导入
- 统一使用 `astrbot.api.logger`，不再使用标准库 logging
- 数据目录改用 `StarTools.get_data_dir()`，符合 AstrBot 持久化规范
- 使用 `ruff` 格式化，行宽 100，类型注解补全

### 🧪 Tests（测试）

- 新增 42 个 pytest 用例，覆盖工单存储、指令解析、限流、配置收敛与端到端流程
- 测试自带 AstrBot 最小桩，无需安装 AstrBot 即可运行
- 新增 GitHub Actions CI：`ruff check` + `ruff format --check` + `pytest`

### ⚠️ 升级说明

- 指令向后兼容：`/联系主人 内容`、`/回复 <QQ号> 内容` 仍然可用
- 主人 ID 默认值保持不变，可在 WebUI 配置中修改
- 旧版本的内存会话不会迁移（原本重启即丢失），升级后首条留言会创建新工单
- 安装后建议管理员私聊机器人发送一次 `/工单`，让插件记录管理员会话
- 最低支持 AstrBot `4.0.0`

## 历史版本

- v7.10.0（2026/03/31）：最后一个个位数版本，单文件实现，仅支持内存会话与写死的主人 ID
