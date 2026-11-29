"""Plugin-owned message catalog plus the ack/prompt text resolver.

Action text belongs to the user's config, so it is either a literal string or an
inline ``{lang: text}`` table. Only the plugin's own status replies come from
``locales/*.json``.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

LOCALES_DIR = Path(__file__).with_name("locales")
FALLBACK: dict[str, tuple[str, ...]] = {
    "zh-HK": ("zh-HK", "zh-TW", "zh-CN", "en"),
    "zh-TW": ("zh-TW", "zh-CN", "en"),
    "zh-CN": ("zh-CN", "en"),
    "en": ("en",),
}
_catalogs: dict[str, dict[str, str]] = {}
_warned: set[str] = set()


def chain(lang: str) -> tuple[str, ...]:
    """Fallback order for *lang*; unknown languages degrade to English."""
    return FALLBACK.get(lang, ("en",))


def catalog(lang: str) -> dict[str, str]:
    if lang not in _catalogs:
        try:
            raw = (LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8")
            data = json.loads(raw)
            _catalogs[lang] = {str(k): str(v) for k, v in data.items()}
        except (OSError, ValueError):
            LOGGER.warning("card-action-bridge: cannot load locale %s", lang)
            _catalogs[lang] = {}
    return _catalogs[lang]


def t(key: str, lang: str, **kwargs: Any) -> str:
    """Resolve a plugin-owned key through the fallback chain."""
    for candidate in chain(lang):
        text = catalog(candidate).get(key)
        if text:
            break
    else:
        if key not in _warned:
            _warned.add(key)
            LOGGER.warning("card-action-bridge: missing locale key %s", key)
        return key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def resolve_text(value: Any, lang: str) -> str:
    """Resolve an ``ack``/``prompt`` value for *lang*.

    ``str`` is returned as-is (single-language config). A table is looked up along
    the fallback chain, then ``en``, then the first key in sorted order.
    """
    if isinstance(value, str) or value is None:
        return value or ""
    if not isinstance(value, dict) or not value:
        return ""
    for candidate in chain(lang):
        if value.get(candidate):
            return str(value[candidate])
    if value.get("en"):
        return str(value["en"])
    first = sorted(value)[0]
    LOGGER.warning("card-action-bridge: text has no language in the fallback chain; using %r", first)
    return str(value[first])
