# Backlog

Decisions from the v1 wrap-up review (2026-07-18):

## Done in v1.1 (2026-07-18)

- **Web-search fallback for `--title`**: implemented in `src/recipe_manager/sources/web_search.py`
  (`search_brave`, Brave Search API, `site:hellofresh.de/recipes "<title>"`) and wired into
  `src/recipe_manager/importers/hellofresh.py` as the fallback when `search()` returns `[]`.
  Needs a `brave` key (`recipes keys set brave` / `BRAVE_SEARCH_API_KEY`); optional and
  advisory-only in `recipes doctor`.
- HelloFresh importer: fall back to the card-only recipe when title-search *fetch* fails
  after a paid vision extraction, instead of discarding it. Any online-lookup failure
  (`search`, `web_search`, `choose`, `fetch_recipe`) now degrades to card-only data when a
  card extraction exists, and only re-raises when there's no card to fall back on.

## v1.x — agreed follow-ups

- **Global `--json` flag** (decided by Max): spec'd but dropped during planning; add
  machine-readable output for `import` results and `doctor`.

## Nice-to-haves from the final review triage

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
