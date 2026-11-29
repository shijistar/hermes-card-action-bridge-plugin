# Changelog

All notable changes to this plugin are documented here. Headings are dates
(`## YYYY-MM-DD`), matching the release tags; the plugin version lives in
`plugin.yaml` and is not repeated here.

## 2026-11-29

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

### Fixed

- An empty button label no longer seeds the session language as English, and the
  language is resolved only after a click matches a configured action, so foreign
  cards cannot write language memory.
- A no-Chinese sample no longer flips a remembered Chinese session to English; one
  injected English notification used to pin a session to English for 30 days.
- A transient config read failure (editor atomic save, network mount) keeps the last
  valid configuration instead of refusing every click.
- `dedupe_seconds` longer than one hour is no longer silently capped at an hour.
- Malformed `allow_hours` and unknown `timezone` values are rejected at load time
  instead of failing every click / silently using the wrong zone.
- A broken action no longer disables the whole plugin: it is dropped with an ERROR
  while its siblings keep working.
- The loader test now runs in an isolated interpreter, so an accidental absolute
  import fails in CI instead of only in production.
- A refused `/card` registration (built-in shadowing) is logged as a warning instead
  of claiming success, and the declared `pre_llm_call` hook is wired regardless.
- Error replies follow the resolved language, and a dropped reply is logged.
- An empty `timezone` (and an unknown one) now evaluates `allow_hours` in the host's
  timezone instead of UTC.
- A blank allowlist entry is reported as a configuration error instead of being
  dropped, which could silently empty the list and widen access.
- A language table whose entries are all empty is rejected, a non-table section such
  as `security = false` is reported instead of ignored, and a non-finite `ts` is
  refused.
- A config that becomes unreadable mid-life is retried on the next click instead of
  staying stale until the file is edited again.
- A dedupe slot is released only by the click that claimed it.
- Expired language memory no longer seeds the debounce counters of a new sample.
- `post-install.sh` no longer mistakes a default Hermes home for a profile home.
- Dedupe ownership tokens are unique per claim, so a wall clock that steps backwards
  can no longer let a stale click free a newer click's slot.
- A false-valued `plugin` or `actions` key is reported as a type error instead of
  being folded into an empty default.

### Known limitations

- A click during a running turn never reaches the plugin (Hermes treats it as typed
  input); card senders should carry a `text` field for that case.
- Right after `/new`, a click is refused until one message exists in the session.
- Dedupe and rate-limit counters are in memory and reset with the gateway.
- No signature: `ts` only filters stale cards.
