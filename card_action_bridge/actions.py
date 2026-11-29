"""Action lookup, per-chat dedupe and hourly rate limiting."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Iterator

from .config import Config


def action_value(payload: dict[str, Any], value_key: str) -> str | None:
    """Pull the action id out of a button payload.

    With ``value_key`` set the field must hold the id. Without it every string
    value is a candidate (first match in sorted key order wins).
    """
    if value_key:
        raw = payload.get(value_key)
        return raw.strip() if isinstance(raw, str) and raw.strip() else None
    for key in sorted(payload):
        value = payload[key]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def candidate_ids(payload: dict[str, Any], value_key: str) -> Iterator[str]:
    """Every plausible action id in *payload*, most specific first."""
    if value_key:
        raw = payload.get(value_key)
        if isinstance(raw, str) and raw.strip():
            yield raw.strip()
        return
    for key in sorted(payload):
        value = payload[key]
        if isinstance(value, str) and value.strip():
            yield value.strip()


@dataclass
class _Slot:
    stamp: float
    expires: float
    token: int = 0


class DedupeStore:
    """In-memory ``(chat, action)`` markers. Restart clears them (documented)."""

    def __init__(self, clock=time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._slots: dict[tuple[str, str], _Slot] = {}
        self._token = 0

    def claim(self, chat_id: str, action_id: str, window: float) -> int | None:
        """Reserve the slot and return a unique token; ``None`` means one is in flight.

        The token is a counter, not the clock: the wall clock can step backwards (NTP)
        and hand the same value to two different claims.
        """
        now = self._clock()
        if window <= 0:
            return 0  # dedupe off: a token that never matches a stored slot
        with self._lock:
            self._purge(now)
            slot = self._slots.get((chat_id, action_id))
            if slot is not None and now - slot.stamp < window:
                return None
            self._token += 1
            self._slots[(chat_id, action_id)] = _Slot(stamp=now, token=self._token,
                                                     expires=now + window)
            return self._token

    def release(self, chat_id: str, action_id: str, token: int) -> None:
        """Free the slot only when *token* still owns it (it may have expired and been
        re-claimed by a newer click)."""
        with self._lock:
            slot = self._slots.get((chat_id, action_id))
            if slot is not None and slot.token == token:
                self._slots.pop((chat_id, action_id), None)

    def _purge(self, now: float) -> None:
        # Per-slot expiry: a long dedupe_seconds must not be silently capped at an hour.
        stale = [key for key, slot in self._slots.items() if now > slot.expires]
        for key in stale:
            self._slots.pop(key, None)


class RateLimiter:
    """Sliding one-hour window per chat."""

    def __init__(self, clock=time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def allow(self, chat_id: str, limit: int) -> bool:
        if limit <= 0:
            return True
        now = self._clock()
        with self._lock:
            hits = [stamp for stamp in self._hits.get(chat_id, []) if now - stamp < 3600]
            if len(hits) >= limit:
                self._hits[chat_id] = hits
                return False
            hits.append(now)
            self._hits[chat_id] = hits
            return True
