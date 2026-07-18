# Backlog

Decisions from the v1 wrap-up review (2026-07-18):

## Done in v1.2.0 (2026-07-18)

- **Global `--json` flag**: root `click.group` option in `src/recipe_manager/cli/main.py`;
  `import` and `doctor` emit a single JSON object on stdout instead of rich output, and
  `handle_errors` emits a `{"ok": false, "error": ...}` envelope under `--json` for both
  `RecipeManagerError` and unexpected exceptions (traceback suppressed even with `-v`).
  `--json` also forces `import` non-interactive (no `ui.confirm`/`ui.pick_candidate` prompts).
- **`--servings` is `click.IntRange(2, 4)`**: out-of-range values now fail fast with Click's
  own exit-2 error instead of silently falling back to config.
- **Live vision smoke test**: `tests/test_live_vision.py`, behind a new `pytest` `live` marker
  (`addopts = "-m 'not live'"` keeps it out of the default run), `skipif` no OpenRouter key or
  no example images. Run live on 2026-07-18 — the vision leg is no longer untested end-to-end.
- **QR preprocessing**: `src/recipe_manager/sources/qr.py::_attempts` adds a retry ladder
  (grayscale + autocontrast, then 2x/3x LANCZOS upscales, ≤4 `zxingcpp` calls total). This
  recovers resolution/downscale loss — proven against a synthetic degraded sample — but the
  real angled photo (`examples/hello_fresh_back.jpeg`) still fails: perspective distortion is
  a different problem the ladder doesn't address.
- **`build_archive` no longer overwrites**: appends a `" (2)"`, `" (3)"`, ... suffix until it
  finds a free path.
- **Console module split**: shared Rich `Console` moved to `src/recipe_manager/console.py`;
  `ui.py` imports it from there instead of from `cli/main.py`, removing the ui→cli reverse
  dependency (`cli/main.py` still re-exports `console` for its own commands).
- **`scraper.py` wraps `raise_for_status`**: HTTP error statuses now raise `SourceNotFound`
  instead of a bare `httpx.HTTPStatusError`.
- **`doctor` config-dir check is now real** (`_check_config_dir`, a writability probe), and
  the unused `mistral` entry was dropped from `config.KEY_ENV` (`openrouter`/`brave` only —
  the tool never had a Mistral integration).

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

## Open

- Paprika `hash` includes uid/created so it changes every export — stabilize when the
  v2 sync-API `--push` lands.
- QR angled/perspective-distorted photos (e.g. `examples/hello_fresh_back.jpeg`) still
  don't decode even with the v1.2.0 retry ladder — would need perspective correction,
  not just resolution/contrast fixes.
