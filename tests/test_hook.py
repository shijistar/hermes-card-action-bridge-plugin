from __future__ import annotations

from card_action_bridge import bootstrap
from support import FakeContext, FakeSource

CONFIG = """
[plugin]
enabled = true

[security]
chat_types = ["dm"]
empty_allowlist = "allow"

[security.card_age]
max_age_seconds = 0

[[actions]]
id = "a"
ack = "ok"
prompt = "run the check"
"""


def make(tmp_path, text=CONFIG):
    ctx = FakeContext()
    (tmp_path / "config.toml").write_text(text, encoding="utf-8")
    bootstrap.PLUGIN_DIR = tmp_path
    bootstrap.register(ctx)
    return ctx


def lang_of(ctx, session_id="s1"):
    entry = ctx.state.data.get("langs", {}).get(f"lang:session:{session_id}") or {}
    return entry.get("lang")


def test_registers_command_and_hook(tmp_path):
    ctx = make(tmp_path)
    assert "card" in ctx.commands
    assert "pre_llm_call" in ctx.hooks


def test_hook_still_registers_when_the_command_is_refused(tmp_path, caplog):
    ctx = FakeContext()
    ctx.register_command = lambda *a, **k: None  # host refuses a shadowed name
    (tmp_path / "config.toml").write_text(CONFIG, encoding="utf-8")
    bootstrap.PLUGIN_DIR = tmp_path
    with caplog.at_level("WARNING"):
        bootstrap.register(ctx)
    assert "pre_llm_call" in ctx.hooks
    assert "card" not in ctx.commands
    assert any("refused to register /card" in record.message for record in caplog.records)


def test_sampler_records_language(tmp_path):
    ctx = make(tmp_path)
    ctx.hooks["pre_llm_call"](user_message="幫我看一下這個檔案", platform="feishu",
                              parent_session_id="", session_id="s1")
    assert lang_of(ctx) == "zh-TW"


def test_sampler_ignores_other_platforms_and_subagents(tmp_path):
    ctx = make(tmp_path)
    hook = ctx.hooks["pre_llm_call"]
    hook(user_message="hello there", platform="cli", session_id="s1")
    hook(user_message="hello there", platform="feishu", parent_session_id="p1", session_id="s1")
    assert "langs" not in ctx.state.data


def test_sampler_handles_multimodal_parts(tmp_path):
    ctx = make(tmp_path)
    ctx.hooks["pre_llm_call"](
        user_message=[{"type": "text", "text": "幫我看一下這個檔案"}, {"type": "image", "url": "x"}],
        platform="feishu", parent_session_id="", session_id="s1")
    assert lang_of(ctx) == "zh-TW"


def test_plain_chinese_seeds_simplified(tmp_path):
    ctx = make(tmp_path)
    ctx.hooks["pre_llm_call"](user_message="我看过程中这个文件有修改记录，都改了什么？", platform="feishu",
                              parent_session_id="", session_id="s1")
    assert lang_of(ctx) == "zh-CN"


def test_plain_chinese_does_not_overwrite_remembered_traditional(tmp_path):
    ctx = make(tmp_path)
    hook = ctx.hooks["pre_llm_call"]
    hook(user_message="幫我看一下這個檔案", platform="feishu", parent_session_id="", session_id="s1")
    hook(user_message="你好，收到", platform="feishu", parent_session_id="", session_id="s1")
    assert lang_of(ctx) == "zh-TW"


def test_sampler_skips_the_plugins_own_injected_prompt(tmp_path):
    """The English prompt we inject must not flip the session back to en."""
    ctx = make(tmp_path)
    hook = ctx.hooks["pre_llm_call"]
    handler = ctx.commands["card"]
    hook(user_message="幫我看一下這個檔案", platform="feishu", parent_session_id="", session_id="s1")
    handler("button {\"a\": \"a\"}", source=FakeSource(chat_type="p2p"), session_id="s1")
    assert ctx.injected == ["run the check"]
    hook(user_message="run the check", platform="feishu", parent_session_id="", session_id="s1")
    assert lang_of(ctx) == "zh-TW"
