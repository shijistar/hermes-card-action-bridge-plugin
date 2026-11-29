from __future__ import annotations

from card_action_bridge import i18n

KEYS = {
    "bridge.disabled", "bridge.not_configured", "bridge.denied", "bridge.rate_limited",
    "bridge.outside_hours", "bridge.card_expired", "bridge.card_no_ts", "bridge.in_progress",
    "bridge.inject_failed", "bridge.error",
}


def test_every_locale_has_every_key():
    for lang in ("en", "zh-CN", "zh-TW", "zh-HK"):
        assert set(i18n.catalog(lang)) == KEYS, lang


def test_fallback_chain():
    assert i18n.t("bridge.denied", "zh-HK") == i18n.catalog("zh-HK")["bridge.denied"]
    assert i18n.t("bridge.denied", "zh-TW") == i18n.catalog("zh-TW")["bridge.denied"]
    assert i18n.t("bridge.denied", "fr") == i18n.catalog("en")["bridge.denied"]


def test_missing_key_falls_back_to_key(caplog):
    with caplog.at_level("WARNING"):
        assert i18n.t("bridge.no_such_key", "en") == "bridge.no_such_key"
    assert any("missing locale key" in record.message for record in caplog.records)


def test_resolve_text_literal():
    assert i18n.resolve_text("hello", "zh-CN") == "hello"
    assert i18n.resolve_text("", "zh-CN") == ""


def test_resolve_text_table():
    table = {"en": "hello", "zh-CN": "你好", "zh-TW": "你好"}
    assert i18n.resolve_text(table, "zh-CN") == "你好"
    assert i18n.resolve_text(table, "zh-TW") == "你好"
    assert i18n.resolve_text(table, "zh-HK") == "你好"  # via zh-TW
    assert i18n.resolve_text({"en": "hello"}, "zh-HK") == "hello"


def test_resolve_text_table_without_chain_uses_first(caplog):
    with caplog.at_level("WARNING"):
        assert i18n.resolve_text({"zh-CN": "只有中文"}, "en") == "只有中文"
    assert any("no language in the fallback chain" in record.message for record in caplog.records)
