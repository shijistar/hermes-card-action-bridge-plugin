# card-action-bridge

Turn Feishu interactive-card button clicks into replies — and, when the action
carries a prompt, into a real agent turn in the same session.

A click alone cannot start a turn in Hermes: the gateway routes a card callback as
a synthetic `/card <tag> {json}` command. This plugin claims that command and
decides what the click means, so a button can say "yes, check now" and the agent
actually starts working without anyone typing.

```
button click
  └─ /card button {"soul_watch_action": "check-now"}
       └─ card-action-bridge: match action → run the gates → reply ack
            └─ inject_message(prompt) → the agent runs a normal turn
```

## Requirements

- Hermes with plugin support (`hermes plugins --help` works).
- Feishu as the platform, with card callbacks configured (the gateway already
  receives them: look for `Routing card action` in the gateway log).
- Python 3.11+ (`tomllib`). No third-party runtime dependencies.

## Install

Published install:

```bash
hermes plugins install https://github.com/shijistar/hermes-card-action-bridge-plugin --enable
cd ~/.hermes/plugins/card-action-bridge      # or <profile>/plugins/card-action-bridge
./post-install.sh
```

Local development (symlink, so edits are live after a restart):

```bash
git clone https://github.com/shijistar/hermes-card-action-bridge-plugin
ln -s "$PWD/hermes-card-action-bridge-plugin" ~/.hermes/profiles/<profile>/plugins/card-action-bridge
./post-install.sh --profile <profile>
```

`post-install.sh` is idempotent: it copies `config.example.toml` to `config.toml`
only when that file is missing, enables the plugin through the official
`plugins enable` path (which also clears a stale `plugins.disabled` entry), and
grants `allow_gateway_injection` — the capability that lets a plugin start a turn.
It does **not** edit your `config.toml` afterwards.

`plugins install` and a symlink occupy the same slot and are mutually exclusive:
remove one before creating the other.

## Configure

Copy `config.example.toml` to `config.toml` (the installer does that on first run)
and edit. Every option is commented in the example. The essentials:

```toml
[plugin]
enabled = true
language = "auto"          # en | zh-CN | zh-TW | zh-HK | auto

[security]
user_ids = ["d8ccd3g8"]     # user_id or union_id; empty + empty_allowlist="refuse" accepts nothing
chat_types = ["dm"]

[[actions]]
id = "check-now"
ack = { en = "Working on it…", "zh-CN" = "正在处理…" }
prompt = { en = "Run the SOUL consistency check now.", "zh-CN" = "现在执行 SOUL 一致性检查。" }
```

`ack` and `prompt` accept **two forms**: a literal string, or a table keyed by
language. Missing languages fall back `zh-HK → zh-TW → zh-CN → en`. Action text is
your content, so it lives only in your config — the plugin does not ship keys for
it. The plugin's own status replies (`denied`, `rate_limited`, …) ship in
`card_action_bridge/locales/*.json`.

`prompt` is what makes the agent run; without it the button only acknowledges.

### Language selection

| `language` | Behaviour |
| --- | --- |
| `en`, `zh-CN`, `zh-TW`, `zh-HK` | Always that language |
| `auto` (default) | The language the user actually writes in, sampled per session |

`auto` is independent of the Hermes UI language. The plugin samples the user's own
messages (`pre_llm_call`), classifies the script, and remembers the result per
session — persisted in plugin state, so a gateway restart does not lose it.
When nothing is remembered yet, the first click seeds the memory from the button's
own label (the `text` field of the button value); an empty label seeds nothing, and
a remembered language is never overwritten by a seed. Buttons on cards that do not
belong to a configured action never write language memory at all.

1. no CJK characters → `en`
2. any strong Cantonese character (唔 嘅 咗 哋 佢 …) → `zh-HK`
3. two or more weak Cantonese characters (冇 睇 咩 乜 咁 嘢) → `zh-HK`
4. any traditional-only character (這 說 國 們 …) → `zh-TW`
5. Chinese without variant evidence → keep the remembered value, else `zh-CN`

Switches between Chinese variants need two consecutive samples (a single quoted
sentence will not flip the UI); a switch between English and Chinese applies at
once. `CARD_ACTION_BRIDGE_LANGUAGE` overrides everything, per process.

Known limits: a Hong Kong user writing formal written Chinese (no Cantonese
characters) is classified `zh-TW`; Japanese text containing traditional-looking
characters may be classified `zh-TW`. Both only affect wording, never permissions.

### Card text

Cards are built by whoever sends them, not by this plugin. A sender that wants
localised card text can read the same memory:

```
~/.hermes/plugin-data/<plugin-namespace>/state.json
  "langs": { "lang:session:<session_id>": { "lang": "zh-CN", "ts": 1798765432 } }
```

## Security

- **Deny lists win** over allow lists; `chat_types` is checked before the chat and
  identity allowlists.
- `empty_allowlist = "refuse"` (default) means a fresh install accepts nothing.
- Optional time window (`[security.schedule]`) and card age (`[security.card_age]`).
  When `max_age_seconds > 0`, a card without a timestamp is refused.
- Per-chat rate limiting and a per-action dedupe window; a repeat click is
  answered ("already handling this click"), never silently dropped.
- **Disclosure**: `empty_allowlist = "allow"` together with `chat_types = ["group"]`
  means anyone who can see the card can start a tool-capable, billable turn. That
  combination is convenient on a private machine and dangerous anywhere else; a
  group deployment should set `user_ids` (and preferably `chat_ids`).
- No signature: the `ts` field is a claim by the sender, so card age only filters
  stale cards, not forged ones. See Roadmap.

## Limitations

1. Clicking while the agent is running does not reach this plugin: Hermes treats
   the click as typed input and interrupts the current turn. Card senders should
   put a `text` field in the button value so the interruption is self-describing.
2. Right after `/new` the click is refused until one message exists in the session
   (the gateway will not admit an injected turn into an empty session). You get a
   clear reply telling you to send a message first.
3. Dedupe and rate-limit counters live in memory; a gateway restart clears them.
   A click that arrives **while a turn is already running** is delivered to the
   agent as an interrupt message instead of reaching the plugin, so no ack is sent;
   clicks are handled while the agent is idle.
   A sample with no Chinese characters never overwrites a remembered Chinese
   language — injected system text also reaches the sampler.
   A click refused by the dedupe window still counts against `max_per_hour`, because
   the rate limit is evaluated first (a blocked click is still a click).
4. If a future Hermes release adds a built-in `/card` command, it shadows this
   plugin. The plugin logs a warning at startup in that case.
5. Language memory is keyed by session id; `/new` starts a fresh language memory.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Click does nothing at all | Check the gateway log for `Routing card action`. No line → the Feishu callback is not reaching Hermes. |
| "not configured correctly" | `config.toml` failed validation; the log names the key. |
| "installed but not enabled" | `enabled = false`, or the plugin is in `plugins.disabled`. Run `hermes plugins enable card-action-bridge`. |
| "Could not start a turn" | `allow_gateway_injection` is off, or the session has no committed message yet. Send a message, then click again. |
| Reply in the wrong language | `auto` samples the user's messages; check `language`, or set it explicitly. |

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
hermes plugins validate .     # loader fidelity, manifest, security scan
```

`tests/test_load_mode.py` reproduces Hermes' loader (namespace package, no
`sys.path` entry), so relative-import mistakes fail in CI rather than at runtime.

## Roadmap

- Signed button values (HMAC over `{action, ts, nonce}`) so a click cannot be
  replayed or forged. Today `ts` is only a freshness hint.
- Optional per-action language override, for cards that are always English.

## License

MIT — see [LICENSE](LICENSE).
