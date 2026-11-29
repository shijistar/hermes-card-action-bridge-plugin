from __future__ import annotations

import pytest

from card_action_bridge import config as cfg

GOOD = """
[plugin]
enabled = true
language = "auto"
max_per_hour = 5
value_key = "soul_watch_action"

[security]
chat_ids = ["oc_x"]
user_ids = ["u1", "on_2"]
chat_types = ["dm", "group"]
empty_allowlist = "allow"

[security.schedule]
allow_hours = "22:00-02:00"
timezone = "Asia/Shanghai"
outside_hours = "silent"

[security.card_age]
max_age_seconds = 60
ts_key = "ts"

[[actions]]
id = "check-now"
ack = { en = "ok", "zh-CN" = "好" }
prompt = "run"
"""


def test_parse_good_config():
    import tomllib

    parsed = cfg.parse(tomllib.loads(GOOD))
    assert parsed.ok, parsed.problems
    assert parsed.enabled is True
    assert parsed.value_key == "soul_watch_action"
    assert parsed.security.allow_hours == "22:00-02:00"
    assert parsed.security.outside_hours == "silent"
    assert parsed.actions[0].id == "check-now"
    assert parsed.actions[0].ack["zh-CN"] == "好"
    assert parsed.actions[0].prompt == "run"
    assert parsed.action("check-now") is not None


def test_no_actions_is_a_problem():
    parsed = cfg.parse({"plugin": {"enabled": True}})
    assert not parsed.ok
    assert any("actions" in item for item in parsed.problems)


def test_good_allow_hours_accepted():
    parsed = cfg.parse({"actions": [{"id": "a", "ack": "x"}],
                        "security": {"schedule": {"allow_hours": "09:00-12:00, 22:00-02:00",
                                                  "timezone": "Asia/Shanghai"}}})
    assert parsed.ok, parsed.problems


def test_blank_allowlist_entry_is_reported_not_dropped():
    parsed = cfg.parse({"actions": [{"id": "a", "ack": "x"}],
                        "security": {"user_ids": [" ", "ou_1"]}})
    assert any("blank entry" in item for item in parsed.problems)
    assert parsed.security.user_ids == ("ou_1",)


def test_all_empty_language_table_is_rejected(caplog):
    with caplog.at_level("ERROR"):
        parsed = cfg.parse({"actions": [{"id": "a", "ack": {"en": "  "}}, {"id": "b", "ack": "x"}]})
    assert [action.id for action in parsed.actions] == ["b"]


def test_false_valued_plugin_and_actions_are_reported():
    parsed = cfg.parse({"plugin": False, "actions": False})
    assert any("plugin: must be a table" in item for item in parsed.problems)
    assert any("actions: must be an array of tables" in item for item in parsed.problems)


def test_false_valued_section_is_reported():
    parsed = cfg.parse({"actions": [{"id": "a", "ack": "x"}], "security": False})
    assert any("security: must be a table" in item for item in parsed.problems)


def test_duplicate_id_rejected():
    parsed = cfg.parse({"actions": [{"id": "a", "ack": "x"}, {"id": "a", "ack": "y"}]})
    assert any("duplicate" in item for item in parsed.problems)


def test_bad_text_type_drops_only_that_action(caplog):
    with caplog.at_level("ERROR"):
        parsed = cfg.parse({"actions": [{"id": "a", "ack": 3}, {"id": "b", "ack": "fine"}]})
    assert parsed.ok, parsed.problems
    assert [action.id for action in parsed.actions] == ["b"]
    assert any("string or a table" in record.message for record in caplog.records)


def test_unknown_language_key_drops_only_that_action(caplog):
    with caplog.at_level("ERROR"):
        parsed = cfg.parse({"actions": [{"id": "a", "ack": {"fr": "bonjour"}}, {"id": "b", "ack": "x"}]})
    assert [action.id for action in parsed.actions] == ["b"]
    assert any("unknown language" in record.message for record in caplog.records)


def test_empty_ack_and_prompt_drops_only_that_action(caplog):
    with caplog.at_level("ERROR"):
        parsed = cfg.parse({"actions": [{"id": "a"}, {"id": "b", "ack": "x"}]})
    assert [action.id for action in parsed.actions] == ["b"]
    assert any("both empty" in record.message for record in caplog.records)


def test_all_actions_rejected_is_a_global_problem():
    parsed = cfg.parse({"actions": [{"id": "a"}]})
    assert not parsed.ok
    assert any("every [[actions]] entry was rejected" in item for item in parsed.problems)


def test_bad_allow_hours_and_timezone():
    parsed = cfg.parse({"actions": [{"id": "a", "ack": "x"}],
                        "security": {"schedule": {"allow_hours": "0900-1800", "timezone": "Asia/Shanghaih"}}})
    assert any("cannot parse" in item for item in parsed.problems)
    assert any("unknown timezone" in item for item in parsed.problems)


def test_invalid_language_and_enums():
    parsed = cfg.parse({"plugin": {"language": "fr"}, "actions": [{"id": "a", "ack": "x"}],
                        "security": {"empty_allowlist": "maybe", "chat_types": ["room"],
                                     "schedule": {"outside_hours": "noise"}}})
    text = " ".join(parsed.problems)
    assert "plugin.language" in text
    assert "empty_allowlist" in text
    assert "chat_types" in text
    assert "outside_hours" in text


def test_unknown_key_warns(caplog):
    with caplog.at_level("WARNING"):
        cfg.parse({"plugin": {"enabled": True, "enabeld": True},
                   "actions": [{"id": "a", "ack": "x"}]})
    assert any("unknown key plugin.enabeld" in record.message for record in caplog.records)


def test_store_keeps_live_config_when_the_file_vanishes(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[plugin]\nenabled = true\n[[actions]]\nid = "a"\nack = "x"\n', encoding="utf-8")
    store = cfg.ConfigStore(str(path))
    first = store.get()
    assert first.ok
    path.unlink()  # atomic save in progress / NFS hiccup
    assert store.get() is first
    path.write_text('[plugin]\nenabled = false\n[[actions]]\nid = "a"\nack = "x"\n', encoding="utf-8")
    assert store.get().enabled is False


def test_store_hot_reload_and_keeps_last_good(tmp_path, caplog):
    path = tmp_path / "config.toml"
    path.write_text('[plugin]\nenabled = true\n[[actions]]\nid = "a"\nack = "hello"\n', encoding="utf-8")
    store = cfg.ConfigStore(str(path))
    first = store.get()
    assert first.ok and first.enabled

    path.write_text("this is not toml", encoding="utf-8")
    with caplog.at_level("ERROR"):
        second = store.get()
    assert second is first  # last good config stays live

    path.write_text('[plugin]\nenabled = false\n[[actions]]\nid = "a"\nack = "bye"\n', encoding="utf-8")
    third = store.get()
    assert third.enabled is False
