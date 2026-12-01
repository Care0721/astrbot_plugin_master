# ChangeLog

本文件记录 astrbot_plugin_master 的所有版本变更，格式参考 AstrBot 插件社区惯例：
`# 日期 版本号` + 分类小节。版本号遵循语义化版本（SemVer）。

# 2026/12/01 v8.2.0

## 🎨 平台排版自适应 + 稳定性加固

回复模板不再「一套文案走天下」：新增 `FormatProfile` 描述平台排版能力，
QQ 官方机器人走 Markdown（加粗 + 引用），OneBot / Telegram 保持纯文本，
并按平台收紧单条消息长度。

### ✨ New Features（新功能）

- 新增 `FormatProfile` 排版档案：`PLAIN_PROFILE`（纯文本）与 `MARKDOWN_PROFILE`（Markdown）
- QQ 官方机器人：留言卡片使用 **加粗标题** 与 `> 引用` 展示用户内容，单条上限 900 字
- OneBot / Telegram：保持纯文本 + 分隔线，单条上限 1500 字，避免 Markdown 符号外露
- 所有文案统一由 `core/messages.py` 生成，新增 `help_text()`，指令帮助不再散落在 `main.py`
- `content_limit()` 取「用户配置」与「平台建议」的较小值，防止超长消息被平台拒绝

### 🛡️ Hardening（加固）

- SQLite 开启 `busy_timeout=5000`，并发写入不再直接抛 `database is locked`
- 新增部分唯一索引 `idx_tickets_open_unique`，同一用户同一会话只允许一张处理中工单；
  启动时自动关闭历史重复工单，插入冲突时回滚并复用已有工单
- 主动发送失败自动重试一次，仍失败才向管理员报错
- 用户输入统一 `sanitize_text()`：清除控制字符、统一换行、压缩连续空行
- 限流维度改为「会话 + 用户」，同一用户在不同群 / 私聊互不影响
- 主人会话增加 30 天有效期，换号或长期不用不会被继续推送
- 清理任务会先关闭长期无活动的处理中工单，再删除过期已关闭工单，避免僵尸工单堆积
- 主人回复已关闭工单不再把工单重新拉回待处理列表（`add_message(reopen=False)`）

### 🐛 Bug Fixes（修复）

- 修复回复超长内容时按配置截断、可能超出平台上限的问题
- 修复关闭工单后管理员回复导致工单状态被重置的问题
- 修复旧版本并发建单遗留的重复工单不会被清理的问题

### 🧪 Tests（测试）

- 新增 17 个用例：排版档案选择、Markdown / 纯文本文案、长度上限、
  输入清洗、唯一索引迁移、`reopen=False`、过期主人会话、按会话限流
- 用例总数 78 个

# 2026/12/01 v8.1.0

## 🔌 平台兼容：OneBot v11 与 QQ 官方机器人

新增平台能力适配层，把 OneBot 与 QQ 官方机器人的差异（@ 支持、用户标识、主动消息窗口）
收敛成 `core/platforms.py`，主流程不再散落平台名判断。

### ✨ New Features（新功能）

- 新增插件图标 `logo.png`（256×256）
- `owner_ids` 默认改为空：留空时自动使用 AstrBot 全局管理员（`admins_id`），
  无需在插件里重复维护一份管理员 ID；填写时以插件配置为准
- 新增 `core/platforms.py`：统一判断平台能力，覆盖 `aiocqhttp`、`onebot`、`napcat`、
  `lagrange`、`qq_official`、`qq_official_webhook` 等平台名
- QQ 官方机器人：自动跳过 At 组件（官方 API 不支持），回复改发纯文本，不再因 @ 失败报错
- QQ 官方群聊：检测 5 分钟被动消息窗口，超时回复时明确提示管理员「用户未必能收到」
- QQ 官方群聊新留言：推送文案附带窗口提醒，引导管理员尽快回复
- QQ 官方主动消息失败时，错误提示中补充配额与窗口限制说明
- `/留言帮助` 对所有人展示「平台 / 你的 ID / 当前会话」，解决 QQ 官方 openid
  无法事先获知、难以配置 `owner_ids` 的问题
- 平台实例自定义 ID 适配：主人会话回退改为读取 `unified_msg_origin` 第一段，
  而非适配器类型名，OneBot 多实例 / QQ 官方自定义 ID 均可用

### 🐛 Bug Fixes（修复）

- 修复平台名判断写死 `aiocqhttp` 导致 OneBot 分支（NapCat、Lagrange）不发 @ 的问题
- 修复 QQ 官方 openid 非数字时被 `_supports_at` 误判、构造 At 抛异常的问题
- 修复 QQ 官方群聊超出被动窗口后静默失败、管理员误以为已送达的问题
- 修复平台实例 ID 与适配器名不一致时，主人会话推导错误的问题

### ⚙️ Configuration（配置）

- `owner_ids` 默认值由 `["3524815759"]` 改为 `[]`，留空时继承 AstrBot 全局管理员
- `owner_ids` 配置说明补充 OneBot（QQ 号）与 QQ 官方（openid）的填写差异
- `/留言帮助` 增加「身份来源」提示，便于确认当前使用的是插件配置还是全局管理员

### 🧪 Tests（测试）

- 新增 19 个用例：平台能力判断、OneBot 自定义实例 ID、QQ 官方私聊/群聊流程、
  被动窗口提醒、帮助信息身份展示、全局管理员回退
- 用例总数 61 个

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
