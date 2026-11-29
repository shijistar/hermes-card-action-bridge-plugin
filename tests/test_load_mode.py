"""Load the plugin the way Hermes does: no sys.path entry, relative imports only."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

from support import FakeContext

ROOT = Path(__file__).resolve().parents[1]


def test_package_loads_without_sys_path(tmp_path, monkeypatch):
    ctx = FakeContext()
    (tmp_path / "config.toml").write_text('[plugin]\nenabled = true\n[[actions]]\nid = "a"\nack = "x"\n',
                                          encoding="utf-8")
    before = set(sys.path)
    parent = "hermes_plugins"
    if parent not in sys.modules:  # Hermes creates this namespace package first
        ns = types.ModuleType(parent)
        ns.__path__ = []
        sys.modules[parent] = ns
    name = f"{parent}.card_action_bridge"
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)],
    )
    module = importlib.util.module_from_spec(spec)
    module.__package__ = name
    module.__path__ = [str(ROOT)]
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        monkeypatch.setattr("card_action_bridge.bootstrap.PLUGIN_DIR", tmp_path)
        module.register(ctx)
    finally:
        for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            sys.modules.pop(key, None)
    assert set(sys.path) == before, "loading must not mutate sys.path"
    assert "card" in ctx.commands and "pre_llm_call" in ctx.hooks
