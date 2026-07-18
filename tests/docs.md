# Noridoc: tests

Path: @/tests

### Overview

Offline pytest suite covering every layer of @/src/recipe_manager — model/merge logic, sources, vision extraction, exporter, importers, UI loops, and the Click commands. No test needs network access or API keys. One module, `test_live_vision.py`, is the deliberate exception: it hits the real OpenRouter API and is excluded from the default run.

### How it fits into the larger codebase

The suite exercises the same injection seams the production code exposes: `httpx.Client(transport=httpx.MockTransport(...))` replaces all network I/O, fake `extract`/`choose` callables replace the vision LLM and the interactive picker in `HelloFreshImporter`, and the `RECIPE_MANAGER_CONFIG` env var points config/keys at temp dirs. There is roughly one test module per source module, plus CLI tests driven by Click's `CliRunner`.

### Core Implementation

- `fixtures/hf_recipe_page.html` and `fixtures/hf_search_page.html` are saved hellofresh.de-shaped pages with realistic `__NEXT_DATA__` payloads; `test_hellofresh_web.py` asserts the full parse (title join, per-serving amounts, pantry flags, HTML-stripped-but-markdown-kept steps, nutrition, tags, CDN image URL) and search candidate extraction/relevance filtering.
- `test_hellofresh_importer.py` patches `decode_qr` / `resolve_recipe_url` / `fetch_recipe` / `search` at the importer module level to verify pipeline routing: `--url` short-circuits, the QR path never searches or extracts, no-QR falls back to extraction+search, `--offline` stays card-only, and fetch failures land in `ImportOutcome.error` instead of raising. It also covers the web-search fallback and card-preserving degradation added for the Brave integration: an injected `web_search` callable is used only when `search()` returns `[]`, an online-lookup failure with a card present degrades to a card-only recipe instead of erroring (and re-raises when there's no card), and `ImportOutcome.hint` is set when a title lookup finds nothing online and no `brave` key is configured.
- `test_web_search.py` covers `sources/web_search.py::search_brave` against a mocked Brave endpoint: recipe-URL filtering (search-page URLs excluded), canonical-URL dedup, marketing-suffix stripping, the 10-result cap, and `SourceNotFound` on HTTP/JSON errors.
- `test_qr.py` generates real QR images with the dev-only `qrcode` package (see the `dev` dependency group in @/pyproject.toml) and includes a truncated-image case that must return `None`.
- `test_vision.py` mocks the OpenRouter endpoint to cover the happy path, the retry-on-invalid-JSON path (validation error fed back, second response accepted), the twice-invalid failure, image downscaling, and nullable card fields.
- CLI tests (`test_cli_*.py`, `test_doctor.py`) use `CliRunner` with monkeypatched importers/exporters, verifying prompt flows, exit codes (per-item failure → exit 1), that `keys list` never prints stored secret values, and the `--json` output contract (single JSON object on stdout for `import`/`doctor`, and for errors via `handle_errors`).
- `test_live_vision.py` is marked `pytest.mark.live` (registered in @/pyproject.toml's `[tool.pytest.ini_options]`, which sets `addopts = "-m 'not live'"` so it's skipped by a plain `pytest` run and only runs with `pytest -m live`). It further `skipif`s when no `openrouter` key is configured or fewer than two example card images exist under @/examples, and asserts only that a real vision call returns a non-empty title — proving the end-to-end vision leg works without asserting exact extracted content. Verified live once on 2026-07-18.

### Things to Know

- The HelloFresh search tests pass against the SSR fixture, but the live search page no longer server-renders results — so green search tests do not imply live search works (documented in @/README.md and @/src/recipe_manager/sources/docs.md).
- `HelloFreshImporter` is often constructed with `client=object()` — a deliberate sentinel proving the patched code path never touches the network.
- Design-spec testing intent (fixture-driven MockTransport, fake extractor, example card images in @/examples as real QR/extraction material) is described in @/docs/superpowers/specs/2026-07-18-recipe-manager-design.md.

Created and maintained by Nori.
