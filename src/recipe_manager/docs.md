# Noridoc: recipe_manager

Path: @/src/recipe_manager

### Overview

The `recipe_manager` package implements the `recipes` CLI, which imports recipes into Paprika 3 with maximum metadata richness. v1 ships two importers: photographed HelloFresh (Germany) recipe cards and generic recipe URLs via `recipe-scrapers`. The full design rationale lives in @/docs/superpowers/specs/2026-07-18-recipe-manager-design.md.

### How it fits into the larger codebase

This is the entire application; the package is exposed as the `recipes` console script via `pyproject.toml` (`recipe_manager.cli.main:cli`). The architecture is layered around a single canonical data model:

```
                 ┌──────────────┐
  images/URLs →  │  importers/  │  orchestrate the pipeline
                 └──────┬───────┘
        calls into      │ produces
  ┌─────────────┐  ┌────▼─────┐   ┌──────────┐
  │  sources/   │  │  Recipe  │──►│   ui.py  │ preview / confirm / edit
  │ extraction/ │  │(models.py)│  └────┬─────┘
  └─────────────┘  └──────────┘       │ accepted
                                 ┌────▼──────────┐
                                 │ export/paprika │ .paprikarecipes zip
                                 └───────────────┘
```

Key invariant from the design spec: importers know nothing about Paprika, and the exporter knows nothing about sources. Everything meets at the `Recipe` Pydantic model in @/src/recipe_manager/models.py — the hub of all layers.

### Core Implementation

Top-level modules (the layers live in subpackages @/src/recipe_manager/cli, @/src/recipe_manager/importers, @/src/recipe_manager/sources, @/src/recipe_manager/extraction, @/src/recipe_manager/export):

| Module | Role |
|---|---|
| `models.py` | Canonical `Recipe`/`Ingredient`/`Step`/`Nutrition` (Pydantic) plus `ImportOutcome`, the per-item result envelope (`source_ref` + either `recipe` or `error`, plus an optional `hint` for advisory messages like the Brave-key tip) used to isolate batch failures. |
| `merge.py` | `card_to_recipe()` converts a vision `CardExtraction` into a `Recipe` (picking the amount column for the chosen serving count, falling back to the 2-person column); `merge_recipes(online, card)` implements the online-wins policy: copy the online recipe, then fill any empty field from the card, plus a special-case backfill for `nutrition.per_100g` (online pages only carry per-portion values, so a non-empty online `Nutrition` would otherwise block the card's per-100g data). |
| `config.py` | `Config` dataclass (`vision_model`, `output_dir`, `default_servings`) loaded from `~/.config/recipe-manager/config.toml`; `RECIPE_MANAGER_CONFIG` env var overrides the directory (used heavily by tests). Unknown TOML keys are silently dropped, but a *known* key with the wrong TOML type (checked via `typing.get_type_hints(Config)`) raises `ConfigError`. API keys live in `keys.json`, written via `os.open(..., 0o600)` (mode set at creation time); if the file already exists, `set_key` `chmod`s it to `0600` first — before reading or rewriting it — to self-heal loose permissions on a pre-existing file rather than leaving the old mode in place while it's read. `get_key()` resolution order: environment variable (see `KEY_ENV`) beats the stored key. `KEY_ENV` covers `openrouter` and `brave` (`BRAVE_SEARCH_API_KEY`) — the latter powers the online title-search fallback in @/src/recipe_manager/sources/web_search.py and is optional (see `doctor` in @/src/recipe_manager/cli/docs.md). |
| `registry.py` | Minimal importer registry: a module-level dict plus a `@register` class decorator keyed on the class's `name` attribute. Deliberately tiny — the spec keeps it upgrade-ready for a plugin system without pluggy/entry-point overhead. Typed against a `_NamedImporter(Protocol)` (which declares `name: str`) using PEP 695 generic syntax, `def register[T: _NamedImporter](cls: type[T]) -> type[T]`, so mypy can verify any registered class actually has a `name` attribute; the runtime mapping behavior is unchanged. |
| `ui.py` | Rich-based terminal interaction (German-language strings): `preview()` panel, `confirm()` y/e/s loop (`assume_yes` short-circuits for `--yes`), `_edit()` restricted to `EDITABLE_FIELDS` scalar fields, and `pick_candidate()` table for ambiguous search results. |
| `console.py` | The shared Rich `Console()` instance, in its own module so it has no dependents other than being imported. @/src/recipe_manager/cli/main.py re-exports it for backward compatibility; `ui.py` imports it directly rather than from `cli.main`, removing the former ui→cli reverse dependency. |
| `errors.py` | Exception hierarchy rooted at `RecipeManagerError` (`ConfigError`, `ExtractionError`, `SourceNotFound`, `AmbiguousMatch` with a `candidates` payload, `ExportError`). The CLI layer catches only this root type. |

### Things to Know

- `Recipe` uses empty-string/empty-list defaults rather than `None` for most fields; `merge.py::_empty()` treats `None`, `""`, `[]`, `{}` and an all-empty `Nutrition` as "missing" — this convention is what makes the field-by-field merge work.
- `merge_recipes` iterates `Recipe.model_fields`, so adding a field to the model automatically includes it in the merge policy.
- Fields backfilled from the card (`merge.py::_copy_container`) are copied, not assigned by reference: list elements that are pydantic models (e.g. `Ingredient`, `Step`) are `model_copy(deep=True)`'d and dicts are shallow-copied, so the merged `Recipe` never aliases mutable containers still held by the original `CardExtraction`-derived recipe.
- Config and key storage share `config_dir()`; every test that touches config sets `RECIPE_MANAGER_CONFIG` to a temp dir.
- The shared Rich `Console` lives in @/src/recipe_manager/console.py (not `cli/main.py`); `ui.py` and every CLI command module import it from there.
- User-facing strings (prompts, previews) are intentionally German — the tool targets hellofresh.de and German recipe cards.

Created and maintained by Nori.
