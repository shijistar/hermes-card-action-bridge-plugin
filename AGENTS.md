# AGENTS.md

Working guide for humans and AI agents contributing to **hermes-card-action-bridge-plugin** —
a Hermes plugin that turns a Feishu interactive-card button click into an acknowledgement,
and, when the action carries a prompt, into a real agent turn in the same session.

## Modules

| Path                    | What it is                                                        | Key files                                                        |
| ----------------------- | ----------------------------------------------------------------- | ---------------------------------------------------------------- |
| repo root               | Hermes plugin package: manifest, entry point                      | `plugin.yaml`, `__init__.py`                                      |
| `card_action_bridge/`   | Implementation modules, layered bottom-up (no import cycles)       | `config.py`, `handler.py`, `policy.py`, `actions.py`, `memory.py` |
| `card_action_bridge/locales/` | Status replies (`en`, `zh-CN`, `zh-TW`, `zh-HK`)             | `en.json`, `zh-CN.json`, `zh-TW.json`, `zh-HK.json`               |
| `card_action_bridge/data/`    | Character tables for language classification                | `zh_variants.json`                                               |
| `tests/`                | pytest suites plus the isolated loader probe                       | `test_*.py`, `load_probe.py`, `support.py`                        |

The repository root **is** the plugin package (`plugin.yaml` + `__init__.py` live there), so
`hermes plugins install` clones everything it needs. Hermes loads `__init__.py` through
`spec_from_file_location`, which is why the import rule below is absolute.

## Directory layout

```
hermes-card-action-bridge-plugin/
├── AGENTS.md                     # this file
├── CHANGELOG.md                  # version history (## <version> — YYYY-MM-DD)
├── README.md                     # project overview
├── PLUGIN.md                     # pipeline, config reference, host contract
├── after-install.md              # follow-up steps shown by `hermes plugins install`
├── __init__.py                   # thin entry point: delegates to card_action_bridge.bootstrap
├── plugin.yaml                   # name, version, hooks, platform support
├── config.example.toml           # template; every option carries a comment
├── config.toml                   # local, gitignored; never edited by the plugin
├── post-install.sh               # idempotent installer
├── requirements-dev.txt          # pytest only
├── card_action_bridge/
│   ├── bootstrap.py              # register(): /card command + pre_llm_call hook
│   ├── config.py                 # TOML parsing, validation, hot reload
│   ├── handler.py                # the click pipeline and the replies
│   ├── policy.py                 # allowlists, schedule, card age
│   ├── actions.py                # rate limiter, dedupe store, action matching
│   ├── memory.py                 # per-session language memory, injection fingerprints
│   ├── langdetect.py             # script / variant / Cantonese classification
│   ├── i18n.py                   # locale loading and text resolution
│   ├── locales/                  # status replies, one file per language
│   └── data/zh_variants.json     # generated from Unihan (see below)
└── tests/                        # pytest + the subprocess loader probe
```

`card_action_bridge/data/zh_variants.json` is **generated**, not hand-edited: the traditional-only
character set comes from Unihan's `kSimplifiedVariant`. Regenerating it is a data change — commit
it on its own so the diff is reviewable.

## Build & test

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q                      # all suites
hermes plugins validate .                # manifest, hooks, isolated register(), security scan
bash -n post-install.sh                  # script syntax
```

- `tests/conftest.py` puts the repository root on `sys.path` so `from card_action_bridge import …`
  resolves. That convenience is exactly why the loader gate cannot run in-process.
- `tests/test_load_mode.py` runs `tests/load_probe.py` under `python -I`: no cwd, no `PYTHONPATH`,
  the plugin loaded the way Hermes loads it. It fails on an absolute import. **Never weaken it** —
  it is the only check that catches an import bug before the gateway does.
- `hermes plugins validate .` prints an informational note about `ctx.post_message()` being
  loop-bound; that is not a failure.

## Versioning rules

This project tracks **one** module version. There is no second copy of it anywhere:

| Place         | Field     |
| ------------- | --------- |
| `plugin.yaml` | `version` |

Read the current version from that field; this table records *where* a version lives, not what it
is. Mirroring the number into the README only adds a second place to forget.

`CHANGELOG.md` uses **version headings** (`## 0.1.0 — 2026-11-29`), and each heading owns the
changes released under that version. A version heading is written once, when the release is cut;
later work goes under a new heading.

## Mandatory rules

### 1. Unit tests are required

Every **new feature** or **bug fix** MUST ship with tests covering the changed behavior:

- Pick the suite by concern: `test_handler.py` (pipeline), `test_policy.py` (gates),
  `test_config.py` (parsing/validation/hot reload), `test_memory.py` (language memory),
  `test_i18n.py`, `test_langdetect.py`, `test_actions.py`.
- A change to how the plugin is loaded, or to the package layout, MUST keep
  `tests/test_load_mode.py` meaningful (see above).
- A refusal path (`denied`, `rate_limited`, `card_expired`, `in_progress`, `not_configured`) is a
  behavior; changing one requires updating the test that asserts the reply, not just the code.

Do not merge a change whose tests do not pass locally.

### 2. Version bumps + CHANGELOG updates are required

Any **new feature or behavior change** MUST:

1. bump `version` in `plugin.yaml`;
2. add or extend a `## <version> — YYYY-MM-DD` entry in `CHANGELOG.md` using the
   [Keep a Changelog](https://keepachangelog.com/) sections (`Added`, `Changed`, `Fixed`,
   `Removed`) — several changes on the same date share one heading.

Pure documentation or refactor changes that do not alter behavior do not require a version bump;
a CHANGELOG entry is still encouraged when the change is user-visible.

### 2.1 A version tag for every release

Every version bump MUST also create a git tag `v<version>` (for example `v0.1.0`) on the merge
commit in `master`, so each published version is addressable:

- The value comes from `plugin.yaml`.
- **Create the tag on `master` after the PR is merged**, never on the feature branch. Workflow:
  push the feature branch → open the PR → wait for the merge → checkout `master` → pull → tag the
  merge commit → push the tag.
- If a tag with that name already exists (rebase, re-published same version), replace it: delete
  the old tag and re-create it on the new commit. Tag replacement is allowed; force-pushing
  branches is not.
- One module means one tag per version. There is no separate module tag
  (`plugin@<version>`) and no date tag: the changelog heading is the release name, the tag is the
  pointer.

### 2.2 GitHub releases are required with the tag

A version tag without a release is an incomplete release — the changelog entry stays invisible on
the repository's Releases page. Create both, on `master`, after the merge:

| Field              | Value                                                              |
| ------------------ | ------------------------------------------------------------------ |
| tag                | `v<version>`; it must already exist, which `--verify-tag` enforces |
| name               | the tag itself, e.g. `v0.1.0`                                      |
| body               | that version's `CHANGELOG.md` section without its heading, plus the compare link |
| draft / prerelease | `false`                                                            |

```bash
# notes/v$VERSION.md holds the changelog section for that version, heading removed
gh release create "v$VERSION" --title "v$VERSION" --notes-file "notes/v$VERSION.md" --verify-tag
```

The compare link points at the **previous version that has a tag**, not at the previous changelog
heading — a compare against a missing tag renders as an error.

```
**Full Changelog**: https://github.com/shijistar/hermes-card-action-bridge-plugin/compare/v<PREV>...v<CURRENT>
```

The oldest release has no predecessor: omit the link rather than comparing against the first
commit, which would list the entire history.

Verify every release afterwards; a wrong `name` or an accidental draft is only visible from the API:

```bash
gh release view "v$VERSION" --json tagName,name,isDraft,isPrerelease
```

`name` MUST equal the tag, and neither flag may be `true`.

#### Re-pointing a release

A re-pointed tag must not leave a stale release behind. Delete the release first —
`--cleanup-tag=false` keeps the tag alive for the re-point — then recreate both:

```bash
gh release delete "v$VERSION" --yes --cleanup-tag=false
git tag -d "v$VERSION"
git push origin ":refs/tags/v$VERSION"
git tag "v$VERSION" <new-commit>
git push origin "v$VERSION"
gh release create "v$VERSION" --title "v$VERSION" --notes-file "notes/v$VERSION.md" --verify-tag
```

If only the notes changed and the tag still points at the right commit, skip the tag steps:

```bash
gh release edit "v$VERSION" --notes-file "notes/v$VERSION.md"
```

### 3. Language: English for docs, code comments, and commits

All of the following MUST be written in English:

- **Documentation**: every `.md` file (AGENTS.md, CHANGELOG.md, README.md, PLUGIN.md,
  after-install.md) and the comments in `config.example.toml`.
- **Code comments**: inline comments and docstrings.
- **Commit messages**: subject and body, including PR titles and bodies.

Three exceptions, and only these:

1. `card_action_bridge/locales/zh-*.json` — localized status replies.
2. **User-facing example text** — e.g. the Chinese `ack`/`prompt` samples in
   `config.example.toml`, which exist to show operators what a bilingual action looks like.
3. **Test fixtures** — CJK samples in `test_langdetect.py` / `test_handler.py` are the input the
   classifier is tested against; escaping them would make the tests unreadable.

## Git workflow

- Branch convention: `feat/<slug>` or `fix/<slug>` from the latest `master`. The default branch is
  `master`; never commit directly to it.
- Commit style: conventional commits — `feat:`, `fix:`, `docs:`, `refactor:`, `chore:`, optionally
  scoped like `fix(handler):`.
- Push the feature branch and let the maintainer review it before opening a PR. PR titles and
  bodies are English.
- **Delete the remote branch only after the release lands** — the PR is merged and the version's
  tag (plus its release) exists on `origin`. While the work is tag-less the branch is the only
  pointer to it.

  ```bash
  git push origin --delete "<branch>"   # confirm with: git ls-remote --heads origin "<branch>"
  ```

- Never force-push, never rewrite public history. Prefer `revert` over `reset --hard`.

## Safety first

This plugin decides whether a click may start an agent turn. Keep these invariants on every change:

1. **Relative imports only.** Hermes loads `__init__.py` through `spec_from_file_location` without
   adding the plugin directory to `sys.path`. `tests/test_load_mode.py` enforces it.
2. **No third-party runtime dependencies.** `tomllib`, `json` and `zoneinfo` are enough; declaring
   dependencies makes non-interactive `plugins install --enable` fail closed.
3. **The plugin never edits the user's `config.toml`.** `post-install.sh` copies the example once;
   after that only the operator edits it.
4. **Config changes go through Hermes' own entry points** — `hermes config set` and
   `hermes plugins enable` — never by rewriting `config.yaml`.
5. **The allowlists cannot be bypassed by button payloads.** Deny lists win over allow lists;
   `chat_types` and `empty_allowlist` are evaluated only from the click's `source`, never from the
   card's JSON.
6. **Fail closed.** An empty chat type is treated as `group`, an unreadable config refuses the
   click, a malformed `allow_hours`/`timezone` is rejected at load time instead of silently
   widening the window.
7. **Every refusal is visible** unless the config explicitly asks for silence
   (`outside_hours = "silent"`, or an action id that is not ours). "Nothing happened" is the bug
   this project exists to fix.
8. **Unknown action ids stay silent** — other people's cards must not produce replies, and must
   never write language memory.
9. **No secrets in logs.** Payloads log at `debug` and are truncated; `info` records only the
   action tag, chat id and outcome.

## New config option checklist

Adding an option means all five, or it is not done:

1. a field in the relevant dataclass (`config.py`) with a default;
2. validation in `parse()` with an actionable problem message;
3. a **commented** entry in `config.example.toml` (state the default and the failure mode);
4. wiring in the code path that reads it;
5. tests: parsing, default, and the behavior change.

## Style

- Small modules; pure functions in `policy.py` / `actions.py`, side effects in `handler.py` /
  `bootstrap.py`.
- Log at `info` for decisions and `debug` for payloads. Never log full message bodies at `info`.
- A reply is a locale key, not a literal: add the key to all four locale files, then call
  `i18n.t(key, lang)`.

## Testing notes

- Tests use the doubles in `tests/support.py` (`FakeContext`, `FakeState`, `FakeSource`).
- Time and language behavior is driven by injected `clock` callables — never sleep.
- The language tables load once per process; a test that mutates them must restore them.
