from __future__ import annotations

from card_action_bridge import langdetect


def test_english():
    assert langdetect.classify("please run the check now") == "en"
    assert langdetect.classify("") == "en"


def test_simplified():
    assert langdetect.classify("帮我看一下这个文件") is None  # Chinese, no variant evidence


def test_traditional():
    assert langdetect.classify("幫我看一下這個檔案") == "zh-TW"


def test_cantonese_strong_char():
    assert langdetect.classify("我哋今日去睇下") == "zh-HK"
    assert langdetect.classify("唔好意思") == "zh-HK"


def test_cantonese_weak_needs_two():
    assert langdetect.classify("冇问题") is None or langdetect.classify("冇问题") == "zh-CN"
    assert langdetect.classify("冇問題，睇下") == "zh-HK"


def test_ambiguous_returns_none():
    assert langdetect.classify("你好，收到") is None


def test_tables_loaded():
    traditional, strong, weak = langdetect._tables()
    assert "這" in traditional and "国" not in traditional
    assert "唔" in strong and "冇" in weak
