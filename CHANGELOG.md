# Changelog

## 0.1.0 — 2026-11-29

First release.

### Added

- `/card` command that handles Feishu interactive-card button clicks: matches a
  configured action, replies an acknowledgement, and injects a prompt so the agent
  starts a turn in the same session.
- Config-driven actions (`[[actions]]`, order preserved) with per-action `ack`,
  `prompt`, `enabled` and `dedupe_seconds`. `ack`/`prompt` accept a literal string
  or a per-language table.
- Allowlists: chat ids, user ids (`user_id` / `union_id`, plus `open_id` when the
  app cannot see tenant ids), deny lists, chat types, and `empty_allowlist`.
- Time window (`[security.schedule]`) with overnight ranges and timezone, plus
  card age (`[security.card_age]`).
- Per-chat hourly rate limiting and per-action dedupe; repeats are answered with
  "already handling this click".
- `auto` language: samples the user's own messages per session, classifies
  English / simplified / traditional / Cantonese with character tables, debounces
  variant switches, and persists the result in plugin state.
- Localised status replies in `en`, `zh-CN`, `zh-TW`, `zh-HK`.
- `post-install.sh` (idempotent), `config.example.toml` with a comment per option,
  and a CI workflow.

### Known limitations

- A click during a running turn never reaches the plugin (Hermes treats it as typed
  input); card senders should carry a `text` field for that case.
- Right after `/new`, a click is refused until one message exists in the session.
- Dedupe and rate-limit counters are in memory and reset with the gateway.
- No signature: `ts` only filters stale cards.
