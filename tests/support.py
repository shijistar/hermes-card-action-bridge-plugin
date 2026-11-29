"""Test doubles for the host plugin context."""
from __future__ import annotations

import sys
from typing import Any
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Handle:
    def __init__(self, ok=True, error="") -> None:
        self.ok = ok
        self.error = error


class FakeState:
    def __init__(self) -> None:
        self.data: dict = {}
        self.writes = 0

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value) -> None:
        self.writes += 1
        self.data[key] = value


class FakeSource:
    def __init__(self, chat_id="oc_test", chat_type="p2p", user_id="d8ccd3g8",
                 user_id_alt="on_alt") -> None:
        self.chat_id = chat_id
        self.chat_type = chat_type
        self.user_id = user_id
        self.user_id_alt = user_id_alt

    def to_dict(self):
        return {"platform": "feishu", "chat_id": self.chat_id, "chat_type": self.chat_type}


class FakeContext:
    def __init__(self, inject_ok=True) -> None:
        self.state = FakeState()
        self.replies: list[str] = []
        self.injected: list[str] = []
        self.inject_ok = inject_ok
        self.commands: dict[str, Any] = {}
        self.hooks: dict[str, Any] = {}

    def post_message(self, text):
        self.replies.append(text)
        return Handle()

    def inject_message(self, content, role="user", *, session_key=None, origin=None):
        self.injected.append(content)
        return self.inject_ok

    def register_command(self, name, handler, description="", args_hint="", argument_mode=None):
        self.commands[name] = handler
        return object()  # the host returns a registration handle; None means "refused"

    def register_hook(self, name, callback):
        self.hooks[name] = callback
