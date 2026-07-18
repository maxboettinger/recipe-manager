# Web-Search Fallback for `--title` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When hellofresh.de's own search returns no candidates for `--title`, fall back to the Brave Search API (`site:hellofresh.de/recipes "<title>"`) so title imports work again; never discard a paid vision extraction when the online lookup fails.

**Architecture:** New pure service `sources/web_search.py` (injectable `httpx.Client`, returns the existing `Candidate` shape) wired into `HelloFreshImporter._extract_outcome` as a second-chance lookup after `search()`. Key resolved via the existing `config.py` pattern (`BRAVE_SEARCH_API_KEY` env → `keys.json`). Degradation is silent-but-hinted: no key or API failure → today's card-only behavior plus a dim hint line rendered by the CLI from a new `ImportOutcome.hint` field.

**Tech Stack:** Python 3.13, uv, httpx (+ `httpx.MockTransport` for tests), Click, pytest, ruff.

Spec: `docs/superpowers/specs/2026-07-18-web-search-title-fallback-design.md`

## Global Constraints

- Public pages only: never call `gw.hellofresh.com`, never use tokens scraped from HTML. (Brave API is fine; the URLs it returns are the same public recipe pages.)
- Every commit: `uv run pytest` and `uv run ruff check .` must pass (run both before each commit).
- Run everything with `uv run …` from the repo root `/Users/max/github/recipe-manager`.
- Match existing code style: `from __future__ import annotations`, plain functions in `sources/`, dependency-injected callables in importers, German user-facing strings.
- ruff line-length is per `pyproject.toml` (100); keep lines within it.

---

### Task 1: Brave search service module

**Files:**
- Create: `src/recipe_manager/sources/web_search.py`
- Create: `tests/test_web_search.py`
- Modify: `src/recipe_manager/config.py:16` (add `brave` to `KEY_ENV`)

**Interfaces:**
- Consumes: `Candidate` dataclass from `recipe_manager.sources.hellofresh_web` (fields `title: str`, `url: str`); `SourceNotFound` from `recipe_manager.errors`.
- Produces: `search_brave(title: str, client: httpx.Client, api_key: str) -> list[Candidate]` and module constant `BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"`. Also `KEY_ENV["brave"] == "BRAVE_SEARCH_API_KEY"` (Task 2 and 3 rely on `get_key("brave")`; `recipes keys set brave` starts working automatically because `keys_cmd.py` derives its `click.Choice` from `KEY_ENV`).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_web_search.py`:

```python
from __future__ import annotations

import httpx
import pytest

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.web_search import search_brave


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def brave_response(results):
    return httpx.Response(200, json={"web": {"results": results}})


def test_sends_site_restricted_query_and_token():
    seen = {}

    def handler(request):
        seen["params"] = dict(request.url.params)
        seen["token"] = request.headers.get("X-Subscription-Token")
        return brave_response([])

    with make_client(handler) as client:
        assert search_brave("Bunny Burger", client, "KEY123") == []
    assert seen["token"] == "KEY123"
    assert seen["params"]["q"] == 'site:hellofresh.de/recipes "Bunny Burger"'


def test_parses_filters_dedupes_and_strips_title_suffix():
    results = [
        {
            "title": "Bunny Burger mit Beyond Meat Rezept | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/bunny-burger-abc123?utm_source=x",
        },
        {  # same recipe, fragment variant -> deduped away
            "title": "Bunny Burger mit Beyond Meat Rezept | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/bunny-burger-abc123#steps",
        },
        {  # search page itself -> filtered
            "title": "Rezepte | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/search?q=bunny",
        },
        {  # non-recipe hellofresh page -> filtered
            "title": "Blog", "url": "https://www.hellofresh.de/blog/bunny-burger",
        },
        {  # foreign domain -> filtered
            "title": "Reddit", "url": "https://www.reddit.com/r/hellofresh/abc",
        },
        {  # no www, plain "| HelloFresh" suffix -> kept, suffix stripped
            "title": "Zweiter Treffer | HelloFresh",
            "url": "https://hellofresh.de/recipes/zweiter-treffer-def456",
        },
    ]
    with make_client(lambda r: brave_response(results)) as client:
        candidates = search_brave("Bunny Burger", client, "k")
    assert [c.url for c in candidates] == [
        "https://www.hellofresh.de/recipes/bunny-burger-abc123",
        "https://hellofresh.de/recipes/zweiter-treffer-def456",
    ]
    assert candidates[0].title == "Bunny Burger mit Beyond Meat"
    assert candidates[1].title == "Zweiter Treffer"


def test_caps_at_ten_candidates():
    results = [
        {"title": f"R{i}", "url": f"https://www.hellofresh.de/recipes/r-{i}"} for i in range(15)
    ]
    with make_client(lambda r: brave_response(results)) as client:
        assert len(search_brave("R", client, "k")) == 10


def test_empty_and_missing_results_return_empty_list():
    with make_client(lambda r: httpx.Response(200, json={})) as client:
        assert search_brave("x", client, "k") == []
    with make_client(lambda r: httpx.Response(200, json={"web": None})) as client:
        assert search_brave("x", client, "k") == []


def test_http_error_raises_source_not_found():
    with make_client(lambda r: httpx.Response(429, json={"error": "rate limit"})) as client:
        with pytest.raises(SourceNotFound, match="429"):
            search_brave("x", client, "k")


def test_invalid_json_raises_source_not_found():
    with make_client(lambda r: httpx.Response(200, text="<html>not json</html>")) as client:
        with pytest.raises(SourceNotFound):
            search_brave("x", client, "k")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_web_search.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'recipe_manager.sources.web_search'`

- [ ] **Step 3: Implement the module and the KEY_ENV entry**

Create `src/recipe_manager/sources/web_search.py`:

```python
from __future__ import annotations

import re

import httpx

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.hellofresh_web import Candidate

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
# Recipe pages only: a non-empty slug, not the search page; group(0) is the
# canonical URL with query/fragment stripped.
RECIPE_URL = re.compile(
    r"^https?://(?:www\.)?hellofresh\.de/recipes/(?!search(?:$|[/?#]))[^/?#]+"
)
TITLE_SUFFIX = re.compile(r"\s*(?:Rezept\s*)?\|\s*HelloFresh\s*$", re.IGNORECASE)


def search_brave(title: str, client: httpx.Client, api_key: str) -> list[Candidate]:
    """Find hellofresh.de recipe pages for a title via the Brave Search API."""
    resp = client.get(
        BRAVE_ENDPOINT,
        params={"q": f'site:hellofresh.de/recipes "{title}"', "count": 10},
        headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
    )
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"Brave Search returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
    try:
        results = ((resp.json() or {}).get("web") or {}).get("results") or []
    except ValueError as exc:
        raise SourceNotFound(f"Brave Search returned invalid JSON: {exc}") from exc
    found: dict[str, str] = {}
    for item in results:
        if not isinstance(item, dict):
            continue
        url, item_title = item.get("url"), item.get("title")
        if not (isinstance(url, str) and isinstance(item_title, str)):
            continue
        match = RECIPE_URL.match(url)
        if match:
            found.setdefault(match.group(0), TITLE_SUFFIX.sub("", item_title).strip())
    return [Candidate(title=title, url=url) for url, title in list(found.items())[:10]]
```

In `src/recipe_manager/config.py`, change line 16:

```python
KEY_ENV = {
    "openrouter": "OPENROUTER_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "brave": "BRAVE_SEARCH_API_KEY",
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_web_search.py tests/test_cli_keys_config.py -v`
Expected: all PASS (keys tests confirm `brave` slots into `keys set|list` for free)

- [ ] **Step 5: Full gate + commit**

```bash
uv run pytest && uv run ruff check .
git add src/recipe_manager/sources/web_search.py src/recipe_manager/config.py tests/test_web_search.py
git commit -m "feat: Brave web-search service for hellofresh recipe URLs"
```

---

### Task 2: Importer fallback wiring + card-only degradation fix + hint

**Files:**
- Modify: `src/recipe_manager/models.py` (add `hint` to `ImportOutcome`, currently the trailing dataclass)
- Modify: `src/recipe_manager/importers/hellofresh.py` (ctor + `_extract_outcome`)
- Test: `tests/test_hellofresh_importer.py`

**Interfaces:**
- Consumes: `search_brave(title, client, api_key) -> list[Candidate]` from Task 1; `get_key("brave")` from `recipe_manager.config`.
- Produces: `HelloFreshImporter.__init__(..., web_search: Callable[[str], list[Candidate]] | None = None)`; `ImportOutcome.hint: str | None = None` (Task 3's CLI rendering relies on it); module constant `HINT_BRAVE` in `importers/hellofresh.py` with exact value `"Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche."`.

**Behavior being implemented (from spec):**
1. `search()` empty → consult `web_search` (default: Brave via `get_key("brave")`, no key → `[]`).
2. Any failure of the online lookup (search, web fallback, or fetch) with a card extraction present → keep the card-only recipe instead of erroring (this is the bundled "don't discard a paid extraction" backlog fix). Without a card, the error propagates as today.
3. When the outcome ends without an online recipe on the title path (not `--offline`) and no brave key is configured → `hint = HINT_BRAVE` on the outcome (both success-card-only and error outcomes).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_hellofresh_importer.py` (and extend the imports at the top with `from unittest.mock import patch` — already present — plus nothing else new; `Candidate`, `CardExtraction`, `SourceNotFound` are already imported):

```python
FALLBACK = [Candidate("Bunny Burger", "https://www.hellofresh.de/recipes/b-1")]


def test_web_search_consulted_only_when_search_empty():
    seen = []

    def fake_web_search(title):
        seen.append(title)
        return FALLBACK

    imp = HelloFreshImporter(Config(), client=object(), web_search=fake_web_search)
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
    ):
        outcomes = imp.run([], title="Bunny Burger")
    assert seen == ["Bunny Burger"]
    assert outcomes[0].recipe is ONLINE
    assert outcomes[0].error is None


def test_web_search_skipped_when_search_has_hits():
    seen = []
    imp = HelloFreshImporter(
        Config(), client=object(), web_search=lambda t: seen.append(t) or []
    )
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=FALLBACK),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
    ):
        outcomes = imp.run([], title="Bunny Burger")
    assert seen == []
    assert outcomes[0].recipe is ONLINE


def test_no_brave_key_degrades_to_card_with_hint():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert "keys set brave" in outcomes[0].hint


def test_web_search_failure_keeps_card_recipe():
    card = CardExtraction(title="Bunny Burger")

    def broken_web_search(title):
        raise SourceNotFound("Brave Search returned 500")

    imp = HelloFreshImporter(
        Config(), client=object(), extract=lambda images: card, web_search=broken_web_search
    )
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value="key"),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert outcomes[0].hint is None


def test_fetch_failure_after_extraction_keeps_card_recipe():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=FALLBACK),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe",
            side_effect=SourceNotFound("bot challenge"),
        ),
        patch("recipe_manager.importers.hellofresh.get_key", return_value="key"),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"


def test_title_only_not_found_error_carries_hint_without_key():
    imp = HelloFreshImporter(Config(), client=object())
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Unbekanntes Rezept")
    assert "Rezept nicht gefunden" in outcomes[0].error
    assert "keys set brave" in outcomes[0].hint
```

Also update the existing `test_title_only_search_not_found_is_error` (it currently lets the default `web_search` hit the real `get_key`, which would read the developer's real keys.json and then call Brave with the dummy `client=object()`):

```python
def test_title_only_search_not_found_is_error():
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: None)
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Unbekanntes Rezept")
    assert outcomes[0].error is not None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_hellofresh_importer.py -v`
Expected: new tests FAIL (`TypeError: unexpected keyword argument 'web_search'`, missing `hint` attribute); pre-existing tests PASS.

- [ ] **Step 3: Implement**

In `src/recipe_manager/models.py`, extend the dataclass at the bottom:

```python
@dataclass
class ImportOutcome:
    source_ref: str
    recipe: Recipe | None = None
    error: str | None = None
    hint: str | None = None
```

In `src/recipe_manager/importers/hellofresh.py`:

Add to the imports (`get_key` is already imported from `recipe_manager.config`):

```python
from recipe_manager.sources.web_search import search_brave
```

Add the module constant after the imports:

```python
HINT_BRAVE = "Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche."
```

Extend `__init__` (new parameter after `choose`):

```python
    def __init__(
        self,
        config: Config,
        client: httpx.Client | None = None,
        extract: Callable[[list[Path]], CardExtraction] | None = None,
        choose: Callable[[list[Candidate]], Candidate | None] | None = None,
        web_search: Callable[[str], list[Candidate]] | None = None,
    ):
        self.config = config
        self.client = client or new_client()
        self.extract = extract or self._default_extract
        self.choose = choose or (lambda candidates: candidates[0])
        self.web_search = web_search or self._default_web_search
```

Add the default web-search method after `_default_extract`:

```python
    def _default_web_search(self, title: str) -> list[Candidate]:
        api_key = get_key("brave")
        if not api_key:
            return []
        return search_brave(title, self.client, api_key)
```

Replace `_extract_outcome` entirely:

```python
    def _extract_outcome(
        self, images: list[Path], title: str | None, servings: int, offline: bool
    ) -> ImportOutcome:
        ref = title or ", ".join(p.name for p in images)
        hint: str | None = None
        try:
            card = self.extract(images) if images else None
            if not title and card:
                title = " ".join(p for p in [card.title, card.subtitle] if p).strip() or None
            online = None
            if title and not offline:
                try:
                    candidates = search(title, self.client)
                    if not candidates:
                        candidates = self.web_search(title)
                    if candidates:
                        picked = (
                            self.choose(candidates) if len(candidates) > 1 else candidates[0]
                        )
                        if picked:
                            online = fetch_recipe(picked.url, self.client, servings)
                except (RecipeManagerError, httpx.HTTPError):
                    # A failed online lookup must not discard a paid extraction.
                    if card is None:
                        raise
                if online is None and not get_key("brave"):
                    hint = HINT_BRAVE
            card_recipe = card_to_recipe(card, servings) if card else None
            recipe = merge_recipes(online, card_recipe)
            if recipe is None:
                raise SourceNotFound(f"Rezept nicht gefunden: {ref}")
            return ImportOutcome(ref, recipe=recipe, hint=hint)
        except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError) as exc:
            return ImportOutcome(ref, error=str(exc), hint=hint)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_hellofresh_importer.py -v`
Expected: all PASS

- [ ] **Step 5: Full gate + commit**

```bash
uv run pytest && uv run ruff check .
git add src/recipe_manager/models.py src/recipe_manager/importers/hellofresh.py tests/test_hellofresh_importer.py
git commit -m "feat: fall back to Brave web search for --title; keep card recipe when online lookup fails"
```

---

### Task 3: CLI — render hint, doctor optional brave check

**Files:**
- Modify: `src/recipe_manager/cli/import_cmd.py:29-40` (`_finish` loop)
- Modify: `src/recipe_manager/cli/doctor_cmd.py`
- Test: `tests/test_doctor.py`, `tests/test_cli_import.py`

**Interfaces:**
- Consumes: `ImportOutcome.hint` from Task 2; `config.get_key("brave")` from Task 1.
- Produces: user-visible behavior only (no new APIs).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_doctor.py`:

```python
def test_doctor_brave_key_is_optional(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["doctor"])
    assert result.exit_code == 0  # missing brave key never fails doctor
    assert "brave" in result.output.lower()
    assert "optional" in result.output.lower()
```

Append to `tests/test_cli_import.py` (mirror its existing style for invoking `import hellofresh` — it patches `HelloFreshImporter.run`; follow the file's existing fixtures/patch targets):

```python
def test_hint_is_rendered(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    outcome = ImportOutcome(
        "Bunny Burger",
        recipe=Recipe(title="Bunny Burger"),
        hint="Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche.",
    )
    with patch.object(HelloFreshImporter, "run", return_value=[outcome]):
        result = CliRunner().invoke(
            cli,
            ["import", "hellofresh", "--title", "Bunny Burger", "--yes", "--no-open",
             "--output", str(tmp_path)],
        )
    assert "keys set brave" in result.output
```

(Adjust imports in that test file as needed: `ImportOutcome`, `Recipe`, `HelloFreshImporter`, `patch`, `CliRunner`, `cli` — check which are already imported before adding.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_doctor.py tests/test_cli_import.py -v`
Expected: `test_doctor_brave_key_is_optional` FAILS (no "optional"/"brave" row yet), `test_hint_is_rendered` FAILS (hint never printed).

- [ ] **Step 3: Implement**

In `src/recipe_manager/cli/import_cmd.py`, replace the outcome loop inside `_finish`:

```python
    for outcome in outcomes:
        if outcome.error:
            failed = True
            console.print(f"[red]✗ {outcome.source_ref}: {outcome.error}[/]")
            if outcome.hint:
                console.print(f"[dim]{outcome.hint}[/]")
            continue
        if outcome.hint:
            console.print(f"[dim]{outcome.hint}[/]")
        recipe = ui.confirm(outcome.recipe, assume_yes=yes)
        if recipe:
            accepted.append(recipe)
        else:
            console.print(f"[dim]Übersprungen: {outcome.recipe.title}[/]")
```

In `src/recipe_manager/cli/doctor_cmd.py`, replace the `doctor` body's checks/loop (4-tuples with a `required` flag; optional misses render as yellow `○` and never flip `ok`):

```python
@cli.command("doctor")
@handle_errors
def doctor() -> None:
    """Check that recipe-manager is ready to use."""
    checks = [
        ("Python >= 3.13", sys.version_info >= (3, 13), sys.version.split()[0], True),
        ("QR decoder (zxing-cpp)", _check_zxing(), "", True),
        ("OpenRouter key", bool(config.get_key("openrouter")),
         "recipes keys set openrouter", True),
        ("Brave Search key (optional)", bool(config.get_key("brave")),
         "recipes keys set brave — aktiviert die Online-Titelsuche", False),
        ("Config dir", True, str(config.config_dir()), True),
        ("hellofresh.de reachable", _check_network(), "", True),
    ]
    table = Table(title="recipes doctor")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail", style="dim")
    ok = True
    for name, passed, detail, required in checks:
        ok = ok and (passed or not required)
        symbol = "[green]✓[/]" if passed else ("[red]✗[/]" if required else "[yellow]○[/]")
        table.add_row(name, symbol, detail)
    console.print(table)
    if not ok:
        raise SystemExit(1)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_doctor.py tests/test_cli_import.py -v`
Expected: all PASS (including the two pre-existing doctor tests)

- [ ] **Step 5: Full gate + commit**

```bash
uv run pytest && uv run ruff check .
git add src/recipe_manager/cli/import_cmd.py src/recipe_manager/cli/doctor_cmd.py tests/test_doctor.py tests/test_cli_import.py
git commit -m "feat: render brave hint in import output; doctor shows optional brave key check"
```

---

### Task 4: Documentation

**Files:**
- Modify: `README.md` (the "Known v1 limitations" bullet "`--title` search is currently limited", around line 80; also mention the brave key wherever keys are introduced)
- Modify: `docs/backlog.md` (tick two items)
- Modify: `src/recipe_manager/sources/docs.md`, `src/recipe_manager/importers/docs.md`, `src/recipe_manager/cli/docs.md` — via the nori docs flow (`updating-noridocs` skill / `nori-change-documenter` agent), per the user's global CLAUDE.md.

**Interfaces:** none (docs only).

- [ ] **Step 1: README caveat rewrite**

Replace the "`--title` search is currently limited." bullet with (adapt surrounding prose as needed):

```markdown
- **`--title` search uses a web-search fallback.** hellofresh.de's live search page no
  longer server-renders results, so the importer first tries it, then falls back to the
  Brave Search API restricted to `hellofresh.de/recipes`. The fallback needs a (free)
  Brave Search API key: `recipes keys set brave` (or `BRAVE_SEARCH_API_KEY`). Without a
  key, title search degrades to card-only data and prints a hint; `--url` remains the
  key-free manual path.
```

- [ ] **Step 2: Tick off the backlog items**

In `docs/backlog.md`: move/mark the "Web-search fallback for `--title`" item and the "fall back to the card-only recipe when title-search *fetch* fails" nice-to-have as done (e.g. a new "## Done in v1.1" section with both items and the date 2026-07-18).

- [ ] **Step 3: Update noridocs**

Run the nori docs flow for the changed modules (`sources/docs.md`: new `web_search.py` section + soften the "Live search limitation" note; `importers/docs.md`: fallback order, `web_search` DI arg, card-only degradation, hint; `cli/docs.md`: doctor optional check, hint rendering).

- [ ] **Step 4: Full gate + commit**

```bash
uv run pytest && uv run ruff check .
git add README.md docs/backlog.md src/recipe_manager/sources/docs.md src/recipe_manager/importers/docs.md src/recipe_manager/cli/docs.md
git commit -m "docs: document Brave web-search fallback for --title"
```

---

### Task 5: Live smoke test (main session, not a subagent)

**Files:** none (verification only; possibly `~/.config/recipe-manager/keys.json` via `recipes keys set brave`).

- [ ] **Step 1: One-time key setup** — copy the Brave key from bx's config into recipe-manager's keys store:

```bash
python3 -c "import json;print(json.load(open('/Users/max/Library/Application Support/brave-search/config.json'))['api_key'])" \
  | uv run recipes keys set brave
uv run recipes keys list   # expect: brave: set
```

- [ ] **Step 2: Doctor sanity**

Run: `uv run recipes doctor`
Expected: exit 0, brave row shows `✓`.

- [ ] **Step 3: Live import**

```bash
mkdir -p /tmp/rm-test
uv run recipes import hellofresh --title "Bunny Burger mit Beyond Meat" --no-open --output /tmp/rm-test --yes
```

Expected: Brave fallback finds the recipe (hellofresh search returns `[]` live), fetch + parse succeed, `✓ 1 Rezept(e) → /tmp/rm-test/….paprikarecipes`. If multiple candidates trigger the interactive picker, re-run without `--yes` and pick the Beyond Meat variant. Inspect the archive (`unzip -l`) to confirm the recipe JSON exists.

- [ ] **Step 4: Report** — include the actual command output in the final summary (verification-before-completion).
