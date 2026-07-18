# Contributing

## Setup

```bash
uv sync                        # install deps into .venv
```

## The gate

Before opening a PR, the full gate must pass:

```bash
uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

`pre-commit` (`.pre-commit-config.yaml`) covers `ruff` lint/format plus a few hygiene
hooks only — it does not run `pytest` or `mypy`. The full gate above runs in CI on
every push/PR; run it manually before pushing. Run `uv run pre-commit install` once
to enable the git hook, or `uv run pre-commit run --all-files` to run it manually.

## Workflow

- Write tests first (TDD): a failing test before the implementation that makes it pass.
  Offline unit tests only — no real network calls or paid API keys required to run
  `pytest` by default; tests that need those are marked `@pytest.mark.live` and are
  excluded from the default run (see `pyproject.toml`'s `addopts`).
- Keep commits scoped and use a conventional-ish style, as seen in `git log`:
  `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`, `chore: ...`, `ci: ...`.
- Match the existing code style (`ruff format`, `ruff check`) and keep `mypy src` clean.

## Reporting issues

Please open an issue at
[github.com/maxboettinger/recipe-manager/issues](https://github.com/maxboettinger/recipe-manager/issues)
with steps to reproduce and, where relevant, the output of `recipes doctor`.
