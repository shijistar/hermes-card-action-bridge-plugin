"""Allowlist, time window and card-age gates.

Every function is pure: it takes the parsed config plus the click facts and
returns ``None`` (pass) or a message key describing the refusal.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, time
from typing import Any, Iterable

from .config import Security

_WINDOW = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")


def _parse_point(hour: str, minute: str) -> time | None:
    try:
        parsed = time(int(hour), int(minute))
    except ValueError:
        return None
    return parsed


def in_window(windows: str, tz: str, now: datetime) -> bool:
    """True when *now* falls inside ``allow_hours`` (``""`` means always)."""
    if not windows.strip():
        return True
    try:
        from zoneinfo import ZoneInfo

        # An empty timezone means "the host's timezone" (config.example.toml), and a
        # zone that cannot be loaded must fall back to the same place — not to UTC,
        # which is how `now` arrives from the handler.
        moment = now.astimezone(ZoneInfo(tz)) if tz else now.astimezone()
    except Exception:  # unknown tz or missing tzdata: fall back to system time
        moment = now.astimezone()
    current = moment.time().replace(tzinfo=None)
    for chunk in windows.split(","):
        match = _WINDOW.match(chunk)
        if not match:
            continue
        start = _parse_point(match.group(1), match.group(2))
        end = _parse_point(match.group(3), match.group(4))
        if start is None or end is None:
            continue
        if start <= end:
            if start <= current <= end:
                return True
        elif current >= start or current <= end:  # overnight window, e.g. 22:00-02:00
            return True
    return False


def check_allowlist(
    security: Security, chat_id: str, chat_type: str, user_ids: Iterable[str]
) -> str | None:
    """Return ``denied`` or ``None``."""
    ids = {value for value in user_ids if value}
    if chat_id in security.deny_chat_ids:
        return "bridge.denied"
    if ids & set(security.deny_user_ids):
        return "bridge.denied"
    if chat_type and chat_type not in security.chat_types:
        return "bridge.denied"
    if security.chat_ids and chat_id not in security.chat_ids:
        return "bridge.denied"
    if security.user_ids and not (ids & set(security.user_ids)):
        return "bridge.denied"
    if not security.chat_ids and not security.user_ids:
        if security.empty_allowlist == "refuse":
            return "bridge.denied"
    return None


def check_age(security: Security, payload: dict[str, Any], now_ts: float) -> str | None:
    """Return ``card_no_ts`` / ``card_expired`` / ``None``.

    ``ts_key == ""`` disables the whole check, even when ``max_age_seconds > 0``.
    """
    if not security.ts_key or security.max_age_seconds <= 0:
        return None
    raw = payload.get(security.ts_key)
    if raw is None or raw == "":
        return "bridge.card_no_ts"
    try:
        issued = float(raw)
    except (TypeError, ValueError):
        return "bridge.card_no_ts"
    if not math.isfinite(issued):  # NaN/inf make every comparison below false
        return "bridge.card_no_ts"
    if issued > now_ts + 300:  # clock skew guard: a far-future stamp is not trustworthy
        return "bridge.card_expired"
    if now_ts - issued > security.max_age_seconds:
        return "bridge.card_expired"
    return None
