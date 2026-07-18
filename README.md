# recipe-manager

[![CI](https://github.com/maxboettinger/recipe-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/maxboettinger/recipe-manager/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/recipe-manager.svg)](https://pypi.org/project/recipe-manager/)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A CLI (`recipes`) that imports recipes into [Paprika 3](https://www.paprikaapp.com/)
with maximum metadata richness. v1 ships two importers:

- **hellofresh** — photographed Hello Fresh (Germany) recipe cards (front/back), or a
  direct hellofresh.de recipe URL.
- **url** — any of the 500+ sites supported by [`recipe-scrapers`](https://github.com/hhursev/recipe-scrapers).

Recipes are written as a `.paprikarecipes` archive (Paprika's native import format —
zero auth, photos embedded, categories auto-created) and opened in Paprika automatically.

## Installation

```bash
uv tool install recipe-manager
```

or

```bash
pipx install recipe-manager
```

Either installs the `recipes` command on your PATH.

From source (for local development, see [Development](#development) below for the
full setup):

```bash
uv sync
```

## Quickstart

```bash
# Optional but recommended: enables photo-only card extraction (no readable QR / no match).
recipes keys set openrouter

# Photograph both sides of a Hello Fresh card and import:
recipes import hellofresh front.jpg back.jpg

# Or import directly from a known recipe URL (no photo needed):
recipes import hellofresh --url "https://www.hellofresh.de/recipes/<slug>-<id>"

# Or import from any recipe website:
recipes import url "https://example.com/some-recipe"
```

Each run shows a preview (title, ingredients, steps, photo) and asks
`[y]es / [e]dit / [s]kip` before writing anything. Pass `--yes` to accept
everything without prompting (useful for batches).

## Commands

| Command | Description |
|---|---|
| `recipes import hellofresh IMAGE...` | Import from photographed card(s); see options below. |
| `recipes import url URL...` | Import one or more recipes from any supported website. |
| `recipes keys set\|list\|path` | Store/inspect/locate API keys (`openrouter`, `brave`). |
| `recipes config get\|set\|path` | Read/write config (`vision_model`, `output_dir`, `default_servings`). |
| `recipes doctor` | Check Python version, QR decoder, keys, config dir, and network reachability. |

`import hellofresh` options: `--title TEXT` (search by title, skip extraction),
`--url URL` (exact recipe URL, skips QR/search entirely), `--servings N` (2-4,
rejected outside that range; defaults to `default_servings` from config), `--yes`,
`--offline` (card images only, no web lookups), `--output DIR`, `--no-open`
(don't launch Paprika). `import url` shares `--yes`, `--output`, `--no-open`.

Every command supports `-v/--verbose` (show tracebacks) and `--version`. A global
`--json` flag (before the subcommand, e.g. `recipes --json import hellofresh ...`
or `recipes --json doctor`) switches `import` and `doctor` to a single
machine-readable JSON object on stdout instead of rich output; `import` also
becomes non-interactive in this mode (confirmation and candidate prompts are
skipped, first candidate is taken). The `{"ok": false, "error": "..."}` envelope
covers any error raised inside a command (bad config, network error, and so on) and
exits 1 instead of printing rich error text. It does not cover Click's own usage
errors (unknown flags, `--servings 5` outside the allowed range): those exit 2 with
plain usage text on stderr and nothing on stdout, before the command body — and
therefore `--json` — ever runs. Note also that `--json` does not imply `--no-open`;
pass `--no-open` explicitly in automation to avoid launching Paprika.

## How the Hello Fresh pipeline works

1. **QR first.** The card back's QR code is decoded locally with `zxing-cpp` (free,
   exact, no LLM call) and resolved to the canonical `hellofresh.de/recipes/<slug>`
   URL, which is then fetched and parsed directly.
2. **Fallback: vision extraction + online search.** If no QR is present or it doesn't
   decode, both card images are sent to a vision LLM (Gemini via OpenRouter, one call,
   strict JSON schema) to read the title/ingredients/steps off the photos. The
   extracted title is then searched on hellofresh.de (falling back to Brave Search,
   see below) to find and fetch the matching online recipe page, which has cleaner
   structured data than OCR alone.
3. **Merge.** Online data wins field-by-field; the card extraction fills in anything
   the online page is missing. If nothing is found online (or `--offline` is passed),
   the card-only extraction is used as-is.

**Known v1 limitations, worth knowing:**

- **QR reliability.** A clean QR photo decodes essentially every time, and a small
  retry ladder (contrast enhancement + upscaling) recovers low-resolution shots. A
  photo taken at a steep angle can still fail (perspective distortion is not
  corrected). If that happens, the fallback path (above) kicks in automatically as
  long as the card images are still passed in.
- **`--title` search uses a web-search fallback.** hellofresh.de's live search page no
  longer server-renders results, so the importer first tries it, then falls back to the
  Brave Search API restricted to `hellofresh.de/recipes`. The fallback needs a (free)
  Brave Search API key: `recipes keys set brave` (or `BRAVE_SEARCH_API_KEY`). Without a
  key, title search degrades to card-only data (or, with no card images at all, to an
  error) and prints a hint either way; `--url` remains the key-free manual path.
- **Vision extraction needs a key.** The photo-based fallback (step 2 above) calls
  out to OpenRouter and requires `recipes keys set openrouter` first; without a key
  it fails fast with a clear error (cost: $0, no partial charges).
- **One card per run.** If you pass images from *multiple different* cards in a
  single invocation and *any* QR resolves, the non-QR images are silently ignored
  (only the resolved QR recipes are imported). Run each card separately to be safe.

## Configuration & keys

- Config: `~/.config/recipe-manager/config.toml` (override the directory with the
  `RECIPE_MANAGER_CONFIG` env var). Run `recipes config path` to print the exact
  location on your machine.
- Keys: `~/.config/recipe-manager/keys.json`, written with `0600` permissions and
  never echoed to the terminal or shell history. Run `recipes keys path` to print
  the location. Resolution order: environment variable (`OPENROUTER_API_KEY`,
  `BRAVE_SEARCH_API_KEY`) beats the stored key.
- Optional: `recipes keys set brave` enables the `--title` web-search fallback (see
  above); without it, title search still works but degrades to card-only data (or, with
  no card images at all, to an error).
- Run `recipes doctor` any time to check that everything (Python version, QR
  decoder, key, config dir, network) is in order.
- The CLI's user-facing output (prompts, confirmations, error text) is intentionally
  German — the tool targets HelloFresh Germany.

## Development

```bash
uv sync                        # install deps into .venv
uv run pytest                  # run the test suite (offline — no network/keys needed)
uv run ruff check .            # lint
uv run ruff format --check .   # formatting
uv run mypy src                # type check
```

The full gate is:
`uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy src`.
`pre-commit` (see `.pre-commit-config.yaml`) only covers `ruff` lint/format plus a few
hygiene hooks — not `pytest`/`mypy` — so run the full gate manually before pushing; CI
runs it on every push/PR. Run `uv run pre-commit install` once to enable the git hook,
or `uv run pre-commit run --all-files` to run it manually.

**Example card photos.** The sample Hello Fresh card photos used for manual testing
(`examples/*.jpg|jpeg|png`) are not distributed in this repository — they're
copyrighted HelloFresh material. The default `pytest` run is fully offline and does
not need them. The `-m live` QR/vision example tests (`tests/test_live_vision.py`)
that exercise the real extraction pipeline against those photos automatically skip
when the files aren't present locally (or when no `openrouter` key is configured).

Architecture: `src/recipe_manager/{importers,sources,extraction,export}` — importers
orchestrate, sources fetch/parse, extraction handles vision calls, export builds the
Paprika archive. See `docs/superpowers/specs/2026-07-18-recipe-manager-design.md` for
the full design spec.
