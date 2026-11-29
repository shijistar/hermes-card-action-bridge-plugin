"""TOML configuration loading, validation and hot reload.

The plugin never writes configuration: ``post-install.sh`` copies the example and
the operator edits it. Every click re-reads the file when its mtime/size changed,
so edits take effect without a restart.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import tomllib
from dataclasses import dataclass, field
from typing import Any

LOGGER = logging.getLogger(__name__)

_WINDOW = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")

LANGUAGES: tuple[str, ...] = ("en", "zh-CN", "zh-TW", "zh-HK")
CHAT_TYPES: tuple[str, ...] = ("dm", "group")
OUTSIDE_HOURS: tuple[str, ...] = ("reject", "silent")
EMPTY_ALLOWLIST: tuple[str, ...] = ("refuse", "allow")

_TOP_LEVEL = {"plugin", "security", "actions"}
_PLUGIN_KEYS = {"enabled", "language", "max_per_hour", "value_key"}
_SECURITY_KEYS = {
    "chat_ids", "user_ids", "deny_chat_ids", "deny_user_ids", "chat_types",
    "empty_allowlist", "schedule", "card_age",
}
_SCHEDULE_KEYS = {"allow_hours", "timezone", "outside_hours"}
_CARD_AGE_KEYS = {"max_age_seconds", "ts_key"}
_ACTION_KEYS = {"id", "enabled", "ack", "prompt", "dedupe_seconds"}


@dataclass(frozen=True)
class Action:
    """One button behaviour. ``ack``/``prompt`` are a literal string or a language table."""

    id: str
    enabled: bool = True
    ack: Any = ""
    prompt: Any = ""
    dedupe_seconds: int = 600


@dataclass(frozen=True)
class Security:
    chat_ids: tuple[str, ...] = ()
    user_ids: tuple[str, ...] = ()
    deny_chat_ids: tuple[str, ...] = ()
    deny_user_ids: tuple[str, ...] = ()
    chat_types: tuple[str, ...] = ("dm",)
    empty_allowlist: str = "refuse"
    allow_hours: str = ""
    timezone: str = ""
    outside_hours: str = "reject"
    max_age_seconds: int = 900
    ts_key: str = "ts"


@dataclass(frozen=True)
class Config:
    enabled: bool = False
    language: str = "auto"
    max_per_hour: int = 20
    value_key: str = ""
    security: Security = field(default_factory=Security)
    actions: tuple[Action, ...] = ()
    problems: tuple[str, ...] = ()
    path: str = ""

    @property
    def ok(self) -> bool:
        return not self.problems

    def action(self, action_id: str) -> Action | None:
        for item in self.actions:
            if item.id == action_id:
                return item
        return None


def _text(value: Any, where: str, problems: list[str]) -> Any:
    """Validate an ack/prompt value: literal string or {lang: string} table."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        clean: dict[str, str] = {}
        for key, item in value.items():
            if key not in LANGUAGES:
                problems.append(f"{where}: unknown language {key!r} (allowed: {', '.join(LANGUAGES)})")
                continue
            if not isinstance(item, str):
                problems.append(f"{where}: language {key!r} must map to a string")
                continue
            if not item.strip():
                problems.append(f"{where}: language {key!r} is empty")
                continue
            clean[key] = item
        return clean
    problems.append(f"{where}: must be a string or a table of language strings")
    return ""


def _str_list(raw: Any, where: str, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        problems.append(f"{where}: must be a list of strings")
        return ()
    values: list[str] = []
    for item in raw:
        text = item.strip()
        if not text:
            # A blank entry is a typo, and dropping it silently can empty the list
            # — which turns an identity restriction into "everyone".
            problems.append(f"{where}: blank entry is not a valid id")
            continue
        values.append(text)
    return tuple(values)


def _int(raw: Any, where: str, problems: list[str], default: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        problems.append(f"{where}: must be an integer")
        return default
    if raw < 0:
        problems.append(f"{where}: must be >= 0")
        return default
    return raw


def _check_windows(value: str, where: str, problems: list[str]) -> None:
    """Reject a malformed ``allow_hours`` at load time instead of failing every click."""
    if not value.strip():
        return
    for chunk in value.split(","):
        match = _WINDOW.match(chunk)
        if not match:
            problems.append(f"{where}: cannot parse {chunk.strip()!r} (expected HH:MM-HH:MM)")
            continue
        for hour, minute in ((match.group(1), match.group(2)), (match.group(3), match.group(4))):
            if int(hour) > 23 or int(minute) > 59:
                problems.append(f"{where}: out-of-range time {hour}:{minute} in {chunk.strip()!r}")


def _check_timezone(value: str, where: str, problems: list[str]) -> None:
    if not value:
        return
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(value)
    except Exception:
        problems.append(f"{where}: unknown timezone {value!r}")


def _warn_unknown(raw: Any, allowed: set[str], where: str) -> None:
    if not isinstance(raw, dict):
        return
    for key in raw:
        if key not in allowed:
            LOGGER.warning("card-action-bridge config: unknown key %s.%s (ignored)", where, key)


def _parse_action(raw: Any, index: int, problems: list[str]) -> Action | None:
    """Parse one action into its own problem list.

    A broken action is dropped with an ERROR while its siblings keep working
    (plan §3: "that action counts as not configured"); only structural problems
    stay global.
    """
    where = f"actions[{index}]"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be a table")
        return None
    _warn_unknown(raw, _ACTION_KEYS, where)
    action_id = raw.get("id")
    if not isinstance(action_id, str) or not action_id.strip():
        problems.append(f"{where}: 'id' is required")
        return None
    where = f"actions[{index}] ({action_id.strip()})"
    ack = _text(raw.get("ack", ""), f"{where}.ack", problems)
    prompt = _text(raw.get("prompt", ""), f"{where}.prompt", problems)
    if not ack and not prompt:
        problems.append(f"{where}: 'ack' and 'prompt' are both empty")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        problems.append(f"{where}.enabled: must be true or false")
        enabled = True
    return Action(
        id=action_id.strip(),
        enabled=enabled,
        ack=ack,
        prompt=prompt,
        dedupe_seconds=_int(raw.get("dedupe_seconds", 600), f"{where}.dedupe_seconds", problems, 600),
    )


def parse(data: dict[str, Any], path: str = "") -> Config:
    """Validate a decoded TOML document into a frozen Config."""
    problems: list[str] = []
    _warn_unknown(data, _TOP_LEVEL, "config")

    plugin = data.get("plugin")
    if plugin is None:
        plugin = {}
    if not isinstance(plugin, dict):
        problems.append("plugin: must be a table")
        plugin = {}
    _warn_unknown(plugin, _PLUGIN_KEYS, "plugin")

    enabled = plugin.get("enabled", False)
    if not isinstance(enabled, bool):
        problems.append("plugin.enabled: must be true or false")
        enabled = False

    language = plugin.get("language", "auto")
    if language not in LANGUAGES and language != "auto":
        problems.append(f"plugin.language: must be auto or one of {', '.join(LANGUAGES)}")
        language = "auto"

    value_key = plugin.get("value_key", "")
    if not isinstance(value_key, str):
        problems.append("plugin.value_key: must be a string")
        value_key = ""

    security_raw = data.get("security")
    if security_raw is None:
        security_raw = {}
    if not isinstance(security_raw, dict):
        problems.append("security: must be a table")
        security_raw = {}
    _warn_unknown(security_raw, _SECURITY_KEYS, "security")

    schedule_raw = security_raw.get("schedule")
    if schedule_raw is None:
        schedule_raw = {}
    if not isinstance(schedule_raw, dict):
        problems.append("security.schedule: must be a table")
        schedule_raw = {}
    _warn_unknown(schedule_raw, _SCHEDULE_KEYS, "security.schedule")

    age_raw = security_raw.get("card_age")
    if age_raw is None:
        age_raw = {}
    if not isinstance(age_raw, dict):
        problems.append("security.card_age: must be a table")
        age_raw = {}
    _warn_unknown(age_raw, _CARD_AGE_KEYS, "security.card_age")

    chat_types = _str_list(security_raw.get("chat_types", ["dm"]), "security.chat_types", problems) or ("dm",)
    for item in chat_types:
        if item not in CHAT_TYPES:
            problems.append(f"security.chat_types: unknown type {item!r} (allowed: {', '.join(CHAT_TYPES)})")

    empty_allowlist = security_raw.get("empty_allowlist", "refuse")
    if empty_allowlist not in EMPTY_ALLOWLIST:
        problems.append(f"security.empty_allowlist: must be one of {', '.join(EMPTY_ALLOWLIST)}")
        empty_allowlist = "refuse"

    outside_hours = schedule_raw.get("outside_hours", "reject")
    if outside_hours not in OUTSIDE_HOURS:
        problems.append(f"security.schedule.outside_hours: must be one of {', '.join(OUTSIDE_HOURS)}")
        outside_hours = "reject"

    allow_hours = schedule_raw.get("allow_hours", "")
    if not isinstance(allow_hours, str):
        problems.append("security.schedule.allow_hours: must be a string")
        allow_hours = ""
    timezone = schedule_raw.get("timezone", "")
    if not isinstance(timezone, str):
        problems.append("security.schedule.timezone: must be a string")
        timezone = ""
    _check_windows(allow_hours, "security.schedule.allow_hours", problems)
    _check_timezone(timezone, "security.schedule.timezone", problems)
    ts_key = age_raw.get("ts_key", "ts")
    if not isinstance(ts_key, str):
        problems.append("security.card_age.ts_key: must be a string")
        ts_key = "ts"

    actions_raw = data.get("actions")
    if actions_raw is None:
        actions_raw = []
    if not isinstance(actions_raw, list):
        problems.append("actions: must be an array of tables ([[actions]])")
        actions_raw = []
    actions: list[Action] = []
    seen: set[str] = set()
    for index, raw in enumerate(actions_raw):
        local: list[str] = []
        action = _parse_action(raw, index, local)
        if local:
            for problem in local:
                LOGGER.error("card-action-bridge config: %s (action dropped)", problem)
            continue
        if action is None:
            continue
        if action.id in seen:
            problems.append(f"actions[{index}]: duplicate id {action.id!r}")
            continue
        seen.add(action.id)
        actions.append(action)
    if not actions_raw:
        problems.append("actions: no [[actions]] configured")
    elif not actions:
        problems.append("actions: every [[actions]] entry was rejected, see the log")

    return Config(
        enabled=enabled,
        language=language,
        max_per_hour=_int(plugin.get("max_per_hour", 20), "plugin.max_per_hour", problems, 20),
        value_key=value_key.strip(),
        security=Security(
            chat_ids=_str_list(security_raw.get("chat_ids", []), "security.chat_ids", problems),
            user_ids=_str_list(security_raw.get("user_ids", []), "security.user_ids", problems),
            deny_chat_ids=_str_list(security_raw.get("deny_chat_ids", []), "security.deny_chat_ids", problems),
            deny_user_ids=_str_list(security_raw.get("deny_user_ids", []), "security.deny_user_ids", problems),
            chat_types=chat_types,
            empty_allowlist=empty_allowlist,
            allow_hours=allow_hours.strip(),
            timezone=timezone.strip(),
            outside_hours=outside_hours,
            max_age_seconds=_int(age_raw.get("max_age_seconds", 900), "security.card_age.max_age_seconds", problems, 900),
            ts_key=ts_key.strip(),
        ),
        actions=tuple(actions),
        problems=tuple(problems),
        path=path,
    )


def load(path: str) -> Config:
    """Read and validate one config file. Raises OSError/TOMLDecodeError upward."""
    with open(path, "rb") as handle:
        data = tomllib.load(handle)
    if not isinstance(data, dict):  # pragma: no cover - tomllib always yields a dict
        return Config(problems=("config: root must be a table",), path=path)
    return parse(data, path)


class ConfigStore:
    """Hot-reloading config holder.

    A broken edit keeps the last good config live and appends the parse error to
    ``problems`` so clicks can explain themselves instead of failing silently.
    """

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._stamp: tuple[int, int] | None = None
        self._config: Config | None = None

    def get(self) -> Config:
        with self._lock:
            try:
                stat = os.stat(self._path)
            except OSError:
                # Editors save atomically (temp + rename) and network mounts hiccup:
                # a momentary ENOENT must not replace a good config with an error one.
                if self._config is not None and self._config.ok:
                    LOGGER.debug("card-action-bridge config: transient read failure, keeping the live config")
                    return self._config
                self._config = Config(problems=(f"config: cannot read {self._path}",), path=self._path)
                self._stamp = None
                return self._config
            stamp = (stat.st_mtime_ns, stat.st_size)
            if self._config is not None and stamp == self._stamp:
                return self._config
            try:
                config = load(self._path)
            except tomllib.TOMLDecodeError as exc:
                # The content is the problem: cache the stamp so every click does not
                # re-parse and re-log the same file until it is edited again.
                LOGGER.error("card-action-bridge config rejected: %s", exc)
                if self._config is not None and self._config.ok:
                    self._stamp = stamp
                    return self._config
                self._config = Config(problems=(f"config: {exc}",), path=self._path)
                self._stamp = stamp
                return self._config
            except OSError as exc:
                # A read failure is not a content problem: keep the live config and
                # leave the stamp alone so the next click tries again.
                LOGGER.debug("card-action-bridge config unreadable: %s", exc)
                if self._config is not None and self._config.ok:
                    return self._config
                self._config = Config(problems=(f"config: {exc}",), path=self._path)
                self._stamp = None
                return self._config
            if config.problems:
                for problem in config.problems:
                    LOGGER.error("card-action-bridge config: %s", problem)
            self._config = config
            self._stamp = stamp
            return config
