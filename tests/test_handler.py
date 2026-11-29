from __future__ import annotations

from card_action_bridge.config import ConfigStore
from card_action_bridge.handler import Handler, parse_args
from card_action_bridge.memory import InjectionFingerprints, LanguageMemory
from support import FakeContext, FakeSource

TEMPLATE = """
[plugin]
enabled = {enabled}
language = "auto"
max_per_hour = {rate}
value_key = "soul_watch_action"

[security]
chat_types = [{chat_types}]
empty_allowlist = "allow"

[security.schedule]
allow_hours = {hours}
outside_hours = "{outside}"

[security.card_age]
max_age_seconds = {max_age}
ts_key = "{ts_key}"

[[actions]]
id = "check-now"
ack = {{ en = "Working on it...", "zh-CN" = "正在处理…" }}
prompt = {{ en = "run the check", "zh-CN" = "执行检查" }}
dedupe_seconds = 600
"""


FIXED_NOW = 1_800_000_000.0  # a stable instant: no test may depend on the wall clock


def _window_hours(start_offset: float, end_offset: float) -> str:
    """A ``HH:MM-HH:MM`` window relative to the fixed clock, in host-local time."""
    from datetime import datetime, timedelta

    base = datetime.fromtimestamp(FIXED_NOW).astimezone()
    start = (base + timedelta(hours=start_offset)).strftime("%H:%M")
    end = (base + timedelta(hours=end_offset)).strftime("%H:%M")
    return f'"{start}-{end}"'


def build(tmp_path, *, now=FIXED_NOW, **kwargs):
    values = dict(enabled="true", rate="20", chat_types='"dm", "group"', max_age="0", ts_key="ts",
                  hours='""', outside="reject")
    values.update(kwargs)
    path = tmp_path / "config.toml"
    path.write_text(TEMPLATE.format(**values), encoding="utf-8")
    ctx = FakeContext(inject_ok=kwargs.pop("inject_ok", True) if "inject_ok" in kwargs else True)
    store = ConfigStore(str(path))
    memory = LanguageMemory(ctx.state)
    handler = Handler(ctx, store, memory, InjectionFingerprints(), clock=lambda: now)
    return handler, ctx, memory


def click(handler, payload='{"soul_watch_action": "check-now"}', source=None, session_id="s1"):
    handler(f"button {payload}", source=source or FakeSource(), session_id=session_id)


def test_happy_path_replies_and_injects(tmp_path):
    handler, ctx, _ = build(tmp_path)
    click(handler)
    assert ctx.injected == ["run the check"]
    assert ctx.replies == ["Working on it..."]


def test_chinese_session_uses_chinese_text(tmp_path):
    handler, ctx, memory = build(tmp_path)
    memory.observe("s1", "zh-CN")
    click(handler)
    assert ctx.injected == ["执行检查"]
    assert ctx.replies == ["正在处理…"]


def test_first_click_seeds_language_from_the_button_label(tmp_path):
    handler, ctx, _ = build(tmp_path)
    click(handler, payload='{"soul_watch_action": "check-now", "text": "是，现在检查"}')
    assert ctx.replies == ["正在处理…"]
    assert ctx.injected == ["执行检查"]


def test_button_label_does_not_override_remembered_language(tmp_path):
    handler, ctx, memory = build(tmp_path)
    memory.observe("s1", "en")
    click(handler, payload='{"soul_watch_action": "check-now", "text": "是，现在检查"}')
    assert ctx.replies == ["Working on it..."]


def test_click_without_label_does_not_pin_english(tmp_path):
    handler, ctx, memory = build(tmp_path)
    click(handler, payload='{"soul_watch_action": "check-now"}')
    assert memory.get("s1") is None  # an empty label must never seed "en"


def test_unknown_action_never_writes_language_memory(tmp_path):
    handler, ctx, memory = build(tmp_path)
    click(handler, '{"soul_watch_action": "other", "text": "是，现在检查"}')
    assert memory.get("s1") is None
    assert ctx.replies == []


def test_disabled_plugin_replies_and_does_not_inject(tmp_path):
    handler, ctx, _ = build(tmp_path, enabled="false")
    click(handler)
    assert ctx.injected == []
    assert ctx.replies and "not enabled" in ctx.replies[0]


def test_missing_actions_replies_not_configured(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[plugin]\nenabled = true\n', encoding="utf-8")
    ctx = FakeContext()
    handler = Handler(ctx, ConfigStore(str(path)), LanguageMemory(ctx.state), InjectionFingerprints())
    click(handler)
    assert ctx.replies and "not configured" in ctx.replies[0]


def test_unknown_action_is_silent(tmp_path):
    handler, ctx, _ = build(tmp_path)
    click(handler, '{"soul_watch_action": "other"}')
    assert ctx.replies == [] and ctx.injected == []


def test_chat_type_denied(tmp_path):
    handler, ctx, _ = build(tmp_path, chat_types='"dm"')
    click(handler, source=FakeSource(chat_type="group"))
    assert ctx.replies and "not allowed" in ctx.replies[0]
    assert ctx.injected == []


def test_second_click_is_deduped(tmp_path):
    handler, ctx, _ = build(tmp_path)
    click(handler)
    click(handler)
    assert ctx.replies[-1].startswith("Already handling")
    assert len(ctx.injected) == 1


def test_injection_failure_releases_slot(tmp_path):
    handler, ctx, _ = build(tmp_path)
    ctx.inject_ok = False
    click(handler)
    assert "Could not start a turn" in ctx.replies[-1]
    ctx.inject_ok = True
    click(handler)
    assert len(ctx.injected) == 2  # slot was released, second click went through


def test_rate_limit(tmp_path):
    handler, ctx, _ = build(tmp_path, rate="1")
    click(handler)
    click(handler, payload='{"soul_watch_action": "check-now", "x": "1"}')
    assert any("Too many triggers" in text for text in ctx.replies)


def test_outside_hours_silent_stays_quiet(tmp_path):
    handler, ctx, _ = build(tmp_path, hours=_window_hours(2, 3), outside="silent")
    click(handler)
    assert ctx.replies == [] and ctx.injected == []


def test_outside_hours_reject_replies(tmp_path):
    handler, ctx, _ = build(tmp_path, hours=_window_hours(2, 3), outside="reject")
    click(handler)
    assert ctx.replies and "time window" in ctx.replies[0]


def test_env_override_wins(tmp_path, monkeypatch):
    handler, ctx, memory = build(tmp_path)
    memory.observe("s1", "zh-CN")
    monkeypatch.setenv("CARD_ACTION_BRIDGE_LANGUAGE", "zh-TW")
    click(handler)
    # zh-TW has no entry in this fixture, so it falls back to zh-CN before en.
    assert ctx.injected == ["执行检查"] and ctx.replies == ["正在处理…"]


def test_card_age_expired_and_missing(tmp_path):
    handler, ctx, _ = build(tmp_path, max_age="600")
    click(handler, '{"soul_watch_action": "check-now", "ts": 1}')
    assert any("expired" in text for text in ctx.replies)
    handler2, ctx2, _ = build(tmp_path, max_age="600")
    click(handler2, '{"soul_watch_action": "check-now"}')
    assert any("no timestamp" in text for text in ctx2.replies)


def test_parse_args_variants():
    assert parse_args("button") == ("button", {})
    assert parse_args('button {"a": 1}') == ("button", {"a": 1})
    assert parse_args("button not-json") is None
    assert parse_args("button [1,2]") is None
    assert parse_args("") is None
