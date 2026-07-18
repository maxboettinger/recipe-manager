# Web-search fallback for `--title` — Design Spec

Date: 2026-07-18
Status: Approved (backlog item decided by Max in the v1 wrap-up; design settled
autonomously from the detailed task brief — alternatives recorded below)

## Problem

hellofresh.de's `/recipes/search` page no longer server-renders results, so
`sources/hellofresh_web.py::search()` returns `[]` against the live site (fixtures still
pass). `importers/hellofresh.py::_extract_outcome` therefore can't resolve a card by
title: imports degrade to card-only data, or fail with "Rezept nicht gefunden" when
there is no card either (`--title` without images).

Bundled fix (same function, backlog nice-to-have): when the post-search **fetch** fails
after a *paid* vision extraction, the extraction is currently discarded and the whole
outcome becomes an error. It should fall back to the card-only recipe instead.

## Goal

When `search()` yields no candidates, fall back to the Brave Search API restricted to
HelloFresh recipe pages (`site:hellofresh.de/recipes "<title>"`), returning the same
`list[Candidate]` shape so `pick_candidate`/`fetch_recipe` work unchanged.

Hard constraint (unchanged from v1): **public pages only** — never `gw.hellofresh.com`,
never tokens scraped from HTML. The Brave API is a third-party search engine, not a
HelloFresh endpoint, so it does not violate this; the URLs it returns are the same
public recipe pages we already fetch.

## Approaches considered

1. **Direct Brave REST API via httpx (chosen).** One GET to
   `https://api.search.brave.com/res/v1/web/search` with `X-Subscription-Token`.
   Injectable client, offline-testable with `httpx.MockTransport`, same style as the
   rest of `sources/`. Max already has a Brave key (used by his `bx` CLI).
2. **Shell out to `bx web`.** Zero new HTTP code, but adds a subprocess dependency on a
   personal CLI that may not exist on other machines, and is awkward to mock. Rejected.
3. **Generic search-provider abstraction.** YAGNI — one provider is decided; the module
   boundary (`web_search.py` returning `list[Candidate]`) already isolates it, so a
   second provider later is a change inside one file.

Key reuse: "reusing the bx key" means the same Brave subscription key, resolved through
the **existing** config pattern (env var → `keys.json`), not auto-reading bx's private
config file. Setup is a one-time `recipes keys set brave` (or `BRAVE_SEARCH_API_KEY`,
which bx honors too).

## Design

### 1. `src/recipe_manager/sources/web_search.py` (new)

```python
BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

def search_brave(title: str, client: httpx.Client, api_key: str) -> list[Candidate]
```

- Query: `site:hellofresh.de/recipes "<title>"`, `count=10`.
- Per-request headers: `X-Subscription-Token`, `Accept: application/json` (merge with
  whatever defaults the injected client has — the browser UA is harmless here).
- Parse `web.results[].{url, title}`. Keep only URLs matching
  `https?://(www\.)?hellofresh\.de/recipes/<non-empty slug>` (excludes `/recipes/search`
  and bare `/recipes/`). Normalize by stripping query/fragment; dedupe by normalized
  URL keeping first (Brave rank order). Strip the marketing suffix from titles
  (` Rezept | HelloFresh`, ` | HelloFresh` — regex, case-tolerant).
- Returns `list[Candidate]` (reuses the dataclass from `hellofresh_web`), capped at 10.
- Errors: non-2xx → `SourceNotFound` with status + URL (same wording style as
  `hellofresh_web`); malformed/missing JSON body → `SourceNotFound`. No results → `[]`.

### 2. Config / keys

- `KEY_ENV["brave"] = "BRAVE_SEARCH_API_KEY"` — that's all `config.py` needs;
  `recipes keys set|list` and the `click.Choice` pick it up automatically.

### 3. Importer wiring (`importers/hellofresh.py`)

- New injectable ctor arg `web_search: Callable[[str], list[Candidate]] | None`
  (same DI style as `extract`/`choose`). Default `_default_web_search`:
  resolves `get_key("brave")`; **no key → return `[]`** (never an error) and remember
  that the key was missing so the hint can be attached; with a key → delegate to
  `search_brave(title, self.client, key)`.
- In `_extract_outcome`, the online-lookup block becomes:
  1. `candidates = search(title, client)` (unchanged, first).
  2. If empty → `candidates = self.web_search(title)`.
  3. Unchanged: `choose` when >1, `fetch_recipe` on the pick.
- **Graceful degradation** — the online lookup (search, web fallback, or fetch) failing
  must no longer destroy a paid extraction. Wrap the whole lookup block:
  `except (RecipeManagerError, httpx.HTTPError): if card is None: raise` else keep
  `online = None` and proceed to the card-only merge. This is simultaneously the
  bundled backlog fix ("fetch fails after paid extraction → card-only") and the
  degradation path for Brave API errors.
- **Hint**: new field `ImportOutcome.hint: str | None = None`. When the outcome ends
  card-only (or errors with "Rezept nicht gefunden") *and* no brave key is configured,
  set `hint = "Tipp: `recipes keys set brave` aktiviert die Online-Titelsuche."`.
  CLI (`_finish`) prints it dim after the outcome line. No hint when a key exists —
  then the fallback genuinely found nothing / failed, and the error/card-only result
  speaks for itself.

Behavior matrix (title path, no QR):

| brave key | hellofresh search | brave fallback | fetch | result |
|---|---|---|---|---|
| any | hits | — | ok | online (+card merge) — unchanged |
| set | empty | hits | ok | online (+card merge) — **new** |
| set | empty | empty/error | — | card-only, or error if no card — like today |
| missing | empty | skipped | — | card-only + hint, or error + hint |
| any | any | any | fails | card-only if card exists (**fix**), else error |

### 4. `recipes doctor`

New row `Brave Search key (optional)` with detail `recipes keys set brave` — rendered
with a distinct optional marker (dim `○`/`✓`) and **excluded from the exit-code
conjunction**: a missing brave key never fails doctor.

### 5. Docs

- README: rewrite the "`--title` search is currently limited" caveat — now: works via
  Brave fallback when a key is set; `recipes keys set brave`; `--url` remains the
  key-free manual path.
- `sources/docs.md`, `importers/docs.md`, `cli/docs.md`: update via nori docs flow.
- `docs/backlog.md`: tick off the web-search item and the card-only-fallback
  nice-to-have.

## Testing (TDD, offline)

- `tests/test_web_search.py` (`httpx.MockTransport`): request carries site-restricted
  quoted query + token header; parses results; filters non-recipe URLs; dedupes
  normalized URLs; strips title suffix; `[]` on empty; `SourceNotFound` on 429/5xx and
  on malformed body.
- `tests/test_hellofresh_importer.py` additions: fallback consulted only when
  `search()` is empty; not consulted when it has hits; no key → card-only outcome with
  hint; web-search `SourceNotFound` → card-only (no error) when card exists;
  fetch-failure-after-extraction → card-only recipe (the fix); title-only + no key +
  no card → error with hint.
- `tests/test_doctor.py`: brave row shown; missing brave key alone → exit 0.
- Gates: `uv run pytest` and `uv run ruff check .` green before every commit.

## Live smoke test (finish line)

`recipes import hellofresh --title "Bunny Burger mit Beyond Meat" --no-open
--output /tmp/rm-test` finds the recipe online (pick the Beyond Meat variant if
several candidates appear). One-time setup: copy the Brave key into
`recipes keys set brave` (source: bx's config).

## Out of scope

- Global `--json` (separate backlog item), other search providers, retries/rate-limit
  handling beyond a single clean error, non-German locales.
