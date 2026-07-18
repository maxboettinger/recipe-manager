# recipe-manager — Design Spec

Date: 2026-07-18
Status: Approved by Max (brainstorming session)

## Purpose

A modular Python CLI (`recipes`) that consolidates recipes from scattered sources into
Paprika 3 with maximum metadata richness. v1 focuses on the `import` command with two
importers:

1. **hellofresh** — physical Hello Fresh (Germany) recipe cards, photographed front/back.
2. **url** — any recipe website supported by `recipe-scrapers` (500+ sites).

## Key decisions (with rationale)

| Decision | Choice | Why |
|---|---|---|
| Data strategy for cards | **Online-first, OCR merge** | hellofresh.de recipe pages embed full structured data (`__NEXT_DATA__`: per-serving amounts, markdown steps, tags, allergens, nutrition, images) — cleaner than any OCR. OCR fills gaps / offline fallback. |
| Recipe identification | **QR code first** | The card back's QR resolves (via redirect) to the canonical recipe URL. Local decode with `zxing-cpp` — free, exact, no LLM call in the happy path. |
| Vision extraction | **Gemini 3 Flash via OpenRouter** (`google/gemini-3-flash-preview`) | Best-ranked document-understanding model mid-2026; JSON-schema structured output; ~1–2 ct per card. Single vision call with both card sides beats two-stage OCR→LLM for photographed layout-heavy cards. |
| Paprika delivery | **`.paprikarecipes` file, API-ready design** | File import is the officially supported path: zero auth, photos embedded as base64, categories auto-created by name, syncs to all devices after one open. The reverse-engineered sync API is actively being hardened by Paprika — deferred to v2; we generate `uid`/`hash`/full JSON so the identical payload can be POSTed later. |
| Interactivity | **Rich preview → confirm/edit**, `--yes` for batches | Protects against OCR/matching errors without slowing batch runs. |
| Architecture | **Layered core + lightweight registry** (option B) | Modular without pluggy/entry-point overhead; upgradeable to a plugin system later. |
| Hello Fresh access | **Public pages only** | Recipe pages + public search page are fetchable without auth from a residential IP. We deliberately do NOT use scraped guest bearer tokens against `gw.hellofresh.com`. |

## CLI surface

```
recipes import hellofresh IMAGE... [--title TEXT] [--url URL] [--servings N] [--yes] [--offline] [--output DIR] [--no-open]
recipes import url URL... [--yes] [--output DIR] [--no-open]
recipes keys set|list|path        # interactive key storage (0600), env-var fallback
recipes config get|set|path       # TOML config
recipes doctor                    # checks keys, network, deps
```

Global: `--version`, `-v/--verbose`, `--json`. Built with Click; single shared rich
`Console`. Command name is `recipes` (package/distribution name stays `recipe-manager`).

### Hello Fresh import flow (per card)

1. **QR decode** back image locally (`zxing-cpp`) → follow redirects → canonical
   `hellofresh.de/recipes/<slug>-<id>` URL.
2. **Fallback (no/unreadable QR):** one vision-LLM extraction of both images (strict JSON
   schema, all fields nullable) → search hellofresh.de by title via the public search
   page's `__NEXT_DATA__` (also `--title` skips extraction for search). Multiple
   candidates → rich selection table.
3. **Fetch & parse** recipe page `__NEXT_DATA__` → `props.pageProps.ssrPayload.recipe`
   (primary), JSON-LD / recipe-scrapers as parse fallback. Browser UA +
   `Accept-Language: de-DE`, shared httpx session, polite throttling.
4. **Merge** (merge.py): online wins field-by-field; card extraction fills missing
   fields. `--offline` or not-found → OCR-only recipe. Extraction is lazy — never called
   when the QR path succeeded (cost: €0.00) unless data gaps require it.
5. **Preview & confirm**: rich panel (title, meta, ingredients, steps, photo/source).
   Actions: accept / edit field / skip. `--yes` auto-accepts.
6. **Export**: build `.paprikarecipe` JSON, download + resize hero image, bundle all
   confirmed recipes of the run into one `<name>.paprikarecipes` zip, then `open` it
   (macOS) so Paprika imports — unless `--no-open`.

## Architecture

`src/` layout, Python 3.13, uv-managed, hatchling build.

```
src/recipe_manager/
  models.py        # Canonical Recipe/Ingredient/Nutrition (Pydantic) — hub of all layers
  registry.py      # tiny importer registry (@register decorator)
  cli/             # Click wiring only — no business logic
    main.py        #   root group + shared Console; command modules registered by import
    import_cmd.py  keys_cmd.py  config_cmd.py  doctor_cmd.py
  importers/       # Orchestrators implementing the Importer protocol
    hellofresh.py  url.py
  sources/         # Pure fetch/parse services (injectable httpx.Client)
    hellofresh_web.py  qr.py  scraper.py
  extraction/
    vision.py      # OpenRouter client: images + JSON schema → CardExtraction;
                   # one retry on Pydantic validation failure (error fed back to model)
    card_schema.py # Hello Fresh card schema — nullable fields, qty per serving-count
  export/
    paprika.py     # Recipe → .paprikarecipe JSON → gzip → zip; photo download/resize/base64
  merge.py         # field-by-field merge policy (online wins, extraction fills)
  config.py        # dataclass ← TOML + env overrides; keys.json 0600
  ui.py            # rich preview panel, candidate picker, edit prompts
```

**Data flow:** `importer → Recipe → ui.preview → export/paprika`. Importers know nothing
about Paprika; the exporter knows nothing about sources. A new source = one importer
module + `@register`.

**Dependencies:** click, rich, httpx, pydantic, recipe-scrapers, zxing-cpp, pillow,
tomli-w. Dev: pytest, pytest-httpx, ruff.

## Error handling

- Exception hierarchy: `RecipeManagerError` → `ExtractionError`, `SourceNotFound`,
  `AmbiguousMatch`, `ExportError`, `ConfigError`. CLI layer catches and renders
  actionable rich messages; unexpected exceptions show a short message (+ traceback with
  `-v`).
- Batch runs isolate failures per card: report, continue, non-zero exit on any failure.
- Extraction: nullable-everything schema so partial cards don't fail; single retry with
  validation errors appended; clear cost-free abort if no API key configured.
- Network: timeouts, no automatic retry storms, graceful `--offline` degradation.

## Paprika field mapping

| Paprika field | Content |
|---|---|
| `name` | Full title incl. subtitle |
| `description` | Hello Fresh description |
| `ingredients` | Newline list; `Zutaten:` section + `Basiszutaten (aus Deiner Küche):` section for pantry items; amounts for chosen serving count (default 2, `--servings`) |
| `directions` | Numbered steps from `instructionsMarkdown`, step titles bolded (Paprika markdown) |
| `nutritional_info` | Text block: per portion + per 100 g |
| `servings` / `prep_time` / `total_time` / `difficulty` | Free-text strings from source |
| `categories` | `["HelloFresh"]` + tags (auto-created by Paprika on import) |
| `source` / `source_url` | `HelloFresh` / canonical URL |
| `image_url` + `photo_data` | Hero image URL + base64 JPEG (resized ≤2048px) |
| `notes` | Allergens, utensils, tips, card number, provenance line |
| `uid` / `hash` / `created` | Uppercase UUID4 / sha256 of sorted JSON / timestamp — API-push compatible |

## Config & keys

- `~/.config/recipe-manager/config.toml`: model id, output dir, default servings, etc.
  Env override `RECIPE_MANAGER_CONFIG` (tests). `recipes config path` prints location.
- `keys.json` written 0600, self-healing chmod. Resolution: CLI flag → env var
  (`OPENROUTER_API_KEY`) → stored key. `recipes keys set openrouter` prompts (no shell
  history leak).

## Testing

- pytest + Click `CliRunner`; `httpx.MockTransport` with fixture files (real saved
  `__NEXT_DATA__` JSON, search HTML).
- Fake extractor class → full import flow testable offline without keys.
- The two example card images in `examples/` serve as QR/extraction fixtures.
- One optional real-API smoke test, skipped unless keys present.

## Out of scope for v1 (explicit)

- Paprika sync-API push (`--push`) — v2; design keeps payload compatible.
- pluggy/entry-point plugin system — registry is upgrade-ready.
- Other importers (Notion, photos of cookbook pages, …) — add as importer modules later.
- Non-German Hello Fresh locales — code isolates locale in `hellofresh_web.py`.
