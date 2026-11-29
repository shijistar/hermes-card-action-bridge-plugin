"""Load the plugin exactly like Hermes does, with no repository path on sys.path.

Run as: python -I tests/load_probe.py <plugin-root>

``-I`` (isolated) keeps the current directory and PYTHONPATH out of sys.path, which
is what makes an accidental absolute import fail here instead of in production.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
NAME = "hermes_plugins.card_action_bridge"


class _State:
    def get(self, key, default=None):
        return default

    def set(self, key, value):
        return None


class _Ctx:
    def __init__(self) -> None:
        self.state = _State()
        self.commands: dict = {}
        self.hooks: dict = {}
        self.replies: list = []

    def post_message(self, text):
        self.replies.append(text)
        return types.SimpleNamespace(ok=True, error="")

    def inject_message(self, content, role="user", *, session_key=None, origin=None):
        return True

    def register_command(self, name, handler, description="", args_hint="", argument_mode=None):
        self.commands[name] = handler
        return object()

    def register_hook(self, name, callback):
        self.hooks[name] = callback


def main() -> int:
    forbidden = {"", str(ROOT), str(ROOT.parent), str(Path.cwd())}
    leaked = [entry for entry in sys.path if entry in forbidden]
    if leaked:
        print(f"sys.path still contains {leaked}; the probe is not isolated", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "config.toml").write_text(
            '[plugin]\nenabled = true\n[[actions]]\nid = "a"\nack = "x"\n', encoding="utf-8"
        )
        if "hermes_plugins" not in sys.modules:
            ns = types.ModuleType("hermes_plugins")
            ns.__path__ = []
            sys.modules["hermes_plugins"] = ns
        spec = importlib.util.spec_from_file_location(
            NAME, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
        )
        module = importlib.util.module_from_spec(spec)
        module.__package__ = NAME
        module.__path__ = [str(ROOT)]
        sys.modules[NAME] = module
        spec.loader.exec_module(module)

        import hermes_plugins.card_action_bridge.card_action_bridge.bootstrap as boot

        boot.PLUGIN_DIR = Path(tmp)
        ctx = _Ctx()
        module.register(ctx)

    if "card" not in ctx.commands:
        print("/card was not registered", file=sys.stderr)
        return 3
    if "pre_llm_call" not in ctx.hooks:
        print("pre_llm_call hook was not registered", file=sys.stderr)
        return 4
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
