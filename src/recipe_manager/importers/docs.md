# Noridoc: importers

Path: @/src/recipe_manager/importers

### Overview

Orchestrators that turn user input (card images, titles, URLs) into `ImportOutcome` lists. Each importer class carries a `name` attribute and is added to `IMPORTER_REGISTRY` via the `@register` decorator from @/src/recipe_manager/registry.py. Adding a new source means adding one module here.

### How it fits into the larger codebase

Importers are the pipeline conductors: they call into @/src/recipe_manager/sources (fetch/parse), @/src/recipe_manager/extraction (vision), and @/src/recipe_manager/merge.py, and hand `Recipe` objects back to @/src/recipe_manager/cli/import_cmd.py inside `ImportOutcome` envelopes. They never touch the UI (candidate choice is an injected callable) and never touch the exporter. Dependencies (`client`, `extract`, `choose`, `web_search`) are constructor-injected, which is how the test suite runs the full flow offline without keys.

### Core Implementation

`hellofresh.py::HelloFreshImporter.run()` implements the per-card flow from the design spec:

1. **Explicit `--url` short-circuits everything** — fetch and return immediately.
2. **QR first (skipped with `--offline`)**: every image is tried with `decode_qr`; hits are resolved through redirects by `resolve_recipe_url` and must land on a `/recipes/` URL. Each unique resolved URL becomes one fetched outcome (deduplicated, so front+back photos of the same card yield one recipe).
3. **Fallback only if no QR resolved**: remaining images go through `self.extract` (vision LLM) once; the extracted (or `--title`-supplied) title is looked up online in `_extract_outcome`; with multiple candidates the injected `choose` callable picks one; the online recipe and card extraction are combined by `merge_recipes` (online wins). `--offline` skips online lookup entirely and uses the card-only recipe. If neither online nor card data exists, the outcome is a `SourceNotFound` error.

**Online lookup fallback order** (in `_extract_outcome`, title path only): `search()` from @/src/recipe_manager/sources/hellofresh_web.py runs first; if it returns no candidates (its usual live-site behavior, see @/src/recipe_manager/sources/docs.md), `self.web_search(title)` runs next — the injected hook, defaulting to `_default_web_search`, which returns `[]` if no `brave` key is configured and otherwise calls `search_brave` from @/src/recipe_manager/sources/web_search.py. Either source's candidates flow through the same `choose`/`fetch_recipe` steps.

**Card-preserving degradation**: the whole online-lookup block (`search` → `web_search` → `choose` → `fetch_recipe`) is wrapped in a `try/except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError)`. If a card extraction already exists, the exception is swallowed and the outcome falls back to card-only data instead of discarding the paid vision extraction; if there is no card (pure `--title` import with no images), the exception re-raises and becomes the outcome's error. This mirrors the exception tuple `_fetch_outcome` and the outer `except` already use, so online-lookup failures are handled consistently everywhere in the importer.

**Hint**: `ImportOutcome.hint` (see @/src/recipe_manager/models.py) is set to `HINT_BRAVE` ("Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche.") whenever a title-based, non-`--offline` lookup ends without an online recipe and no `brave` key is configured — regardless of whether the outcome ultimately succeeds (card-only) or errors, so the CLI can surface the tip either way. This only fires when the importer is using its own default `web_search` (tracked via the `self._default_search` flag set in `__init__`, `True` iff no `web_search` callable was injected) — if a caller (e.g. a test, or a future non-Brave search backend) injects its own `web_search`, a missing `brave` key is irrelevant and the hint is suppressed.

`_default_extract` fails fast with `ExtractionError` ("Run: recipes keys set openrouter") before any network call if no OpenRouter key is configured — the cost-free abort from the spec.

`url.py::UrlImporter.run()` is a thin loop over `scrape_url` from @/src/recipe_manager/sources/scraper.py, one `ImportOutcome` per URL. If no `client` is injected, `UrlImporter` creates its own `httpx.Client` and closes it in a `finally` block after `run()` completes (tracked via `self._own_client`); an injected client (tests, or a shared client from the CLI) is left open for the caller to manage.

### Things to Know

- **One card per run pattern**: if *any* QR resolves in a batch, the extraction fallback is not entered at all (`if not qr_urls and ...`), so non-QR images from other cards in the same invocation are silently ignored. This is a documented v1 behavior (see @/README.md "Known v1 limitations").
- Extraction is lazy by design: the QR happy path never calls the vision LLM (cost €0.00).
- Failures are isolated per item: `_fetch_outcome` / `_extract_outcome` catch `RecipeManagerError`, `httpx.HTTPError`, `ValidationError`, and `OSError`, converting them to `ImportOutcome.error` (unless a card extraction rescues the outcome, see above) — so one bad card doesn't abort a batch; the CLI turns any error into a non-zero exit.
- The default `choose` is `lambda candidates: candidates[0]`; the interactive picker is only wired in by the CLI layer. The default `web_search` is `_default_web_search`, gated on the `brave` key being configured.

Created and maintained by Nori.
