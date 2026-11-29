from __future__ import annotations

from datetime import datetime, timezone

from card_action_bridge.config import Security
from card_action_bridge.policy import check_age, check_allowlist, in_window


def _sec(**kwargs) -> Security:
    defaults = dict(chat_types=("dm", "group"), empty_allowlist="allow")
    defaults.update(kwargs)
    return Security(**defaults)


def test_chat_type_gate():
    assert check_allowlist(_sec(chat_types=("dm",)), "oc_1", "group", ["u"]) == "bridge.denied"
    assert check_allowlist(_sec(chat_types=("dm",)), "oc_1", "dm", ["u"]) is None


def test_deny_lists_win():
    sec = _sec(chat_ids=("oc_1",), deny_chat_ids=("oc_1",))
    assert check_allowlist(sec, "oc_1", "dm", ["u"]) == "bridge.denied"
    sec = _sec(user_ids=("u",), deny_user_ids=("u",))
    assert check_allowlist(sec, "oc_1", "dm", ["u"]) == "bridge.denied"


def test_allow_lists():
    sec = _sec(chat_ids=("oc_1",))
    assert check_allowlist(sec, "oc_2", "dm", ["u"]) == "bridge.denied"
    assert check_allowlist(sec, "oc_1", "dm", ["u"]) is None
    sec = _sec(user_ids=("on_2",))
    assert check_allowlist(sec, "oc_1", "dm", ["d8ccd3g8", "on_2"]) is None
    assert check_allowlist(sec, "oc_1", "dm", ["d8ccd3g8"]) == "bridge.denied"


def test_empty_allowlist_modes():
    assert check_allowlist(_sec(empty_allowlist="refuse"), "oc_1", "dm", ["u"]) == "bridge.denied"
    assert check_allowlist(_sec(empty_allowlist="allow"), "oc_1", "dm", ["u"]) is None


def test_empty_timezone_means_host_local_time():
    utc = datetime.fromtimestamp(1_800_000_000.0, tz=timezone.utc)
    local = utc.astimezone()
    window = f"{local:%H:%M}-{local:%H:%M}"
    assert in_window(window, "", utc) is True


def test_unknown_timezone_falls_back_to_host_local_time():
    utc = datetime.fromtimestamp(1_800_000_000.0, tz=timezone.utc)
    local = utc.astimezone()
    window = f"{local:%H:%M}-{local:%H:%M}"
    assert in_window(window, "Not/AZone", utc) is True


def test_non_finite_timestamp_is_refused():
    security = _sec(ts_key="ts", max_age_seconds=60)
    assert check_age(security, {"ts": "NaN"}, 1_800_000_000.0) == "bridge.card_no_ts"
    assert check_age(security, {"ts": "inf"}, 1_800_000_000.0) == "bridge.card_no_ts"


def test_window_outside_daytime():
    now = datetime(2026, 1, 1, 3, 0, tzinfo=timezone.utc)  # 11:00 in Shanghai
    assert in_window("09:00-18:00", "Asia/Shanghai", now) is True
    assert in_window("12:00-18:00", "Asia/Shanghai", now) is False


def test_window_crosses_midnight():
    late = datetime(2026, 1, 1, 15, 0, tzinfo=timezone.utc)  # 23:00 Shanghai
    early = datetime(2026, 1, 1, 17, 30, tzinfo=timezone.utc)  # 01:30 Shanghai
    noon = datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc)  # 12:00 Shanghai
    assert in_window("22:00-02:00", "Asia/Shanghai", late) is True
    assert in_window("22:00-02:00", "Asia/Shanghai", early) is True
    assert in_window("22:00-02:00", "Asia/Shanghai", noon) is False


def test_window_empty_or_broken_means_always():
    now = datetime(2026, 1, 1, 3, 0, tzinfo=timezone.utc)
    assert in_window("", "", now) is True
    assert in_window("not-a-window", "", now) is False


def test_card_age_checks():
    sec = _sec(max_age_seconds=600, ts_key="ts")
    now = 1_000_000.0
    assert check_age(sec, {"ts": now - 10}, now) is None
    assert check_age(sec, {"ts": now - 700}, now) == "bridge.card_expired"
    assert check_age(sec, {}, now) == "bridge.card_no_ts"
    assert check_age(sec, {"ts": "abc"}, now) == "bridge.card_no_ts"
    assert check_age(sec, {"ts": now + 3600}, now) == "bridge.card_expired"


def test_card_age_disabled_paths():
    now = 1_000_000.0
    assert check_age(_sec(max_age_seconds=0), {}, now) is None
    assert check_age(_sec(max_age_seconds=600, ts_key=""), {}, now) is None
