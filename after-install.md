# Finish the install

`post-install.sh` ships inside the plugin and does the mechanical part: it writes
`config.toml` from the example when none exists, enables the plugin, and sets the one
`config.yaml` key the plugin needs (`plugins.entries.card-action-bridge.allow_gateway_injection`).

## Ask Hermes to run it

Ask Hermes from a chat in the profile you installed into:

> Run post-install.sh inside the card-action-bridge plugin.

## Or run it manually

Default profile:

```bash
~/.hermes/plugins/card-action-bridge/post-install.sh
```

Named profile:

```bash
~/.hermes/profiles/<profile>/plugins/card-action-bridge/post-install.sh
```

The script finds the profile that owns the plugin on its own. Pass `--profile <name>`
when several profiles have it, and set `HERMES_HOME` when your Hermes home is not
`~/.hermes`:

```bash
HERMES_HOME=/data/hermes ~/.hermes/profiles/<profile>/plugins/card-action-bridge/post-install.sh
```

What it does:

1. Copies `config.example.toml` to `config.toml` **only when it is absent** — an
   existing `config.toml` is never rewritten.
2. `hermes [-p <profile>] plugins enable card-action-bridge` — the official entry
   point, so `plugins.disabled` and the version check are handled for you. The gateway
   reloads plugins and `/card` becomes active without a restart.
3. `hermes [-p <profile>] config set plugins.entries.card-action-bridge.allow_gateway_injection true --force`
   — without it the plugin may reply, but the injected prompt never reaches the agent.

Re-running is safe: the config copy is skipped, and both `hermes` calls are idempotent.

## Now make it yours

1. **Edit `config.toml`.** The example ships strict on purpose: `[plugin] enabled = true`,
   at least one `[[actions]]` with a non-empty `ack`, and the allowlists you actually want
   (an empty allowlist plus `empty_allowlist = "allow"` means "anyone in this chat").
2. **Give the button an action id.** A Feishu button's `value` must carry the key named by
   `value_key` (default `soul_watch_action`) plus, optionally, `text` and `ts`:

   ```json
   {"soul_watch_action": "check-now", "text": "Yes, check now", "ts": 1795958021}
   ```

   - the id selects the `[[actions]]` entry;
   - `text` is the button label — the plugin uses it to seed the reply language on the
     very first click, before the user has written anything (an English label seeds
     `en`, a Chinese one seeds `zh-CN`);
   - `ts` (epoch seconds) enables `[security.card_age]`; without it, a configured
     `max_age_seconds` refuses the click.
3. **Restart the gateway** once so the `pre_llm_call` hook and the command are wired from
   a clean start:

   ```bash
   hermes [-p <profile>] gateway restart
   ```
4. **Click a button** and check two log lines in `~/.hermes/.../logs/gateway.log`:

   ```
   [Feishu] Routing card action 'button' …
   gateway.plugin_messages: plugin_message plugin=card-action-bridge op=post … ok=True
   ```

   An action with a `prompt` adds `Plugin message injection admitted` between them.

## If a click does nothing

- No `Routing card action` line at all → the click never reached the gateway. Check the
  app's card callback configuration, not this plugin.
- `Routing` but no plugin reply → check `[plugin] enabled`, the allowlists, and that
  `allow_gateway_injection` is set. Config problems are logged as `card-action-bridge:
  refusing click, config problems: …`.
- `Routing` while the agent is mid-turn → Hermes delivers the click as typed input instead
  of the plugin. Click again once the turn ends.
- Right after `/new` → a click is refused until one message exists in the session.
