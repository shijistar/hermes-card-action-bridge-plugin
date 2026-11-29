from __future__ import annotations

from card_action_bridge.actions import DedupeStore, RateLimiter, action_value, candidate_ids


def test_action_value_with_key():
    payload = {"soul_watch_action": "check-now", "other": "x"}
    assert action_value(payload, "soul_watch_action") == "check-now"
    assert action_value(payload, "missing") is None


def test_action_value_without_key_uses_sorted_order():
    payload = {"b": "second", "a": "first"}
    assert action_value(payload, "") == "first"
    assert list(candidate_ids(payload, "")) == ["first", "second"]


def test_dedupe_claims_and_expires():
    clock = [100.0]
    store = DedupeStore(clock=lambda: clock[0])
    assert store.claim("oc", "a", 60) is not None
    assert store.claim("oc", "a", 60) is None
    clock[0] += 61
    assert store.claim("oc", "a", 60) is not None


def test_dedupe_window_longer_than_an_hour_is_honoured():
    clock = [0.0]
    store = DedupeStore(clock=lambda: clock[0])
    assert store.claim("oc", "a", 86400) is not None
    clock[0] += 3700
    assert store.claim("oc", "a", 86400) is None
    clock[0] += 86400
    assert store.claim("oc", "a", 86400) is not None


def test_dedupe_release_reopens_slot():
    store = DedupeStore(clock=lambda: 1.0)
    token = store.claim("oc", "a", 60)
    assert token is not None
    store.release("oc", "a", token)
    assert store.claim("oc", "a", 60) is not None


def test_release_from_a_stale_click_does_not_free_the_new_claim():
    clock = [0.0]
    store = DedupeStore(clock=lambda: clock[0])
    first = store.claim("oc", "a", 10)
    clock[0] = 11.0                       # first claim expired
    second = store.claim("oc", "a", 10)   # a newer click owns the slot now
    store.release("oc", "a", first)       # the old click fails and releases
    assert store.claim("oc", "a", 10) is None


def test_tokens_stay_unique_when_the_clock_repeats():
    clock = [100.0]
    store = DedupeStore(clock=lambda: clock[0])
    first = store.claim("oc", "a", 10)
    clock[0] = 111.0
    second = store.claim("oc", "a", 10)   # expires, then a new owner
    store.release("oc", "a", second)
    clock[0] = 100.0                      # the wall clock steps back (NTP)
    third = store.claim("oc", "a", 10)
    store.release("oc", "a", first)       # a stale click must not free the new slot
    assert store.claim("oc", "a", 10) is None


def test_dedupe_zero_window_never_blocks():
    store = DedupeStore(clock=lambda: 1.0)
    assert store.claim("oc", "a", 0) is not None
    assert store.claim("oc", "a", 0) is not None


def test_rate_limiter_sliding_window():
    clock = [0.0]
    limiter = RateLimiter(clock=lambda: clock[0])
    assert limiter.allow("oc", 2) is True
    assert limiter.allow("oc", 2) is True
    assert limiter.allow("oc", 2) is False
    clock[0] += 3601
    assert limiter.allow("oc", 2) is True


def test_rate_limiter_zero_means_unlimited():
    limiter = RateLimiter(clock=lambda: 0.0)
    for _ in range(50):
        assert limiter.allow("oc", 0) is True
