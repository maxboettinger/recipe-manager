# Noridoc: importers

Path: @/src/recipe_manager/importers

### Overview

Orchestrators that turn user input (card images, titles, URLs) into `ImportOutcome` lists. Each importer class carries a `name` attribute and is added to `IMPORTER_REGISTRY` via the `@register` decorator from @/src/recipe_manager/registry.py. Adding a new source means adding one module here.

### How it fits into the larger codebase

Importers are the pipeline conductors: they call into @/src/recipe_manager/sources (fetch/parse), @/src/recipe_manager/extraction (vision), and @/src/recipe_manager/merge.py, and hand `Recipe` objects back to @/src/recipe_manager/cli/import_cmd.py inside `ImportOutcome` envelopes. They never touch the UI (candidate choice is an injected callable) and never touch the exporter. Dependencies (`client`, `extract`, `choose`) are constructor-injected, which is how the test suite runs the full flow offline without keys.

### Core Implementation

`hellofresh.py::HelloFreshImporter.run()` implements the per-card flow from the design spec:

1. **Explicit `--url` short-circuits everything** — fetch and return immediately.
2. **QR first (skipped with `--offline`)**: every image is tried with `decode_qr`; hits are resolved through redirects by `resolve_recipe_url` and must land on a `/recipes/` URL. Each unique resolved URL becomes one fetched outcome (deduplicated, so front+back photos of the same card yield one recipe).
3. **Fallback only if no QR resolved**: remaining images go through `self.extract` (vision LLM) once; the extracted (or `--title`-supplied) title is searched on hellofresh.de; with multiple candidates the injected `choose` callable picks one; the online recipe and card extraction are combined by `merge_recipes` (online wins). `--offline` skips search entirely and uses the card-only recipe. If neither online nor card data exists, the outcome is a `SourceNotFound` error.

`_default_extract` fails fast with `ExtractionError` ("Run: recipes keys set openrouter") before any network call if no OpenRouter key is configured — the cost-free abort from the spec.

`url.py::UrlImporter.run()` is a thin loop over `scrape_url` from @/src/recipe_manager/sources/scraper.py, one `ImportOutcome` per URL.

### Things to Know

- **One card per run pattern**: if *any* QR resolves in a batch, the extraction fallback is not entered at all (`if not qr_urls and ...`), so non-QR images from other cards in the same invocation are silently ignored. This is a documented v1 behavior (see @/README.md "Known v1 limitations").
- Extraction is lazy by design: the QR happy path never calls the vision LLM (cost €0.00).
- Failures are isolated per item: `_fetch_outcome` / `_extract_outcome` catch `RecipeManagerError` and `httpx.HTTPError` and convert them to `ImportOutcome.error`, so one bad card doesn't abort a batch; the CLI turns any error into a non-zero exit.
- The default `choose` is `lambda candidates: candidates[0]`; the interactive picker is only wired in by the CLI layer.

Created and maintained by Nori.
