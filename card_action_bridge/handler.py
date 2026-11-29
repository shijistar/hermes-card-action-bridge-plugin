"""The ``/card`` handler: one click in, one reply (and optionally one injected turn)."""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from . import i18n, langdetect
from .actions import DedupeStore, RateLimiter, candidate_ids
from .config import Config, ConfigStore
from .memory import InjectionFingerprints, LanguageMemory
from .policy import check_age, check_allowlist, in_window

LOGGER = logging.getLogger(__name__)

LANGUAGE_ENV = "CARD_ACTION_BRIDGE_LANGUAGE"
VALID_LANGUAGES = ("en", "zh-CN", "zh-TW", "zh-HK")


def parse_args(raw: str) -> tuple[str, dict[str, Any]] | None:
    """Split ``<tag> {json}``. Returns ``None`` for anything unusable (silently dropped)."""
    text = (raw or "").strip()
    if not text:
        return None
    tag, _, rest = text.partition(" ")
    rest = rest.strip()
    payload: dict[str, Any] = {}
    if rest:
        try:
            decoded = json.loads(rest)
        except ValueError:
            LOGGER.debug("card-action-bridge: button payload is not JSON: %.200s", rest)
            return None
        if not isinstance(decoded, dict):
            return None
        payload = decoded
    return (tag or "button"), payload


class Handler:
    """Owns the per-click orchestration. Instantiated once per plugin load."""

    def __init__(
        self,
        ctx,
        store: ConfigStore,
        memory: LanguageMemory,
        fingerprints: InjectionFingerprints,
        clock=time.time,
    ) -> None:
        self._ctx = ctx
        self._store = store
        self._memory = memory
        self._fingerprints = fingerprints
        self._clock = clock
        self._dedupe = DedupeStore(clock=clock)
        self._rate = RateLimiter(clock=clock)

    # -- language -----------------------------------------------------------
    def language(self, config: Config, session_id: str, payload: dict[str, Any] | None = None) -> str:
        """Resolve the reply language.

        ``payload`` is only passed once the click matched one of *our* actions: an
        unknown action (someone else's card) must never write language memory. The
        button label seeds the memory only when it is a non-empty string — an empty
        sample classifies as English and would pin the session to en.
        """
        override = (os.environ.get(LANGUAGE_ENV) or "").strip()
        if override in VALID_LANGUAGES:
            return override
        if config.language in VALID_LANGUAGES:
            return config.language
        remembered = self._memory.get(session_id)
        if remembered:
            return remembered
        if payload is None:
            return "en"
        label = payload.get("text")
        label = label.strip() if isinstance(label, str) else ""
        if label:
            seed = langdetect.classify(label) or ("zh-CN" if langdetect.has_cjk(label) else None)
            if seed:
                self._memory.observe(session_id, seed)
                return seed
        return "en"

    def _reply(self, text: str) -> bool:
        if not text:
            return True
        try:
            handle = self._ctx.post_message(text)
        except Exception:
            LOGGER.warning("card-action-bridge: reply failed", exc_info=True)
            return False
        if handle is None:
            LOGGER.warning("card-action-bridge: reply dropped (no conversation for this click)")
            return False
        ok = getattr(handle, "ok", True)
        if not ok:
            LOGGER.warning("card-action-bridge: reply rejected: %s", getattr(handle, "error", ""))
        return bool(ok)

    # -- main entry ---------------------------------------------------------
    def __call__(self, raw_args: str = "", *, source=None, session_id: str = "", **_: Any) -> None:
        chat_id = getattr(source, "chat_id", "") or ""
        chat_type = getattr(source, "chat_type", "") or ""
        user_ids = [getattr(source, "user_id", None), getattr(source, "user_id_alt", None)]
        claimed: tuple[str, str, float] | None = None
        lang = "en"
        try:
            parsed = parse_args(raw_args)
            if parsed is None:
                return None
            tag, payload = parsed

            config = self._store.get()
            if not config.ok:
                LOGGER.error("card-action-bridge: refusing click, config problems: %s", "; ".join(config.problems))
                self._reply(i18n.t("bridge.not_configured", self.language(config, session_id)))
                return None

            action = self._match(config, payload)
            if action is None:
                if not config.actions:
                    LOGGER.error("card-action-bridge: no actions configured")
                    self._reply(i18n.t("bridge.not_configured", self.language(config, session_id)))
                else:
                    LOGGER.debug("card-action-bridge: unknown action tag=%s payload keys=%s", tag, sorted(payload))
                return None

            # Only now is the click provably ours, so it may seed/settle the language.
            lang = self.language(config, session_id, payload)

            if not config.enabled:
                LOGGER.info("card-action-bridge: plugin disabled, click on %s ignored", action.id)
                self._reply(i18n.t("bridge.disabled", lang))
                return None
            if not action.enabled:
                LOGGER.info("card-action-bridge: action %s disabled", action.id)
                return None

            denial = check_allowlist(config.security, chat_id, _normalize_chat_type(chat_type), user_ids)
            if denial:
                LOGGER.info("card-action-bridge: %s denied for chat=%s", action.id, chat_id)
                self._reply(i18n.t(denial, lang))
                return None

            security = config.security
            if not in_window(security.allow_hours, security.timezone, _now(self._clock())):
                LOGGER.info("card-action-bridge: %s clicked outside allow_hours", action.id)
                if security.outside_hours == "reject":
                    self._reply(i18n.t("bridge.outside_hours", lang))
                return None

            age_problem = check_age(security, payload, self._clock())
            if age_problem:
                LOGGER.info("card-action-bridge: %s rejected by card age (%s)", action.id, age_problem)
                self._reply(i18n.t(age_problem, lang))
                return None

            if not self._rate.allow(chat_id or "-", config.max_per_hour):
                LOGGER.info("card-action-bridge: %s rate limited in chat=%s", action.id, chat_id)
                self._reply(i18n.t("bridge.rate_limited", lang))
                return None

            token = self._dedupe.claim(chat_id or "-", action.id, action.dedupe_seconds)
            if token is None:
                LOGGER.info("card-action-bridge: %s already in flight in chat=%s", action.id, chat_id)
                self._reply(i18n.t("bridge.in_progress", lang))
                return None
            claimed = (chat_id or "-", action.id, token)

            prompt = i18n.resolve_text(action.prompt, lang)
            if prompt:
                self._fingerprints.add(prompt)
                origin = source.to_dict() if hasattr(source, "to_dict") else None
                injected = self._ctx.inject_message(prompt, origin=origin)
                if not injected:
                    self._dedupe.release(*claimed)
                    claimed = None
                    LOGGER.warning("card-action-bridge: injection refused for %s (chat=%s)", action.id, chat_id)
                    self._reply(i18n.t("bridge.inject_failed", lang))
                    return None

            ack = i18n.resolve_text(action.ack, lang)
            if ack:
                self._reply(ack)
            return None
        except Exception:
            LOGGER.exception("card-action-bridge: click handling failed")
            if claimed:
                self._dedupe.release(*claimed)
            try:
                self._reply(i18n.t("bridge.error", lang if lang != "auto" else "en"))
            except Exception:
                LOGGER.debug("card-action-bridge: error reply failed", exc_info=True)
            return None

    def _match(self, config: Config, payload: dict[str, Any]):
        for candidate in candidate_ids(payload, config.value_key):
            action = config.action(candidate)
            if action is not None:
                return action
        return None


def _normalize_chat_type(chat_type: str) -> str:
    """Map platform chat types onto the two values the config speaks: ``dm`` / ``group``."""
    return "dm" if (chat_type or "").lower() in {"dm", "p2p", "private"} else "group"


def _now(epoch: float) -> Any:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(epoch, tz=timezone.utc)
