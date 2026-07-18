# Noridoc: sources

Path: @/src/recipe_manager/sources

### Overview

Pure fetch/parse services: no CLI, no orchestration, no export. Every network-touching function takes an injectable `httpx.Client`, which is what lets the whole test suite run against `httpx.MockTransport` fixtures.

### How it fits into the larger codebase

Called exclusively by @/src/recipe_manager/importers (and `hellofresh_web.BASE`/`HEADERS` are reused by the doctor command's reachability check). All parsers emit the canonical `Recipe` from @/src/recipe_manager/models.py. Errors surface as `SourceNotFound` from @/src/recipe_manager/errors.py so the importer layer can convert them into per-item outcomes.

### Core Implementation

**`hellofresh_web.py`** — the HelloFresh integration, deliberately restricted to PUBLIC pages (browser User-Agent + `Accept-Language: de-DE`; per the design spec, scraped guest bearer tokens against `gw.hellofresh.com` are intentionally NOT used):

- `fetch_recipe(url, client, servings)` GETs the recipe page, extracts the `__NEXT_DATA__` JSON blob via regex, and parses `props.pageProps.ssrPayload.recipe` in `_parse_recipe`: joins `name` + `headline` into the title, picks the yield block matching the requested serving count (falling back to the first), resolves ingredient IDs against the top-level ingredient list (`shipped: false` → `pantry=True`), strips HTML from step markdown while keeping the markdown itself, maps numeric `difficulty` through the `DIFFICULTY` table, converts ISO-8601 durations (`PT40M`) to German strings, and builds the hero image URL from `imageLink` or the `CDN` template + `imagePath`.
- `search(query, client)` GETs the public `/recipes/search` page, then `_walk_candidates` recursively scans the entire `__NEXT_DATA__` tree for any dict with a `name` and a `/recipes/` URL (robust against page-structure changes), and `_filter_relevant` keeps only candidates whose titles contain query tokens (length > 2), sorted by hit count, capped at 10. If every token in the query is length ≤ 2 (so the tokenized filter would have nothing to match on — e.g. a very short or CJK-ish title), it falls back to a whole-query substring match against candidate titles instead of returning everything unfiltered; a genuinely empty query still returns all candidates.

**`qr.py`** — `decode_qr` opens the image with Pillow (as a context manager) and decodes barcodes locally with `zxing-cpp`, returning the first `http(s)` payload (or `None` on unreadable/truncated images — it never raises). It calls `image.load()` immediately after opening, before handing the image to `zxingcpp`: without this, a truncated/corrupt file's `OSError` surfaces while `zxingcpp` is internally probing `image.__array_interface__` via a C-level `PyObject_HasAttrString()` call, which swallows it as a Python "unraisable exception" warning instead of letting `decode_qr`'s `except (OSError, TypeError)` catch it normally. If the direct decode finds nothing, it retries against progressively preprocessed variants of the image produced by `_attempts`: grayscale + autocontrast, then 2x, then 3x LANCZOS upscales of that grayscale image — first hit wins (at most 4 `zxingcpp` calls total per image). `resolve_recipe_url` follows the QR short-link's redirects and returns the final URL only if it contains `/recipes/`.

**`scraper.py`** — wraps `recipe_scrapers.scrape_html` (`supported_only=False`, so unsupported sites still get a schema.org attempt) for the generic URL importer. `client.get(url, ...).raise_for_status()` is wrapped so an HTTP error status raises `SourceNotFound` (with the host and status code in the message) instead of a bare `httpx.HTTPStatusError`, matching how the rest of `sources/` reports failures. The `_try` helper swallows the many per-field exceptions recipe-scrapers can raise, so a missing field degrades to a default instead of failing the scrape; only a missing title is fatal (`SourceNotFound`).

**`web_search.py`** — third-party fallback for when `hellofresh_web.search()` comes back empty. `search_brave(title, client, api_key)` queries the Brave Search API (`https://api.search.brave.com/res/v1/web/search`) with `site:hellofresh.de/recipes "<title>"`, `count=10`, and the key in the `X-Subscription-Token` header. Results are filtered through the `RECIPE_URL` regex to keep only real recipe pages (excludes `/recipes/search` itself); the scheme and host are matched case-insensitively (`(?i:...)`) since Brave's indexed URLs aren't guaranteed to preserve hellofresh.de's own casing. The regex's matched group is also the canonical URL (query/fragment stripped) used as the dedup key. Marketing suffixes like `" Rezept | HelloFresh"` are stripped from titles via `TITLE_SUFFIX`, results are capped at 10, and the function returns the same `Candidate` dataclass `search()` returns, so `pick`/`fetch_recipe` downstream in @/src/recipe_manager/importers don't need to know which search path produced a candidate. This queries Brave's API, not any HelloFresh endpoint — the public-pages-only rule below still holds.

### Things to Know

- **Live search limitation**: hellofresh.de's search page no longer server-renders results (client-side rendering only), so `search()` works against the saved fixture in @/tests/fixtures but returns `[]` live even for real recipes. @/src/recipe_manager/importers/hellofresh.py now falls back to `web_search.search_brave()` when this happens (requires a `brave` key, see @/src/recipe_manager/config.py); `--url` remains the only path that needs no online search at all.
- `_next_data` raising `SourceNotFound` with "layout change or bot challenge" is the canary for both HTML-shape drift and anti-bot interstitials.
- Non-German locales are out of scope for v1, but everything locale-specific (BASE, headers, difficulty labels, duration formatting) is isolated in `hellofresh_web.py` per the design spec.
- `_walk_candidates` deduplicates by URL via `setdefault`, keeping the first title seen for a URL; `web_search.search_brave` does the same with its `found` dict, keyed by the canonical (query-stripped) URL.
- HTTP errors and invalid JSON from the Brave endpoint both raise `SourceNotFound`, matching how the rest of `sources/` reports failures to the importer layer.
- `qr.py`'s retry ladder only recovers resolution/downscale loss, not perspective distortion: the real photographed sample `examples/hello_fresh_back.jpeg` (a HelloFresh card shot at an angle) still returns `None` from `decode_qr` even with the ladder in place. Angled/perspective-distorted photos remain an unsolved case.
- `zxing-cpp` 3.1.0's bundled `.pyi` stub has an invalid-syntax bug (a `None = 0` IntEnum member) that mypy cannot parse at all. @/pyproject.toml's `[[tool.mypy.overrides]]` for `zxingcpp.*` sets both `ignore_missing_imports = true` and `follow_imports = "skip"` to avoid a hard parse error — the `follow_imports = "skip"` is the load-bearing part here, not just the usual untyped-upstream `ignore_missing_imports`.

Created and maintained by Nori.
