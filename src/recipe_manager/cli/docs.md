# Noridoc: cli

Path: @/src/recipe_manager/cli

### Overview

Click command wiring for the `recipes` CLI. By design (see @/docs/superpowers/specs/2026-07-18-recipe-manager-design.md) this layer contains no business logic — it parses options, loads config, delegates to importers/exporters, and renders results.

### How it fits into the larger codebase

`main.py:cli` is the console-script entry point declared in @/pyproject.toml. Command modules attach themselves to the root group as an import side effect: the bottom of `main.py` imports `config_cmd`, `doctor_cmd`, `import_cmd`, and `keys_cmd` (with a `noqa` for the late import), and each module registers via `@cli.group(...)` / `@cli.command(...)` decorators at import time. The single shared Rich `Console` used by every module that prints (including @/src/recipe_manager/ui.py) lives in @/src/recipe_manager/console.py; `main.py` only imports it (`from recipe_manager.console import console`), it does not own it.

### Core Implementation

- `main.py` — root `click.group` with `-v/--verbose`, `--json`, and `--version`. Both flags belong to the group, not the subcommands, so they must precede the subcommand name (`recipes --json import hellofresh ...`, `recipes --json doctor`). `ctx.obj` is `{"verbose": bool, "json": bool}`; subcommands read `json` back out via `click.get_current_context().obj.get("json")`. `handle_errors` decorator wraps every command and catches both `RecipeManagerError` and unexpected `Exception`s (still re-raising `SystemExit`/`click.exceptions.Abort`/`click.ClickException` untouched), then exits 1. Rendering branches on `click.get_current_context(silent=True)` and `ctx.obj.get("json")`: under `--json` it emits `click.echo(json.dumps({"ok": False, "error": ...}))` (unexpected exceptions get `f"{type(exc).__name__}: {exc}"` as the message) so a failure anywhere in a command — not just the happy-path payload — still honors the "one JSON object on stdout" contract even when `-v` is set; otherwise it prints the pre-existing red one-liner via the shared `console`. A `None`/context-less `ctx` (e.g. calling the decorated function directly in a test) is treated as non-JSON. The verbose traceback (`console.print_exception()`) is printed only when `-v` is set AND `--json` is not set.
- `import_cmd.py` — the main workflow. `import hellofresh` accepts card IMAGES plus `--title` / `--url` / `--servings` / `--offline` / `--yes` / `--output` / `--no-open`; at least one of images, `--title`, or `--url` is required. `--servings` is `click.IntRange(2, 4)` — out-of-range values fail fast with Click's own exit-2 error before reaching the importer; omitting it still falls back to `cfg.default_servings`. `import url` takes one or more URLs with the shared `--yes` / `--output` / `--no-open`. Both funnel their `ImportOutcome` lists through the shared `_finish()` helper, which branches on `as_json`:
  - Interactive mode prints errors and hints. Users can accept, edit or skip each recipe. A skip alone exits successfully.
  - JSON mode accepts recipes without prompts, selects the first search result and emits one object with `archive` and ordered `outcomes`. Each outcome includes `source_ref`, `status`, `title`, `error` and `hint`. Only JSON mode builds these records.
  - Both modes create one HTTP client for photos only when an accepted recipe has an image URL. A failed download leaves that recipe in the archive without a photo. If no recipes remain, the command writes no archive and reports `archive: null` in JSON. Otherwise it opens the archive unless the user supplied `--no-open`. Any import error sets exit code 1, even if other recipes succeeded.
- `keys_cmd.py` — `keys set|list|path`. `set` prompts with `hide_input=True` (never echoed, never in shell history); `list` shows set/not-set only, never values. Key names are constrained to `config.KEY_ENV`, which as of v1.2.0 is just `openrouter` and `brave` (the unused `mistral` entry was dropped — the tool never had a Mistral integration).
- `config_cmd.py` — `config get|set|path` over the `Config` dataclass fields; `set` coerces integers based on the current value's type, rejects bad input with `click.BadParameter`, and echoes the coerced value back (not the raw string argument) so e.g. `config set default_servings 3` confirms `3`, not `"3"`.
- `doctor_cmd.py` — readiness checks as 4-tuples `(name, passed, detail, required)` (Python >= 3.13, `zxingcpp` importable, OpenRouter key, config dir, hellofresh.de reachable via a live GET against `BASE` from @/src/recipe_manager/sources/hellofresh_web.py, plus the advisory Brave key check). The config-dir check (`_check_config_dir`) is a real writability probe — it creates the directory if missing, writes and deletes a `.doctor-probe` file, and reports `False` with the `OSError` detail on failure — rather than always passing. The checks list and `required`-drives-exit-code logic run identically regardless of `--json`; only rendering differs — normal mode builds a rich `Table` via the `_symbol(passed, required)` helper (green ✓/red ✗/yellow ○) and prints it via `console`, `--json` mode instead emits one `click.echo(json.dumps({"ok": bool, "checks": [{"name", "passed", "required", "detail"}, ...]}))`.

### Things to Know

- Click registers commands at startup. Import and doctor callbacks load their network, image and parsing libraries on demand. Help and configuration commands avoid loading those dependencies.
- The interactive HelloFresh command supplies `ui.pick_candidate`. JSON uses the importer's default selection.
- `_finish()` is the only place recipes cross from the import side to the export side, preserving the layering invariant that importers never touch Paprika code.
- `doctor` performs real network I/O; it is the only command besides imports that does.
- `doctor`'s `required` flag is what separates hard failures (exit 1) from advisory checks (Brave key); adding a future optional check means appending a 4-tuple with `required=False`, not a new code path.
- `_finish()` asserts `outcome.recipe is not None` right before an accepted outcome is exported, making explicit the `ImportOutcome` invariant (see @/src/recipe_manager/docs.md) that exactly one of `recipe`/`error` is ever set. If a future importer change ever produced an outcome with neither set, this now fails fast with `AssertionError` in `_finish()` instead of misbehaving silently downstream.

Created and maintained by Nori.
