"""滑动窗口限流。

按用户维度统计最近 ``window`` 秒内的请求次数，超过阈值即拒绝，
并给出建议的重试等待时间，用于防止留言刷屏。
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable, Hashable


class SlidingWindowLimiter:
    """基于双端队列的滑动窗口限流器（进程内）。"""

    def __init__(
        self,
        limit: int,
        window: float,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        """初始化限流器。

        Args:
            limit: 窗口内允许的最大请求数，``<=0`` 表示不限流。
            window: 窗口长度（秒）。
            clock: 时间源，默认使用 :func:`time.monotonic`，便于测试注入。
        """
        self.limit = max(0, int(limit))
        self.window = max(0.001, float(window))
        self._clock = clock or time.monotonic
        self._hits: dict[Hashable, deque[float]] = defaultdict(deque)

    def allow(self, key: Hashable) -> tuple[bool, float]:
        """判断某个 key 是否允许本次请求。

        Args:
            key: 限流维度，通常是用户 ID。

        Returns:
            ``(是否允许, 建议等待秒数)``。允许时等待时间为 ``0``。
        """
        if self.limit <= 0:
            return True, 0.0

        now = self._clock()
        hits = self._hits[key]

        # 丢弃窗口外的历史记录
        while hits and now - hits[0] >= self.window:
            hits.popleft()

        if len(hits) < self.limit:
            hits.append(now)
            return True, 0.0

        retry_after = max(0.0, self.window - (now - hits[0]))
        return False, retry_after

    def reset(self, key: Hashable | None = None) -> None:
        """清空某个 key（或全部）的限流记录。"""
        if key is None:
            self._hits.clear()
        else:
            self._hits.pop(key, None)

    def cleanup(self, *, max_idle: float = 3600.0) -> None:
        """清理长时间未活跃的 key，避免内存无限增长。"""
        now = self._clock()
        for key in list(self._hits):
            hits = self._hits[key]
            if not hits or now - hits[-1] > max_idle:
                self._hits.pop(key, None)
