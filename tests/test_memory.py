from __future__ import annotations

from card_action_bridge.memory import InjectionFingerprints, LanguageMemory
from support import FakeState


def test_observe_sets_and_reads():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s1", "zh-CN")
    assert memory.get("s1") == "zh-CN"
    assert memory.get("") is None
    assert memory.get("unknown") is None


def test_variant_switch_needs_two_samples():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", "zh-CN")
    memory.observe("s", "zh-TW")
    assert memory.get("s") == "zh-CN"
    memory.observe("s", "zh-TW")
    assert memory.get("s") == "zh-TW"


def test_interleaved_non_chinese_sample_keeps_the_candidate():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", "zh-CN")
    memory.observe("s", "zh-HK")
    memory.observe("s", "en")             # untrusted sample: neither counts nor resets
    memory.observe("s", "zh-HK")
    assert memory.get("s") == "zh-HK"


def test_interleaved_other_variant_resets_the_candidate():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", "zh-CN")
    memory.observe("s", "zh-HK")
    memory.observe("s", "zh-TW")          # a different variant replaces the candidate
    memory.observe("s", "zh-HK")
    assert memory.get("s") == "zh-CN"
    memory.observe("s", "zh-HK")          # a second zh-HK in a row does switch
    assert memory.get("s") == "zh-HK"


def test_chinese_to_english_needs_a_fresh_session():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", "zh-CN")
    for _ in range(5):  # e.g. injected English notifications
        memory.observe("s", "en")
    assert memory.get("s") == "zh-CN"


def test_expired_entry_is_forgotten_before_the_next_sample():
    state = FakeState()
    clock = [100.0]
    memory = LanguageMemory(state, clock=lambda: clock[0])
    memory.observe("s", "zh-CN")
    clock[0] += 31 * 24 * 3600            # past the 30-day TTL
    # A non-Chinese sample can only be recorded when the old entry is really gone;
    # keeping it would leave zh-CN in place, which is what the bug did.
    memory.observe("s", "en")
    assert memory.get("s") == "en"


def test_expired_entry_does_not_carry_its_debounce_state():
    state = FakeState()
    clock = [100.0]
    memory = LanguageMemory(state, clock=lambda: clock[0])
    memory.observe("s", "zh-CN")
    memory.observe("s", "zh-TW")          # candidate, one sample
    clock[0] += 31 * 24 * 3600            # past the 30-day TTL
    memory.observe("s", "zh-TW")          # a fresh first sample, not a second one
    assert memory.get("s") == "zh-TW"


def test_english_to_chinese_is_immediate():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", "en")
    memory.observe("s", "zh-HK")
    assert memory.get("s") == "zh-HK"


def test_none_sample_is_ignored():
    state = FakeState()
    memory = LanguageMemory(state, clock=lambda: 100.0)
    memory.observe("s", None)
    assert memory.get("s") is None
    memory.observe("s", "zh-CN")
    memory.observe("s", None)
    assert memory.get("s") == "zh-CN"


def test_persistence_and_reload():
    state = FakeState()
    clock = [100.0]
    memory = LanguageMemory(state, clock=lambda: clock[0])
    memory.observe("s1", "zh-TW")
    assert state.data["langs"]["lang:session:s1"]["lang"] == "zh-TW"

    reborn = LanguageMemory(state, clock=lambda: clock[0])
    assert reborn.get("s1") == "zh-TW"


def test_lru_trims_to_max_entries():
    from card_action_bridge.memory import MAX_ENTRIES

    state = FakeState()
    clock = [100.0]
    memory = LanguageMemory(state, clock=lambda: clock[0])
    for index in range(MAX_ENTRIES + 5):
        clock[0] += 1
        memory.observe(f"s{index}", "zh-CN")
    assert len(state.data["langs"]) <= MAX_ENTRIES
    assert f"lang:session:s0" not in state.data["langs"]


def test_ttl_expiry():
    state = FakeState()
    clock = [100.0]
    memory = LanguageMemory(state, clock=lambda: clock[0])
    memory.observe("s1", "zh-CN")
    clock[0] += 40 * 24 * 3600
    assert memory.get("s1") is None


def test_fingerprints():
    fp = InjectionFingerprints(ttl=60, clock=lambda: 10.0)
    fp.add("run the check")
    assert fp.matches("  run the check ") is True
    assert fp.matches("something else") is False


def test_fingerprint_expiry():
    clock = [10.0]
    fp = InjectionFingerprints(ttl=60, clock=lambda: clock[0])
    fp.add("run the check")
    clock[0] += 61
    assert fp.matches("run the check") is False
