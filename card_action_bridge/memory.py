"""Per-session language memory.

Hermes does not track the language a user writes in, so the plugin remembers its
own classification per session. The hot path only touches an in-process dict; the
state file is written when a value changes or an hour has passed.
"""
from __future__ import annotations

import logging
import threading
import time

LOGGER = logging.getLogger(__name__)

STATE_KEY = "langs"
MAX_ENTRIES = 500
TTL_SECONDS = 30 * 24 * 3600
SAVE_INTERVAL = 3600.0


def _entry_key(session_id: str) -> str:
    return f"lang:session:{session_id}"


class LanguageMemory:
    def __init__(self, state, clock=time.time) -> None:
        self._state = state
        self._clock = clock
        self._lock = threading.RLock()
        self._entries: dict[str, dict] | None = None
        self._last_save = 0.0

    # -- public API ---------------------------------------------------------
    def get(self, session_id: str) -> str | None:
        if not session_id:
            return None
        with self._lock:
            self._ensure_loaded()
            entry = (self._entries or {}).get(_entry_key(session_id))
            if not entry:
                return None
            if self._clock() - float(entry.get("ts", 0)) > TTL_SECONDS:
                return None
            lang = entry.get("lang")
            return lang if isinstance(lang, str) else None

    def observe(self, session_id: str, lang: str | None) -> None:
        """Record one sample. ``None`` means "no discriminative information"."""
        if not session_id or not lang:
            return
        with self._lock:
            self._ensure_loaded()
            entries = self._entries
            if entries is None:  # pragma: no cover - _ensure_loaded always sets it
                entries = self._entries = {}
            key = _entry_key(session_id)
            now = self._clock()
            entry = entries.get(key)
            if entry is not None and now - float(entry.get("ts", 0)) > TTL_SECONDS:
                # An expired entry must not seed the debounce counters of a new sample.
                entries.pop(key, None)
                entry = None
            changed = False
            if entry is None:
                entries[key] = {"lang": lang, "ts": now, "cand": "", "count": 0}
                changed = True
            elif entry.get("lang") == lang:
                entry["ts"] = now
                entry["cand"] = ""
                entry["count"] = 0
            elif lang == "en":
                # Never let an English sample displace a Chinese memory. Injected
                # system text (notifications, tool output) also reaches
                # pre_llm_call, and one stray English paragraph used to pin the
                # session to English for 30 days.
                entry["ts"] = now
            elif entry.get("lang") == "en":
                entry.update({"lang": lang, "ts": now, "cand": "", "count": 0})
                changed = True
            elif entry.get("cand") == lang:
                entry["count"] = int(entry.get("count", 0)) + 1
                entry["ts"] = now
                if entry["count"] >= 2:
                    entry.update({"lang": lang, "cand": "", "count": 0})
                    changed = True
            else:
                entry.update({"cand": lang, "count": 1})
            if changed or now - self._last_save > SAVE_INTERVAL:
                self._save(now)

    # -- internals ----------------------------------------------------------
    def _ensure_loaded(self) -> None:
        if self._entries is not None:
            return
        try:
            raw = self._state.get(STATE_KEY) or {}
        except Exception:
            LOGGER.warning("card-action-bridge: cannot read language memory", exc_info=True)
            raw = {}
        self._entries = {str(k): v for k, v in raw.items() if isinstance(v, dict)}
        self._last_save = self._clock()

    def _save(self, now: float) -> None:
        entries = self._entries if self._entries is not None else {}
        fresh = {k: v for k, v in entries.items() if now - float(v.get("ts", 0)) <= TTL_SECONDS}
        if len(fresh) > MAX_ENTRIES:
            keep = sorted(fresh.items(), key=lambda item: float(item[1].get("ts", 0)), reverse=True)[:MAX_ENTRIES]
            fresh = dict(keep)
        self._entries = fresh
        try:
            self._state.set(STATE_KEY, fresh)
            self._last_save = now
        except Exception:
            LOGGER.warning("card-action-bridge: cannot persist language memory", exc_info=True)


class InjectionFingerprints:
    """Remembers recently injected prompts so the sampler can ignore them.

    The plugin's own prompt arrives at ``pre_llm_call`` as a plain user message,
    so without this guard every successful click would re-classify the session in
    the prompt's language.
    """

    def __init__(self, ttl: float = 120.0, limit: int = 20, clock=time.time) -> None:
        self._ttl = ttl
        self._limit = limit
        self._clock = clock
        self._lock = threading.Lock()
        self._items: dict[str, float] = {}

    def add(self, text: str) -> None:
        import hashlib

        digest = hashlib.sha1((text or "").strip().encode("utf-8")).hexdigest()
        now = self._clock()
        with self._lock:
            self._items[digest] = now
            if len(self._items) > self._limit:
                for key, stamp in sorted(self._items.items(), key=lambda item: item[1])[: -self._limit]:
                    self._items.pop(key, None)

    def matches(self, text: str) -> bool:
        import hashlib

        digest = hashlib.sha1((text or "").strip().encode("utf-8")).hexdigest()
        now = self._clock()
        with self._lock:
            stamp = self._items.get(digest)
            if stamp is None:
                return False
            if now - stamp > self._ttl:
                self._items.pop(digest, None)
                return False
            return True
