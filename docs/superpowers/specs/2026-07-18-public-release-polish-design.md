# Public-Release Polish (v1.2.0) — Design Spec

Date: 2026-07-18
Status: Approved by Max (license: MIT; target: GitHub + PyPI; full sweep; scrub
HelloFresh example images from history before first push)

## Purpose

Take recipe-manager from "works on Max's machine" to a public, installable,
CI-tested 1.2.0 release: implement every open backlog item and deferred review
finding, adopt modern Python tooling, and publish to GitHub with a PyPI
trusted-publishing pipeline.

## Decisions

| Decision | Choice |
|---|---|
| License | MIT, © 2026 Max Boettinger |
| Distribution | PyPI `recipe-manager` (name verified free 2026-07-18) + public GitHub repo `maxboettinger/recipe-manager` |
| Version | 1.2.0 (1.0.0 = v1, 1.1.0 = Brave fallback; CHANGELOG backfills all three, same date) |
| HelloFresh content | `examples/` card photos scrubbed from git history via `git-filter-repo` before first push; kept locally untracked+gitignored; tests referencing them skip when absent. Text fixtures in `tests/fixtures/` stay (trimmed page extracts). |
| Type checker | mypy (pragmatic strictness, `mypy src`), `py.typed` shipped |
| Formatting/lint | `ruff format` adopted; lint select extended to `E,F,I,UP,B,SIM,C4,RUF` |
| Hooks | pre-commit with ruff + ruff-format + basic hygiene hooks |
| CI | GitHub Actions: uv, Python 3.13, ruff check + format --check, mypy, pytest (live tests deselected by marker) |
| Publishing | `release.yml` on `v*` tags → `uv build` + PyPI trusted publishing (OIDC, environment `pypi`) + GitHub Release. One-time manual step for Max: register the pending trusted publisher on pypi.org. Tag pushed only after that. |
| Out of scope | Paprika `hash` stabilization (explicitly deferred to v2 sync-API `--push` per backlog); Notion/other importers; non-German locales |

## Feature work (backlog)

### Global `--json`
- `--json` flag on the root `cli` group, stored on the Click context, honored by
  `import hellofresh`, `import url`, and `doctor`.
- With `--json`: rich human output is suppressed; exactly one JSON object goes to
  stdout; interactive confirmation is bypassed (implies `--yes`; the candidate
  picker still applies `choose` default = first).
- `import` payload: `{"archive": "<path>|null", "outcomes": [{"source_ref": str,
  "status": "imported"|"error", "title": str|null, "error": str|null,
  "hint": str|null}]}`. Exit codes unchanged.
- `doctor` payload: `{"ok": bool, "checks": [{"name": str, "passed": bool,
  "required": bool, "detail": str}]}`. Exit codes unchanged.

### CLI hardening
- `--servings` becomes `click.IntRange(2, 4)`; omitted → config default (unchanged).
  `--servings 0` now fails with a Click usage error instead of silently falling back.

### QR preprocessing (experiment, bounded)
- In `sources/qr.py`, when direct decode fails: a small retry ladder using Pillow —
  grayscale + autocontrast, then 2× and 3× LANCZOS upscale variants — each re-fed
  to zxing-cpp; ≤4 total attempts; still never raises.
- Tested with a synthetically degraded QR fixture (downscaled generated QR must fail
  direct decode, succeed after ladder). If the real sample card's QR decodes after
  preprocessing, add it as a live-marker assertion; if not, keep the ladder (harmless,
  covered by the synthetic test) and document the sample's status in noridocs.

### Remaining backlog items
- `build_archive`: never overwrite — uniquify with ` (2)`, ` (3)`, … suffix loop.
- Shared rich `Console` moves to new `src/recipe_manager/console.py`; `cli/main.py`
  and `ui.py` import it from there (kills the ui→cli reverse dependency). `cli/main.py`
  re-exports `console` for backward compatibility of existing imports.
- `sources/scraper.py`: wrap `raise_for_status` in `SourceNotFound` (same message
  style as `hellofresh_web.py`).
- `doctor`: config-dir check becomes real (create dir if needed, probe writability via
  temp file, clean up); `mistral` dropped from `KEY_ENV` (never wired).
- Live vision smoke test: `tests/test_live_vision.py`, `@pytest.mark.live`, skips
  without an OpenRouter key; extracts `examples/` card (skips if images absent) and
  asserts a non-empty title. `live` marker registered; default `addopts` deselects
  `-m "not live"`; CI never runs it. Run once locally during this project (keys set).

## Deferred review findings (all fixed)

sources/importers:
- `web_search.py`: host/scheme match case-insensitive (scoped `(?i:…)` group, path
  stays case-sensitive); rename the final comprehension's variables so nothing shadows
  the `title` parameter.
- `hellofresh_web.py`: `_filter_relevant` with only short (<3 char) tokens falls back
  to whole-query substring matching instead of returning everything; `search()`
  HTTP-error path gets a test; `_next_data` regex accepts the script tag's attributes
  in any order.
- `qr.py`: `Image.open` used as a context manager (also fixes the
  PytestUnraisableExceptionWarning noise from the truncated-image test).
- `merge.py`: card-fill copies list/dict containers instead of aliasing them.
- `importers/hellofresh.py`: the brave hint additionally requires that the DEFAULT
  web_search is in use (`web_search=None` at construction), so an injected working
  fallback never produces a misleading hint.
- `importers/url.py`: importer closes a client it created itself (keeps injected
  clients open).
- `import_cmd.py`: remove the unreachable `Nothing to import` UsageError.

config/CLI:
- `config.py`: `set_key` chmods a pre-existing keys file to 0600 BEFORE writing (not
  after); `load_config` validates TOML value types against the dataclass field types
  → `ConfigError` on mismatch.
- `config_cmd.py`: `_FIELDS` stops storing unused types; `config set` echoes the
  coerced value.
- `doctor_cmd.py`: status-symbol nested ternary extracted to a `_symbol(passed,
  required)` helper.

tests only:
- Direct `handle_errors` tests (RecipeManagerError rendering, `-v` traceback path).
- `test_registry` gets teardown (fixture restoring `IMPORTER_REGISTRY`).
- ui `confirm` loop: invalid-input and repeated-edit paths.
- CLI hint rendering on the error path.
- Paprika export: more discriminating `per_portion` value.
- vision: envelope-guard and client-lifecycle tests.
- scraper: 0-minute `total_time` edge.

## Release layer

- **pyproject**: version 1.2.0; PEP 639 `license = "MIT"` + `license-files`;
  authors (Max Boettinger <max@bttngr.de>); keywords; classifiers (no license
  classifier — PEP 639); `[project.urls]` Homepage/Repository/Issues/Changelog;
  dev group += mypy, pre-commit; `[tool.mypy]` (py313, `mypy src` clean —
  `ignore_missing_imports` for untyped third parties); ruff lint select extended;
  pytest `markers` + `addopts = "-m 'not live'"`.
- **Files**: LICENSE (MIT), CHANGELOG.md (Keep-a-Changelog, 1.0.0/1.1.0/1.2.0),
  CONTRIBUTING.md (uv sync, gates, TDD, pre-commit), `.pre-commit-config.yaml`,
  `src/recipe_manager/py.typed`, extended `.gitignore` (caches, `.DS_Store`,
  `.superpowers/`, `examples/*.jpg` etc., `*.paprikarecipes`, `.mypy_cache`).
- **README**: badges (CI, PyPI, Python 3.13, MIT), Installation section
  (`uv tool install recipe-manager` / `pipx install recipe-manager`), note that
  example card photos are not distributed.
- **CI**: `.github/workflows/ci.yml` (push+PR: ruff check, ruff format --check,
  mypy src, pytest). `.github/workflows/release.yml` (tags `v*`: uv build,
  pypa/gh-action-pypi-publish with OIDC in environment `pypi`, GitHub Release
  from CHANGELOG section).
- **Publish sequence**: all tasks green → history scrub (backup `examples/` images,
  `git-filter-repo` drop them from all commits, restore locally as ignored files) →
  `gh repo create maxboettinger/recipe-manager --public` + push → hand Max the
  one-time PyPI pending-publisher checklist → tag `v1.2.0` only after Max confirms
  the publisher is registered (workflow otherwise fails red on first run).

## Testing & gates

Every task: `uv run pytest` (live tests auto-deselected) + `uv run ruff check .` +
`uv run ruff format --check .` + `uv run mypy src` (once adopted) green before
commit. Final: full local gate, one `-m live` vision run, `recipes doctor` all-green
(keys now set), fresh `uv tool install --from .` smoke of the built wheel, CI green
on GitHub after push.
