"""联系管理员插件的核心实现。

模块划分：

- :mod:`core.config`    配置读取与校验
- :mod:`core.models`    数据模型
- :mod:`core.parsing`   纯函数：指令解析、消息摘要、文本截断
- :mod:`core.ratelimit` 滑动窗口限流
- :mod:`core.store`     SQLite 工单持久化
- :mod:`core.messages`  文案模板

除 :mod:`core.store` 依赖标准库 sqlite3 外，其余模块均不依赖 AstrBot 运行时，
可以直接在单元测试中导入。
"""
