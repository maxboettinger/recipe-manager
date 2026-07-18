# Noridoc: export

Path: @/src/recipe_manager/export

### Overview

Converts canonical `Recipe` objects into Paprika 3's native import format: each recipe becomes a gzip-compressed JSON `.paprikarecipe` blob, all confirmed recipes of a run are bundled into one `.paprikarecipes` zip, and the file is opened in Paprika (macOS `open`) so the app imports it.

### How it fits into the larger codebase

The only caller is `_finish()` in @/src/recipe_manager/cli/import_cmd.py, which downloads hero photos (`download_photo`) and passes `(Recipe, photo_bytes | None)` tuples to `build_archive`. Per the layering invariant, nothing here knows where a recipe came from — the module reads only @/src/recipe_manager/models.py fields.

### Core Implementation

`to_paprika_dict` flattens the structured `Recipe` into Paprika's flat text fields:

| Paprika field | Built from |
|---|---|
| `ingredients` | Newline list; when pantry items exist, split into a `Zutaten:` section and a `Basiszutaten (aus Deiner Küche):` section |
| `directions` | Numbered steps, step titles bolded as `**Title:**` (Paprika renders markdown) |
| `nutritional_info` | `Pro Portion:` and `Pro 100 g:` text blocks |
| `notes` | Allergens, utensils, tips, card number line, free-form notes, plus a provenance line "Importiert mit recipe-manager am YYYY-MM-DD." |
| `categories` | Passed through as a list — Paprika auto-creates categories by name on import |
| `photo` / `photo_data` / `photo_hash` | `<UID>.jpg` name, base64 JPEG, sha256 — only when photo bytes were provided |
| `uid` / `hash` / `created` | Uppercase UUID4; sha256 of the sorted-key JSON payload (excluding `hash` itself); timestamp |

Photos are normalized by `prepare_photo` (RGB JPEG, ≤2048 px, quality 85); `download_photo` returns `None` on any HTTP or image error, so a broken image never blocks an export. `build_archive` names the file after the single recipe's sanitized title, or `recipes-<timestamp>` for batches, and de-duplicates entry names inside the zip by appending the index. If the target path already exists on disk, `build_archive` appends a `" (2)"`, `" (3)"`, ... suffix (before the `.paprikarecipes` extension) until it finds a free name — it never overwrites an existing archive.

### Things to Know

- The `uid`/`hash`/`created` fields exist so the identical JSON payload can be POSTed to Paprika's sync API for a future `--push` feature (v2 in the design spec) — file import itself doesn't require them.
- The zip uses `ZIP_STORED` (no zip-level compression) because each entry is already gzip-compressed — this is the format Paprika expects.
- `open_in_paprika` is a no-op on non-macOS platforms; `--no-open` skips it entirely.
- `_safe_filename` strips filesystem-hostile characters and caps names at 120 chars, falling back to `"recipe"`.

Created and maintained by Nori.
