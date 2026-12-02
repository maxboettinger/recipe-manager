# v1.2.0 Public-Release Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement every open backlog item and deferred review finding, adopt modern tooling (mypy, ruff format, pre-commit, CI), and ship recipe-manager 1.2.0 publicly (GitHub + PyPI trusted publishing) under MIT.

**Architecture:** No structural changes beyond the planned `console.py` extraction; this is breadth-wise polish across existing modules plus a release layer (metadata files, workflows). Feature work (`--json`, QR ladder) follows the existing patterns: Click ctx for global flags, pure functions in `sources/` with injectable clients.

**Tech Stack:** Python 3.13, uv, Click, rich, httpx, pydantic, pytest (+MockTransport), ruff (lint+format), mypy, pre-commit, GitHub Actions, git-filter-repo.

Spec: `docs/superpowers/specs/2026-07-18-public-release-polish-design.md` — the authority on every requirement below.

## Global Constraints

- Public HelloFresh pages only: never `gw.hellofresh.com`, never scraped tokens.
- Gate before EVERY commit: `uv run pytest && uv run ruff check .` (plus, from Task 6 on: `uv run ruff format --check . && uv run mypy src`).
- German user-facing strings; English code/docs. ruff line length 100.
- Version target 1.2.0; license MIT © 2026 Max Boettinger; PyPI name `recipe-manager`; GitHub `maxboettinger/recipe-manager`.
- Live/paid tests carry `@pytest.mark.live` and must be deselected by default (`addopts -m "not live"`).
- Out of scope: Paprika `hash` stabilization, non-German locales, other importers.

---

### Task 1: sources/importers polish batch

**Files:**
- Modify: `src/recipe_manager/sources/web_search.py`, `src/recipe_manager/sources/hellofresh_web.py`, `src/recipe_manager/sources/qr.py`, `src/recipe_manager/sources/scraper.py`, `src/recipe_manager/merge.py`, `src/recipe_manager/importers/hellofresh.py`, `src/recipe_manager/importers/url.py`
- Test: `tests/test_web_search.py`, `tests/test_hellofresh_web.py`, `tests/test_qr.py`, `tests/test_url_importer.py` (scraper tests live here), `tests/test_merge.py`, `tests/test_hellofresh_importer.py`

**Interfaces:**
- Consumes: existing module APIs (unchanged signatures).
- Produces: no API changes; `UrlImporter` additionally guarantees it closes a self-created client after `run()` (injected clients stay open).

Work items — TDD each (failing test → fix → green) unless marked test-only:

- [ ] **1a** `web_search.py`: make scheme+host matching case-insensitive with a scoped inline-flag group, path still case-sensitive: `RECIPE_URL = re.compile(r"^(?i:https?://(?:www\.)?hellofresh\.de)/recipes/(?!search(?:$|[/?#]))[^/?#]+")`. Test: `HTTPS://WWW.HELLOFRESH.DE/recipes/abc-1` is kept (normalized group(0) as returned), `/RECIPES/` (uppercase path) is dropped.
- [ ] **1b** `web_search.py`: rename the final comprehension variables so nothing shadows the `title` parameter: `return [Candidate(title=cand_title, url=cand_url) for cand_url, cand_title in list(found.items())[:10]]`. Test-only guard: existing tests stay green (no new test needed).
- [ ] **1c** `hellofresh_web.py::_filter_relevant`: when every token is <3 chars (`tokens == []` today), fall back to whole-query substring matching: keep candidates whose lowercase title contains `query.lower().strip()`; if the stripped query is empty, return the input unchanged. Test: query `"ab"` against titles `["ab Salat", "Zwiebelkuchen"]` keeps only the first.
- [ ] **1d** `hellofresh_web.py::_next_data`: accept attributes in any order — replace the regex with `r'<script[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>'`. Tests: attribute order `type=... id=...` parses; missing `__NEXT_DATA__` still raises `SourceNotFound`.
- [ ] **1e** `hellofresh_web.py::search`: add a test that a 500 response raises `SourceNotFound` (path exists, untested).
- [ ] **1f** `qr.py::decode_qr`: use the image as a context manager so file handles close deterministically:

```python
    try:
        with Image.open(path) as image:
            results = zxingcpp.read_barcodes(image)
    except (OSError, TypeError):
        return None
```

Verify the `PytestUnraisableExceptionWarning` from the truncated-image test in `tests/test_qr.py` is gone: `uv run pytest tests/test_qr.py -W error::pytest.PytestUnraisableExceptionWarning` passes.
- [ ] **1g** `scraper.py::scrape_url`: wrap the status check like `hellofresh_web.fetch_recipe` does:

```python
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"{urlparse(url).netloc} returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
```

Test: 404 → `SourceNotFound` (not `httpx.HTTPStatusError`). Also add the 0-minute edge test: `total_time == 0` → `total_time` field `""` (current falsy handling is correct; pin it).
- [ ] **1h** `merge.py`: where card extraction fills a missing field on the merged recipe, copy containers instead of aliasing (`list(...)` / `dict(...)` / pydantic `model_copy` as fits the code there). Test: mutate the card-source list after merge; merged recipe unchanged.
- [ ] **1i** `importers/hellofresh.py`: hint requires the DEFAULT web_search. In `__init__` record `self._default_search = web_search is None` before assigning `self.web_search`; in `_extract_outcome` change the keyless check to `no_key = self._default_search and not get_key("brave")`. Test: injected working `web_search` + no key + lookup finds nothing + card present → `hint is None`.
- [ ] **1j** `importers/url.py`: close self-created clients:

```python
    def __init__(self, client: httpx.Client | None = None):
        self._own_client = client is None
        self.client = client or httpx.Client(follow_redirects=True, timeout=20)

    def run(self, urls: list[str]) -> list[ImportOutcome]:
        try:
            ...existing loop...
        finally:
            if self._own_client:
                self.client.close()
```

Test: after `run`, self-created client `.is_closed`; injected client stays open.
- [ ] **1k** Gate + commit: `git commit -m "fix: sources/importers polish (case-insensitive hosts, regex robustness, resource hygiene, merge copies, hint scoping)"`

---

### Task 2: config & CLI polish batch

**Files:**
- Modify: `src/recipe_manager/config.py`, `src/recipe_manager/cli/config_cmd.py`, `src/recipe_manager/cli/doctor_cmd.py`, `src/recipe_manager/cli/import_cmd.py`, `src/recipe_manager/export/paprika.py`
- Create: `src/recipe_manager/console.py`
- Modify: `src/recipe_manager/cli/main.py`, `src/recipe_manager/ui.py`
- Test: `tests/test_config.py`, `tests/test_cli_keys_config.py`, `tests/test_doctor.py`, `tests/test_cli_import.py`, `tests/test_paprika_export.py`, `tests/test_cli_main.py`, `tests/test_registry.py`, `tests/test_ui.py`, `tests/test_vision.py`

**Interfaces:**
- Produces: `recipe_manager.console.console` (the shared `rich.console.Console`); `cli/main.py` re-exports it (`from recipe_manager.console import console`) so existing `from recipe_manager.cli.main import console` imports keep working. `doctor_cmd._symbol(passed: bool, required: bool) -> str`. `KEY_ENV` no longer contains `mistral`.

Work items:

- [ ] **2a** Create `src/recipe_manager/console.py`:

```python
from rich.console import Console

console = Console()
```

`cli/main.py`: replace `console = Console()` with `from recipe_manager.console import console` (drop the now-unused `Console` import); `ui.py`: import `console` from `recipe_manager.console` instead of `recipe_manager.cli.main`. Test: `import recipe_manager.ui` does not import `recipe_manager.cli.main` (assert via `sys.modules` after fresh import in a subprocess-style test, or simply assert `recipe_manager.console.console is recipe_manager.cli.main.console`).
- [ ] **2b** `config.py::set_key`: chmod a PRE-EXISTING keys file to 0600 before writing, then write via the existing `os.open(..., 0o600)`; drop the post-write `path.chmod` only if redundant (keep one guaranteed 0600 path). Test: pre-create keys.json with 0o644, call `set_key`, file is 0600 afterwards AND was never written while world-readable (assert final perms; the ordering is the code-review point — implement `if path.exists(): path.chmod(0o600)` before opening).
- [ ] **2c** `config.py::load_config`: validate TOML types against dataclass fields — for each known key, `isinstance` check against the field's type (`str`/`int`), else `ConfigError(f"Invalid type for {key} in {path}: expected {…}, got {…}")`. Test: `vision_model = 3` in config.toml → `ConfigError`.
- [ ] **2d** `config.py`: `KEY_ENV = {"openrouter": "OPENROUTER_API_KEY", "brave": "BRAVE_SEARCH_API_KEY"}` (drop `mistral`). Adjust any test listing keys.
- [ ] **2e** `cli/config_cmd.py`: `_FIELDS` stops storing unused `f.type`; `config set` echoes the coerced value (print the value after coercion, not the raw string). Tests: `config set default_servings 3` output shows `3` (int path exercised).
- [ ] **2f** `cli/doctor_cmd.py`: extract `def _symbol(passed: bool, required: bool) -> str` returning the existing three markers; real config-dir check:

```python
def _check_config_dir() -> tuple[bool, str]:
    directory = config.config_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".doctor-probe"
        probe.write_text("")
        probe.unlink()
        return True, str(directory)
    except OSError as exc:
        return False, f"{directory}: {exc}"
```

wired as a required check replacing the hardcoded `("Config dir", True, ...)`. Tests: doctor with read-only config dir (chmod 0o500 tmp dir) → exit 1; normal dir → pass.
- [ ] **2g** `export/paprika.py::build_archive`: never overwrite — before writing, uniquify: `path`, `name (2).paprikarecipes`, `name (3).paprikarecipes`, … (while-exists loop). Test: two builds with same recipe name in one tmp dir → two files, second ends with ` (2).paprikarecipes`.
- [ ] **2h** `cli/import_cmd.py`: delete the unreachable `if not outcomes: raise click.UsageError("Nothing to import.")` block (importer.run always returns ≥1 outcome when the earlier usage check passes).
- [ ] **2i** Test-only items: `handle_errors` direct tests (RecipeManagerError → styled message + exit 1; unexpected + `-v` → traceback printed); `tests/test_registry.py` teardown fixture snapshotting/restoring `IMPORTER_REGISTRY`; ui `confirm` invalid-input then accept, and two consecutive edits; CLI hint-on-error-path rendering test (`ImportOutcome(..., error="x", hint="… keys set brave …")` → hint printed); `tests/test_paprika_export.py` per_portion value asserted with a discriminating value (e.g. `"Energie": "650 kcal"` checked verbatim in the built JSON); vision envelope-guard test (response JSON missing `choices` → `ExtractionError`, no crash) and client-lifecycle test (vision closes what it opens — match the actual `extraction/vision.py` structure; read it first).
- [ ] **2j** Gate + commit: `git commit -m "fix: config/CLI polish (console module, key perms, config validation, doctor checks, archive uniquify) + test-debt payoff"`

---

### Task 3: `--servings` range + global `--json`

**Files:**
- Modify: `src/recipe_manager/cli/main.py`, `src/recipe_manager/cli/import_cmd.py`, `src/recipe_manager/cli/doctor_cmd.py`
- Test: `tests/test_cli_import.py`, `tests/test_doctor.py`

**Interfaces:**
- Consumes: `ctx.obj` dict from the root group (currently `{"verbose": bool}`).
- Produces: `ctx.obj["json"]: bool`; import JSON payload `{"archive": str|None, "outcomes": [{"source_ref", "status": "imported"|"error", "title", "error", "hint"}]}`; doctor JSON payload `{"ok": bool, "checks": [{"name", "passed", "required", "detail"}]}`.

- [ ] **3a** `--servings` → `type=click.IntRange(2, 4)` (keep `default=None` → config fallback). Tests: `--servings 0` exits 2 with Click range error; `--servings 3` passes 3 through (patch `HelloFreshImporter.run`, assert call kwargs).
- [ ] **3b** Root group: add `--json "as_json"` flag → `ctx.obj = {"verbose": verbose, "json": as_json}`.
- [ ] **3c** `import` commands: thread the flag (read `click.get_current_context().obj.get("json")` inside the command or pass down). With `--json`: skip all rich output in `_finish`, force `assume_yes=True` behavior for confirmation, collect and `click.echo(json.dumps(payload, ensure_ascii=False))` once. `status` is `"imported"` for outcomes whose recipe was archived, `"error"` otherwise; `archive` is the built path or `None` when nothing accepted. Exit codes unchanged (any error → 1). Tests: `recipes --json import hellofresh --title X --no-open --output tmp` with patched `run` returning one good + one error outcome → stdout parses as JSON, statuses `["imported","error"]`, exit 1, no rich panel text in output.
- [ ] **3d** `doctor`: with `--json`, emit the checks payload instead of the table (exit semantics unchanged). Test: `recipes --json doctor` (network check patched) → parses, `ok` bool matches exit code, brave check has `"required": false`.
- [ ] **3e** Gate + commit: `git commit -m "feat: global --json output for import and doctor; --servings IntRange(2,4)"`

---

### Task 4: QR preprocessing ladder (experiment, bounded)

**Files:**
- Modify: `src/recipe_manager/sources/qr.py`
- Test: `tests/test_qr.py`

**Interfaces:** `decode_qr(path) -> str | None` unchanged externally; never raises.

- [ ] **4a** Failing test first — synthetic degraded QR: generate a QR (dev-dep `qrcode` already present) for `https://hf.li/x`, downscale it to a size where direct zxing decode fails but 3× LANCZOS upscale succeeds (empirically tune the size in the test; e.g. render at box_size=10 then `resize` to ~1/6 and verify direct decode fails in the test setup with `pytest.skip` guard if it unexpectedly decodes). Assert `decode_qr` on the degraded file returns the URL.
- [ ] **4b** Implement the ladder in `decode_qr`: after the direct attempt returns nothing, try in order: (1) `ImageOps.grayscale` + `ImageOps.autocontrast`, (2) 2× LANCZOS upscale of the grayscale, (3) 3× LANCZOS upscale of the grayscale. First hit wins; ≤4 total zxing calls; all inside the existing `except (OSError, TypeError): return None` protection; still never raises. Keep a small helper `_attempts(image) -> Iterator[Image.Image]` so the ladder is testable/readable.
- [ ] **4c** Try the real sample: `uv run python -c "from pathlib import Path; from recipe_manager.sources.qr import decode_qr; print(decode_qr(Path('examples/<back-image>')))"` (find the actual filename in `examples/`). If it now decodes: add a `@pytest.mark.live`-free but `skipif not Path('examples/…').exists()` test asserting the decode (examples are scrubbed from the public repo — Task 8 gitignores them — so the skipif keeps CI green). If it still fails: no test, note the negative result in the task report AND in `src/recipe_manager/sources/docs.md`'s Things to Know when Task 9's docs pass runs.
- [ ] **4d** Existing truncated/no-QR tests still pass (ladder must not resurrect the warning fixed in 1f). Gate + commit: `git commit -m "feat: QR decode retry ladder (autocontrast + upscale) for photographed cards"`

---

### Task 5: live vision smoke test infra (+ one local run)

**Files:**
- Create: `tests/test_live_vision.py`
- Modify: `pyproject.toml` (`[tool.pytest.ini_options]`)
- Test: itself

**Interfaces:** pytest marker `live`; default runs deselect it.

- [ ] **5a** `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-m 'not live'"
markers = ["live: hits real paid/networked APIs; run explicitly with -m live"]
```

- [ ] **5b** `tests/test_live_vision.py`:

```python
from __future__ import annotations

from pathlib import Path

import pytest

from recipe_manager.config import get_key

EXAMPLES = sorted(Path("examples").glob("*.jpg")) + sorted(Path("examples").glob("*.jpeg"))

pytestmark = pytest.mark.live


@pytest.mark.skipif(not get_key("openrouter"), reason="no OpenRouter key configured")
@pytest.mark.skipif(len(EXAMPLES) < 2, reason="example card images not present")
def test_vision_extracts_sample_card():
    from recipe_manager.config import load_config
    from recipe_manager.extraction.vision import extract_card

    card = extract_card(
        EXAMPLES[:2], api_key=get_key("openrouter"), model=load_config().vision_model
    )
    assert card.title  # non-empty title proves the end-to-end vision leg
```

(Adjust `extract_card`'s signature to the real one in `extraction/vision.py` — read it first.)
- [ ] **5c** Verify: `uv run pytest` output shows the live test deselected; `uv run pytest -m live tests/test_live_vision.py -v` RUNS it against the real API (keys are configured on this machine) and passes. Paste the real run's output in the report — this is the "vision leg exercised live" backlog item.
- [ ] **5d** Gate + commit: `git commit -m "test: live vision smoke test behind -m live marker"`

---

### Task 6: tooling adoption — ruff format, extended lint, mypy, py.typed, pre-commit

**Files:**
- Modify: `pyproject.toml`, all `src/` and `tests/` files as fallout requires
- Create: `src/recipe_manager/py.typed`, `.pre-commit-config.yaml`

**Interfaces:** From this task on, the gate grows to: `uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy src`.

- [ ] **6a** pyproject: lint `select = ["E", "F", "I", "UP", "B", "SIM", "C4", "RUF"]`; add `[tool.mypy]`:

```toml
[tool.mypy]
python_version = "3.13"
strict_equality = true
warn_unused_ignores = true
warn_redundant_casts = true
check_untyped_defs = true
no_implicit_optional = true

[[tool.mypy.overrides]]
module = ["recipe_scrapers.*", "zxingcpp.*"]
ignore_missing_imports = true
```

dev group += `"mypy>=1.11"`, `"pre-commit>=3.7"`. Run `uv sync`.
- [ ] **6b** `uv run ruff check . --fix` then fix remaining new-rule findings by hand (judgment: prefer the rule's suggestion unless it hurts readability; `# noqa` with reason only as last resort). `uv run ruff format .` once (accept the churn in this dedicated commit).
- [ ] **6c** `uv run mypy src` → fix findings with real annotations (not blanket ignores). Empty `src/recipe_manager/py.typed` file; hatch already packages the whole dir (verify `py.typed` lands in the wheel: `uv build && unzip -l dist/*.whl | grep py.typed`).
- [ ] **6d** `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.5.7
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: end-of-file-fixer
      - id: trailing-whitespace
      - id: check-merge-conflict
```

(Use the latest tags actually available — check with `pre-commit autoupdate` after install.) `uv run pre-commit run --all-files` green.
- [ ] **6e** Full new gate green; commit: `git commit -m "chore: adopt ruff format, extended lint rules, mypy, py.typed, pre-commit"`

---

### Task 7: packaging metadata + community files + README

**Files:**
- Modify: `pyproject.toml`, `README.md`, `.gitignore`
- Create: `LICENSE`, `CHANGELOG.md`, `CONTRIBUTING.md`

- [ ] **7a** pyproject `[project]`: `version = "1.2.0"`; `license = "MIT"`; `license-files = ["LICENSE"]`; `authors = [{ name = "Max Boettinger", email = "max@bttngr.de" }]`; `keywords = ["paprika", "recipes", "hellofresh", "recipe-import", "cli"]`; classifiers:

```toml
classifiers = [
    "Development Status :: 4 - Beta",
    "Environment :: Console",
    "Intended Audience :: End Users/Desktop",
    "Operating System :: MacOS",
    "Programming Language :: Python :: 3.13",
    "Topic :: Home Automation",
    "Topic :: Utilities",
]
```

`[project.urls]`: Homepage/Repository `https://github.com/maxboettinger/recipe-manager`, Issues `…/issues`, Changelog `…/blob/main/CHANGELOG.md`. Confirm `uv build` succeeds and the wheel metadata shows License-Expression MIT (hatchling ≥1.27; bump `requires = ["hatchling>=1.27"]` if needed).
- [ ] **7b** `LICENSE`: standard MIT text, `Copyright (c) 2026 Max Boettinger`.
- [ ] **7c** `CHANGELOG.md` (Keep-a-Changelog format, all dated 2026-07-18): 1.0.0 initial release (hellofresh cards + url importer → Paprika archive), 1.1.0 (Brave `--title` fallback, card-preserving degradation, doctor brave row), 1.2.0 (this release: global `--json`, `--servings` range, QR retry ladder, archive uniquify, doctor writability check, MIT/PyPI/CI, full polish pass).
- [ ] **7d** `CONTRIBUTING.md`: short — uv sync, the full gate command line, TDD expectation, pre-commit install, conventional-ish commit style as seen in `git log`.
- [ ] **7e** `.gitignore` += `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `.DS_Store`, `.superpowers/`, `examples/*.jpg`, `examples/*.jpeg`, `examples/*.png`, `*.paprikarecipes`.
- [ ] **7f** README: badges block at top (CI workflow badge, PyPI version, Python 3.13, MIT — use the maxboettinger/recipe-manager paths); new Installation section (`uv tool install recipe-manager`, `pipx install recipe-manager`, from-source `uv sync`); note in the examples/testing section that the sample card photos are not distributed in the repo (HelloFresh copyright) and QR/vision example tests skip without them.
- [ ] **7g** Gate + commit: `git commit -m "chore: 1.2.0 metadata, MIT license, changelog, contributing, README release docs"`

---

### Task 8: GitHub Actions CI + release workflows

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/workflows/release.yml`

- [ ] **8a** `ci.yml`:

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
        with:
          python-version: "3.13"
      - run: uv sync --dev
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run mypy src
      - run: uv run pytest
```

(Pin to the current major tags available; zxing-cpp/pillow install cleanly on ubuntu via wheels.)
- [ ] **8b** `release.yml`:

```yaml
name: Release
on:
  push:
    tags: ["v*"]
jobs:
  pypi:
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      id-token: write
      contents: write
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv build
      - uses: pypa/gh-action-pypi-publish@release/v1
      - name: GitHub Release
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh release create "$GITHUB_REF_NAME" --title "$GITHUB_REF_NAME" --notes "See CHANGELOG.md"
```

- [ ] **8c** Validate YAML (`uvx yamllint .github/workflows` or python -c yaml.safe_load). Workflows can't run pre-push; CI correctness is verified after Task 9's push. Gate + commit: `git commit -m "ci: GitHub Actions test workflow and tag-triggered PyPI trusted publishing"`

---

### Task 9: docs pass, history scrub, publish (CONTROLLER-RUN in main session)

**Files:** noridocs (`src/**/docs.md`, `tests/docs.md`), `docs/backlog.md`; git history; GitHub.

- [ ] **9a** Nori docs pass (nori-change-documenter agent) covering Tasks 1–8; tick all completed items in `docs/backlog.md` (move to a "Done in v1.2.0" section; hash-stabilization stays open with its v2 note); commit docs.
- [ ] **9b** Full local verification: complete gate, `uv run pytest -m live` (vision smoke), `uv build` + `uv tool install --from dist/*.whl recipe-manager --force` + `recipes --version` + `recipes doctor` (all green now that keys are set), one live `--json` import smoke. Uninstall the tool test install afterwards (`uv tool uninstall recipe-manager`).
- [ ] **9c** Final whole-branch review (most capable model) over the full task range; fix round if needed.
- [ ] **9d** History scrub — ONLY after everything above is committed:

```bash
cp -a examples /tmp/rm-examples-backup
uvx git-filter-repo --invert-paths --path-glob 'examples/*.jpg' --path-glob 'examples/*.jpeg' --path-glob 'examples/*.png' --force
cp -a /tmp/rm-examples-backup/. examples/   # restore locally; .gitignore (7e) keeps them untracked
git status --porcelain   # expect: clean (examples ignored)
uv run pytest            # QR/vision example-dependent tests skip or pass, suite green
```

Note: filter-repo rewrites all SHAs and removes origin remotes (none configured) — ledger SHAs become historical text only.
- [ ] **9e** Publish:

```bash
gh repo create maxboettinger/recipe-manager --public --source . --description "Import recipes from anywhere into Paprika 3 — HelloFresh cards (QR/vision) and 500+ recipe sites" --push
```

Verify CI goes green on GitHub (`gh run watch`). Do NOT tag yet.
- [ ] **9f** Hand Max the PyPI checklist (pending trusted publisher: project `recipe-manager`, owner `maxboettinger`, repo `recipe-manager`, workflow `release.yml`, environment `pypi`) and stop — tag `v1.2.0` is pushed only after Max confirms registration.
