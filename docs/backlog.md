# Backlog

Decisions from the v1 wrap-up review (2026-07-18):

## v1.x — agreed follow-ups

- **Web-search fallback for `--title`** (decided by Max): hellofresh.de's search page no
  longer server-renders results, so `search()` returns nothing live. Add a fallback that
  finds the recipe URL via a web search engine (`site:hellofresh.de/recipes "<title>"`),
  then feeds it to the existing `fetch_recipe`. Needs a search-API choice (e.g. Brave
  Search API — Max has the `bx` CLI/key locally) behind a small `sources/` service.
- **Global `--json` flag** (decided by Max): spec'd but dropped during planning; add
  machine-readable output for `import` results and `doctor`.

## Nice-to-haves from the final review triage

- HelloFresh importer: fall back to the card-only recipe when title-search *fetch* fails
  after a paid vision extraction (currently the extraction is discarded).
- `--servings` should be `click.IntRange(2, 4)` (currently `0` falls back to config).
- One keyed live vision smoke test against `examples/`, `skipif` no OpenRouter key —
  the vision path is the only leg never exercised live.
- QR preprocessing (crop/upscale) — the sample card's photographed QR does not decode.
- Paprika `hash` includes uid/created so it changes every export — stabilize when the
  v2 sync-API `--push` lands.
- `build_archive` silently overwrites an existing same-name archive; uniquify or warn.
- Move the shared rich `console` out of `cli/main.py` into its own module to break the
  ui→cli reverse dependency.
- Wrap `scraper.py`'s `raise_for_status` in `SourceNotFound` for message consistency.
- `doctor`: make the config-dir check real (writability); drop or wire the unused
  `mistral` key in `KEY_ENV`.
