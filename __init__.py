"""Hermes registration for the card-action-bridge plugin.

Hermes loads this package with a real ``__package__`` and does not add the plugin
directory to ``sys.path``, so every import stays relative and happens inside
:func:`register`.
"""


def register(ctx) -> None:
    from .card_action_bridge.bootstrap import register as _register

    _register(ctx)
