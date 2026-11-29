"""Wiring: config store, language memory, the ``/card`` command and the sampler hook."""
from __future__ import annotations

import logging
from pathlib import Path

from . import langdetect
from .config import ConfigStore
from .handler import Handler
from .memory import InjectionFingerprints, LanguageMemory

LOGGER = logging.getLogger(__name__)

PLUGIN_DIR = Path(__file__).resolve().parents[1]


def _message_text(user_message) -> str:
    """Flatten ``str`` / multimodal content parts into plain text."""
    if isinstance(user_message, str):
        return user_message
    if isinstance(user_message, list):
        parts: list[str] = []
        for item in user_message:
            if isinstance(item, dict):
                if item.get("type") in (None, "text") and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def register(ctx) -> None:
    store = ConfigStore(str(PLUGIN_DIR / "config.toml"))
    memory = LanguageMemory(ctx.state)
    fingerprints = InjectionFingerprints()
    handler = Handler(ctx, store, memory, fingerprints)

    registration = ctx.register_command(
        "card",
        handler,
        description="Handle a Feishu card button click (internal).",
        args_hint="<tag> [json]",
    )
    if registration is None:
        # The host refuses a name that a built-in command already owns and logs its
        # own warning; saying "registered" here would be a lie that costs an hour
        # of debugging later. The sampler still registers: a refused command must
        # not leave the manifest declaring a hook nobody wired.
        LOGGER.warning(
            "card-action-bridge: the host refused to register /card "
            "(a built-in command probably shadows it); clicks will not be handled"
        )

    def on_pre_llm_call(
        user_message: str = "",
        platform: str = "",
        parent_session_id: str = "",
        session_id: str = "",
        **_kwargs,
    ) -> None:
        """Sample the user's own message to remember which language they write in."""
        try:
            if (platform or "").lower() != "feishu" or parent_session_id:
                return None
            text = _message_text(user_message).strip()
            if not text or fingerprints.matches(text):
                return None
            lang = langdetect.classify(text)
            if lang is None:
                # Chinese with no variant evidence: seed zh-CN only when the session
                # has no memory yet; once remembered, such a sample must not overwrite it.
                if langdetect.has_cjk(text) and memory.get(session_id) is None:
                    memory.observe(session_id, "zh-CN")
                return None
            memory.observe(session_id, lang)
        except Exception:
            LOGGER.debug("card-action-bridge: language sampling failed", exc_info=True)
        return None

    ctx.register_hook("pre_llm_call", on_pre_llm_call)
    LOGGER.info(
        "card-action-bridge: language sampler registered%s",
        "" if registration is not None else " (/card is not, see the warning above)",
    )
