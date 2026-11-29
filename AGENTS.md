# AGENTS.md — working on this repository

## Language

Code, comments, docstrings, docs, commit messages and PR text are **English**.
Chinese appears only inside `locales/zh-*.json` and in user-facing example text.

## Invariants

1. **Relative imports only.** Hermes loads `__init__.py` through
   `spec_from_file_location` without adding the plugin directory to `sys.path`.
   `tests/test_load_mode.py` runs the real loader in an isolated interpreter
   (`python -I`, so the repo root is not importable); never weaken it — an
   in-process test cannot catch this because conftest puts the repo on `sys.path`.
2. **No third-party runtime dependencies.** `tomllib`, `json`, `zoneinfo` are
   enough. Declaring dependencies makes non-interactive `plugins install --enable`
   fail closed.
3. **The plugin never edits the user's `config.toml`.** `post-install.sh` copies
   the example once, then only the operator edits it.
4. **Every refusal is visible** unless the config explicitly asks for silence
   (`outside_hours = "silent"`, or an action id that is not ours). "Nothing
   happened" is the bug this project exists to fix.
5. **Unknown action ids stay silent** — other people's cards must not produce
   replies.

## Before committing

```bash
python -m pytest -q                     # all tests
hermes plugins validate .               # manifest, hooks, loader, security scan
bash -n post-install.sh                 # script syntax
```

`hermes plugins validate .` also reports an informational note about
`ctx.post_message()` being loop-bound; it is not a failure.

## Style

- Small modules, pure functions in `policy.py` / `actions.py`, side effects in
  `handler.py` / `bootstrap.py`.
- Log at `info` for decisions and `debug` for payloads; never log full message
  bodies at `info`.
- New config options need: a dataclass field, a default, validation, a commented
  entry in `config.example.toml`, and a test.

## Testing notes

- Tests use `tests/support.py` doubles (`FakeContext`, `FakeState`, `FakeSource`).
- Language/time behaviour is driven by injected `clock` callables; never sleep.
- The language tables load once per process; tests that need a clean slate should
  not mutate them.
