# Noridoc: cli

Path: @/src/recipe_manager/cli

### Overview

Click command wiring for the `recipes` CLI. By design (see @/docs/superpowers/specs/2026-07-18-recipe-manager-design.md) this layer contains no business logic — it parses options, loads config, delegates to importers/exporters, and renders results.

### How it fits into the larger codebase

`main.py:cli` is the console-script entry point declared in @/pyproject.toml. Command modules attach themselves to the root group as an import side effect: the bottom of `main.py` imports `config_cmd`, `doctor_cmd`, `import_cmd`, and `keys_cmd` (with a `noqa` for the late import), and each module registers via `@cli.group(...)` / `@cli.command(...)` decorators at import time. `main.py` also owns the single shared Rich `Console` used by every module that prints, including @/src/recipe_manager/ui.py.

### Core Implementation

- `main.py` — root `click.group` with `-v/--verbose`, `--json`, and `--version`. Both flags belong to the group, not the subcommands, so they must precede the subcommand name (`recipes --json import hellofresh ...`, `recipes --json doctor`). `ctx.obj` is `{"verbose": bool, "json": bool}`; subcommands read `json` back out via `click.get_current_context().obj.get("json")`. `handle_errors` decorator wraps every command and catches both `RecipeManagerError` and unexpected `Exception`s (still re-raising `SystemExit`/`click.exceptions.Abort`/`click.ClickException` untouched), then exits 1. Rendering branches on `click.get_current_context(silent=True)` and `ctx.obj.get("json")`: under `--json` it emits `click.echo(json.dumps({"ok": False, "error": ...}))` (unexpected exceptions get `f"{type(exc).__name__}: {exc}"` as the message) so a failure anywhere in a command — not just the happy-path payload — still honors the "one JSON object on stdout" contract even when `-v` is set; otherwise it prints the pre-existing red one-liner via the shared `console`. A `None`/context-less `ctx` (e.g. calling the decorated function directly in a test) is treated as non-JSON. The verbose traceback (`console.print_exception()`) is printed only when `-v` is set AND `--json` is not set.
- `import_cmd.py` — the main workflow. `import hellofresh` accepts card IMAGES plus `--title` / `--url` / `--servings` / `--offline` / `--yes` / `--output` / `--no-open`; at least one of images, `--title`, or `--url` is required. `--servings` is `click.IntRange(2, 4)` — out-of-range values fail fast with Click's own exit-2 error before reaching the importer; omitting it still falls back to `cfg.default_servings`. `import url` takes one or more URLs with the shared `--yes` / `--output` / `--no-open`. Both funnel their `ImportOutcome` lists through the shared `_finish()` helper, which branches on `as_json`:
  - **Normal mode:** print errors (and remember failure), print `outcome.hint` (dim line) if set — for both error and success outcomes — run `ui.confirm` per recipe, download photos for accepted recipes with a short-lived `httpx.Client`, call `export.paprika.build_archive`, print the `✓ N Rezept(e) → path` line, and `open_in_paprika` unless `--no-open`.
  - **`--json` mode:** all rich `console` output is suppressed. Confirmation is skipped — any outcome with a recipe is accepted directly, so `ui.confirm()` is never invoked (its preview always renders through rich, even under `assume_yes=True`, which is why it can't just be called with `assume_yes`). `import_hellofresh` also swaps the candidate picker: `choose=(lambda candidates: candidates[0])` instead of `ui.pick_candidate`, so multi-match HelloFresh lookups take the first candidate silently instead of prompting. `open_in_paprika` still runs unless `--no-open` — JSON mode does not imply it. At the end, exactly one JSON object goes to stdout via `click.echo(json.dumps(...))` (not the rich `console`, so it's uncolored and pipe-safe): `{"archive": str(path) | null, "outcomes": [{"source_ref", "status": "imported"|"error", "title", "error", "hint"}, ...]}`.
  - Exit codes are unchanged either way: any error/skip outcome still causes exit 1.
- `keys_cmd.py` — `keys set|list|path`. `set` prompts with `hide_input=True` (never echoed, never in shell history); `list` shows set/not-set only, never values. Key names are constrained to `config.KEY_ENV` (now `openrouter`, `mistral`, `brave`).
- `config_cmd.py` — `config get|set|path` over the `Config` dataclass fields; `set` coerces integers based on the current value's type and rejects bad input with `click.BadParameter`.
- `doctor_cmd.py` — readiness checks as 4-tuples `(name, passed, detail, required)` (Python >= 3.13, `zxingcpp` importable, OpenRouter key, config dir, hellofresh.de reachable via a live GET against `BASE` from @/src/recipe_manager/sources/hellofresh_web.py, plus the advisory Brave key check). The checks list and `required`-drives-exit-code logic run identically regardless of `--json`; only rendering differs — normal mode builds a rich `Table` (green ✓/red ✗/yellow ○ symbols) and prints it via `console`, `--json` mode instead emits one `click.echo(json.dumps({"ok": bool, "checks": [{"name", "passed", "required", "detail"}, ...]}))`.

### Things to Know

- The construction `HelloFreshImporter(cfg, choose=...)` in `import_cmd.py` is where candidate selection is injected: `ui.pick_candidate` (interactive prompt) normally, or `lambda candidates: candidates[0]` under `--json` — the importer's own built-in default is likewise "take the first candidate" (used by tests and other non-interactive contexts).
- `_finish()` is the only place recipes cross from the import side to the export side, preserving the layering invariant that importers never touch Paprika code.
- `doctor` performs real network I/O; it is the only command besides imports that does.
- `doctor`'s `required` flag is what separates hard failures (exit 1) from advisory checks (Brave key); adding a future optional check means appending a 4-tuple with `required=False`, not a new code path.

Created and maintained by Nori.
