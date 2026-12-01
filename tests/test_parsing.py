"""纯函数测试：指令解析、消息摘要、截断。"""

from __future__ import annotations

from astrbot_plugin_master.core.parsing import (
    parse_reply_payload,
    sanitize_text,
    strip_command,
    summarize_components,
    truncate,
)

CONTACT = ("联系主人", "联系管理员", "留言", "contact")


class FakeComponent:
    def __init__(self, type_, **kwargs):
        self.type = type_
        for key, value in kwargs.items():
            setattr(self, key, value)


def test_strip_command_basic():
    assert strip_command("/联系主人 你好呀", CONTACT) == "你好呀"
    assert strip_command("联系主人 你好呀", CONTACT) == "你好呀"
    assert strip_command("／留言 全角斜杠", CONTACT) == "全角斜杠"


def test_strip_command_without_payload():
    assert strip_command("/联系主人", CONTACT) == ""
    assert strip_command("", CONTACT) == ""
    assert strip_command(None, CONTACT) == ""


def test_strip_command_keeps_multiline():
    assert strip_command("/留言 第一行\n第二行", CONTACT) == "第一行\n第二行"


def test_strip_command_does_not_match_prefix_of_word():
    """「回复我」不应被当成「回复」指令。"""
    assert strip_command("回复我一下", ("回复",)) == "回复我一下"


def test_parse_reply_payload():
    assert parse_reply_payload("/回复 A1B2C3 收到，我看看", ("回复",)) == (
        "A1B2C3",
        "收到，我看看",
    )
    assert parse_reply_payload("/reply 10086 多行\n内容", ("回复", "reply")) == (
        "10086",
        "多行\n内容",
    )


def test_parse_reply_payload_invalid():
    assert parse_reply_payload("/回复", ("回复",)) is None
    assert parse_reply_payload("/回复 A1B2C3", ("回复",)) is None
    assert parse_reply_payload("", ("回复",)) is None


def test_summarize_components():
    components = [
        FakeComponent("Plain", text="看这个"),
        FakeComponent("Image", url="https://example.com/a.png"),
        FakeComponent("Record"),
        FakeComponent("File", name="log.txt"),
        FakeComponent("At", qq="123"),
        FakeComponent("Reply"),
    ]
    summary = summarize_components(components)
    assert "[图片]" in summary
    assert "https://example.com/a.png" in summary
    assert "[语音]" in summary
    assert "[文件: log.txt]" in summary
    assert "[表情]" not in summary
    assert "At" not in summary


def test_summarize_components_without_links():
    summary = summarize_components(
        [FakeComponent("Image", url="https://x/y.png")], with_links=False
    )
    assert summary == "[图片]"


def test_summarize_components_empty():
    assert summarize_components([]) == ""
    assert summarize_components(None) == ""


def test_truncate():
    assert truncate("abc", 10) == "abc"
    assert truncate("abcdef", 5) == "abcd…"
    assert truncate("abc", 0) == "abc"


def test_sanitize_text_removes_control_chars():
    assert sanitize_text("你好\x00\x07世界") == "你好世界"
    assert sanitize_text(None) == ""
    assert sanitize_text("  ") == ""


def test_sanitize_text_normalizes_newlines():
    assert sanitize_text("a\r\nb\rc") == "a\nb\nc"


def test_sanitize_text_compresses_blank_lines():
    assert sanitize_text("a\n\n\n\nb") == "a\n\nb"
    assert sanitize_text("a\n\n\nb", max_blank_lines=1) == "a\nb"
