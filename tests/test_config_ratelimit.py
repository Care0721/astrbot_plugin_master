"""限流与配置测试。"""

from __future__ import annotations

from astrbot_plugin_master.core.config import PluginConfig
from astrbot_plugin_master.core.ratelimit import SlidingWindowLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_limiter_allows_within_limit():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(2, 10, clock=clock)
    assert limiter.allow("u1")[0] is True
    assert limiter.allow("u1")[0] is True
    allowed, retry_after = limiter.allow("u1")
    assert allowed is False
    assert 9.9 <= retry_after <= 10.0


def test_limiter_window_slides():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(1, 10, clock=clock)
    assert limiter.allow("u1")[0] is True
    clock.now = 10.5
    assert limiter.allow("u1")[0] is True


def test_limiter_isolated_per_key():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(1, 10, clock=clock)
    assert limiter.allow("u1")[0] is True
    assert limiter.allow("u2")[0] is True


def test_limiter_disabled():
    limiter = SlidingWindowLimiter(0, 10)
    for _ in range(100):
        assert limiter.allow("u1")[0] is True


def test_limiter_reset_and_cleanup():
    clock = FakeClock()
    limiter = SlidingWindowLimiter(1, 10, clock=clock)
    limiter.allow("u1")
    limiter.reset("u1")
    assert limiter.allow("u1")[0] is True

    clock.now = 10_000
    limiter.cleanup(max_idle=3600)
    assert limiter._hits == {}


def test_config_defaults():
    cfg = PluginConfig.from_mapping(None)
    assert cfg.owner_ids == ["3524815759"]
    assert cfg.enable_at is True
    assert cfg.rate_limit_count == 5
    assert cfg.rate_limit_window == 60


def test_config_coercion():
    cfg = PluginConfig.from_mapping(
        {
            "owner_ids": "123, 456 789",
            "owner_umos": ["a:b:c"],
            "enable_at": "false",
            "allow_global_admin": "否",
            "max_content_length": "99999",
            "rate_limit_count": -3,
            "rate_limit_window": "abc",
        }
    )
    assert cfg.owner_ids == ["123", "456", "789"]
    assert cfg.owner_umos == ["a:b:c"]
    assert cfg.enable_at is False
    assert cfg.allow_global_admin is False
    assert cfg.max_content_length == 5000
    assert cfg.rate_limit_count == 0
    assert cfg.rate_limit_window == 60


def test_config_owner_id_set():
    cfg = PluginConfig.from_mapping({"owner_ids": [123, 456]})
    assert cfg.owner_id_set == {"123", "456"}
