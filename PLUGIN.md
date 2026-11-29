# PLUGIN.md — how card-action-bridge works

Technical companion to [README.md](README.md). Read this before changing behaviour.

## Module map

```
__init__.py                  register(ctx) → imports bootstrap inside the function
card_action_bridge/
  bootstrap.py               wiring: config store, language memory, /card, sampler hook
  config.py                  TOML parse/validate, hot reload (mtime+size), dataclasses
  handler.py                 the click pipeline (see below)
  policy.py                  allowlist, time window, card age — pure functions
  actions.py                 payload → action id, dedupe store, rate limiter
  i18n.py                    plugin catalog (locales/*.json) + ack/prompt resolver
  langdetect.py              script classification for `auto`
  memory.py                  per-session language memory + injection fingerprints
  data/zh_variants.json      traditional-only / Cantonese character tables
  locales/{en,zh-CN,zh-TW,zh-HK}.json
```

Hard rule: **relative imports only**. Hermes loads `__init__.py` with
`spec_from_file_location` and does not add the plugin directory to `sys.path`, so
`from card_action_bridge import …` fails in production even though pytest accepts
it. `tests/test_load_mode.py` reproduces the loader to keep that honest.

## Click pipeline (`handler.py`)

Order matters; each step answers "may this click proceed?":

| # | Step | Failure behaviour |
| - | ---- | ----------------- |
| 1 | Parse `/card <tag> {json}` | silent + debug log |
| 2 | Match action id (`value_key`, else any string value) | no actions configured → ERROR + `not_configured`; unknown id → silent (and no language memory is written) |
| 3 | `[plugin] enabled` | `disabled` reply + info log |
| 4 | `action.enabled` | silent + info log |
| 5 | Allowlists (`deny_*` → `chat_types` → `chat_ids` → `user_ids` → `empty_allowlist`) | `denied` reply |
| 6 | Time window | `outside_hours` reply, or silent when configured so |
| 7 | Card age | `card_no_ts` / `card_expired` reply |
| 8 | Hourly rate limit | `rate_limited` reply |
| 9 | Dedupe claim | `in_progress` reply |
| 10 | `prompt` → `inject_message` | on refusal: release the dedupe slot, `inject_failed` reply |
| 11 | `ack` reply | only after a successful injection (no "working on it" followed by a failure) |

`return None` always: a plugin command that returns a string would be sent as a
second reply by the host. Any exception releases the dedupe slot and replies once.

## Text resolution (`i18n.py`)

- Plugin status text: `locales/<lang>.json`, keys `bridge.<name>`; fallback
  `zh-HK → zh-TW → zh-CN → en`; a missing key is logged once and returned verbatim
  so the bug is visible.
- Action text (`ack`/`prompt`): literal string, or `{lang: text}` table with the
  same fallback chain, then `en`, then the first key in sorted order + WARNING.
  Unknown language keys are a config error at load time, not at click time.

`locales/` deliberately does **not** declare `provides_locales`: Hermes' core
catalog only accepts `locales/<id>.yaml`, warns about every unknown key, and shares
a namespace with UI strings where the last registration wins.

## Language memory (`memory.py`)

Hermes stores no per-session language, so the plugin keeps its own:

- `pre_llm_call` samples `user_message` (flattened for multimodal turns), only for
  `platform == "feishu"` and only for top-level turns (`parent_session_id` empty);
- the plugin's own injected prompt comes back through the same hook, so injection
  records `sha1(text)` (TTL 2 min, 20 entries) and the sampler skips a match;
- state key `langs` holds `{"lang:session:<id>": {lang, ts, cand, count}}`; the hot
  path reads an in-process dict, writes at most hourly or on change, and trims to
  500 entries / 30 days;
- switching between Chinese variants needs two samples of the same variant with no
  other Chinese variant in between; samples with no Chinese characters neither count
  nor reset the candidate, and never displace a remembered Chinese language (see
  below).

## Language resolution order

A sample that contains no Chinese never displaces a remembered Chinese language
(injected English system text reaches `pre_llm_call` too); only a fresh session or a
remembered `en` can answer in English.

`language()` runs **after** the action matched, so a card we do not own can never
write language memory. Order: `CARD_ACTION_BRIDGE_LANGUAGE` → `config.language` →
remembered session value → button-label seed (only when the label is non-empty) →
`en`.

## Config validation

`config.py` collects **all** problems instead of failing on the first one, so a
single click reports everything at once. What happens to a bad config depends on why
it is bad:

| Situation | Behaviour |
| --- | --- |
| file unreadable (transient: atomic save, network mount) | keep the live config and retry on the next click |
| TOML syntax error | keep the live config, log the error; the file is re-read after the next edit |
| parses but fails validation (bad value, blank id, malformed window) | the click is refused with `not_configured`, every problem is logged — an edit that did not validate must not stay silently half-applied |
| never loaded successfully | clicks are refused with `not_configured` |

## Tests

| File | Covers |
| ---- | ------ |
| `test_config.py` | valid/invalid config, duplicate ids, unknown keys, hot reload, last-good retention |
| `test_policy.py` | deny wins, chat types, empty allowlist, overnight window, card age |
| `test_actions.py` | payload matching, dedupe claim/release/expiry, rate limiter |
| `test_i18n.py` | locale key parity, fallback chain, ack/prompt resolution |
| `test_langdetect.py` | en / zh-CN / zh-TW / zh-HK tiers, ambiguous input |
| `test_memory.py` | debounce, script switch, persistence, TTL, fingerprints |
| `test_handler.py` | every pipeline branch, including injection failure and dedupe release |
| `test_hook.py` | sampler filters, multimodal input, injected-prompt suppression |
| `test_load_mode.py` | Hermes loader fidelity (no `sys.path` mutation) |
