# Noridoc: cli

Path: @/src/recipe_manager/cli

### Overview

Click command wiring for the `recipes` CLI. By design (see @/docs/superpowers/specs/2026-07-18-recipe-manager-design.md) this layer contains no business logic — it parses options, loads config, delegates to importers/exporters, and renders results.

### How it fits into the larger codebase

`main.py:cli` is the console-script entry point declared in @/pyproject.toml. Command modules attach themselves to the root group as an import side effect: the bottom of `main.py` imports `config_cmd`, `doctor_cmd`, `import_cmd`, and `keys_cmd` (with a `noqa` for the late import), and each module registers via `@cli.group(...)` / `@cli.command(...)` decorators at import time. `main.py` also owns the single shared Rich `Console` used by every module that prints, including @/src/recipe_manager/ui.py.

### Core Implementation

- `main.py` — root `click.group` with `-v/--verbose` (stored in `ctx.obj`) and `--version`; `handle_errors` decorator catches `RecipeManagerError`, prints a red one-liner, and exits 1. Unexpected exceptions are not caught here.
- `import_cmd.py` — the main workflow. `import hellofresh` accepts card IMAGES plus `--title` / `--url` / `--servings` / `--offline` / `--yes` / `--output` / `--no-open`; at least one of images, `--title`, or `--url` is required. `import url` takes one or more URLs with the shared `--yes` / `--output` / `--no-open`. Both funnel their `ImportOutcome` lists through the shared `_finish()` helper: print errors (and remember failure), print `outcome.hint` (dim line) if set — for both error and success outcomes — run `ui.confirm` per recipe, download photos for accepted recipes with a short-lived `httpx.Client`, call `export.paprika.build_archive`, and `open_in_paprika` unless `--no-open`. Any per-item error causes exit code 1 even when other items succeeded.
- `keys_cmd.py` — `keys set|list|path`. `set` prompts with `hide_input=True` (never echoed, never in shell history); `list` shows set/not-set only, never values. Key names are constrained to `config.KEY_ENV` (now `openrouter`, `mistral`, `brave`).
- `config_cmd.py` — `config get|set|path` over the `Config` dataclass fields; `set` coerces integers based on the current value's type and rejects bad input with `click.BadParameter`.
- `doctor_cmd.py` — readiness table over 4-tuples `(name, passed, detail, required)`. Required checks (Python >= 3.13, `zxingcpp` importable, OpenRouter key, config dir, hellofresh.de reachable via a live GET against `BASE` from @/src/recipe_manager/sources/hellofresh_web.py) render green ✓/red ✗ and a failure still exits 1. The Brave Search key check is `required=False`: missing renders a yellow ○ instead of red ✗ and never flips the overall `ok` flag or the exit code — it's advisory, pointing at `recipes keys set brave` to enable the online title-search fallback in @/src/recipe_manager/importers/hellofresh.py.

### Things to Know

- The construction `HelloFreshImporter(cfg, choose=ui.pick_candidate)` in `import_cmd.py` is where interactive candidate selection is injected; the importer's own default is "take the first candidate" (used by tests and non-interactive contexts).
- `--servings` falls back to `cfg.default_servings` when omitted (`servings or cfg.default_servings`).
- `_finish()` is the only place recipes cross from the import side to the export side, preserving the layering invariant that importers never touch Paprika code.
- `doctor` performs real network I/O; it is the only command besides imports that does.
- `doctor`'s `required` flag is what separates hard failures (exit 1) from advisory checks (Brave key); adding a future optional check means appending a 4-tuple with `required=False`, not a new code path.

Created and maintained by Nori.
