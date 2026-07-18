# Noridoc: extraction

Path: @/src/recipe_manager/extraction

### Overview

Vision-LLM extraction of photographed HelloFresh recipe cards: both card sides go to a single OpenRouter chat-completions call (default model `google/gemini-3-flash-preview`, configurable via `vision_model` in @/src/recipe_manager/config.py) with a strict JSON schema derived from the `CardExtraction` Pydantic model.

### How it fits into the larger codebase

This is the fallback path of the HelloFresh pipeline — @/src/recipe_manager/importers/hellofresh.py only calls `extract_card` when no QR resolved and card images exist, after verifying an OpenRouter key is configured. The resulting `CardExtraction` is converted to a `Recipe` by `card_to_recipe` in @/src/recipe_manager/merge.py, where the per-serving amount columns are collapsed to the chosen serving count.

### Core Implementation

- `card_schema.py::CardExtraction` mirrors the physical card layout: `title`/`subtitle`, `tags`, `total_time`, `card_number`, ingredients with **separate `amount_2p`/`amount_3p`/`amount_4p` columns** (the card prints a 2–4 person table), `pantry` flag for "Basiszutaten aus Deiner Küche", nutrition per portion and per 100 g, allergens, titled steps, and tips. Every field is nullable or defaults to empty so a partially readable card still validates.
- `vision.py::extract_card` downscales each image to ≤2000 px JPEG (quality 85) and inlines it as a base64 data URL, sends one request with `response_format: json_schema (strict)`, and validates the response with `CardExtraction.model_validate_json`. On Pydantic `ValidationError` it retries exactly once, appending the model's bad output plus the validation error as new conversation turns ("Return only corrected JSON."). Two invalid responses → `ExtractionError`.
- HTTP failures and unexpected response envelopes (missing `choices[0].message.content`) each raise `ExtractionError` immediately — no retry, no partial charges.

### Things to Know

- The prompt pins German output ("Keep all text in German exactly as printed"), the 2–4 person amount-table reading, pantry marking, and null-for-unreadable — the schema and prompt are coupled and should evolve together.
- `extract_card` accepts an injectable `httpx.Client` for tests; if it creates its own client it closes it in a `finally` block (the `owns_client` flag).
- The retry mutates `body["messages"]` by appending turns, so the second attempt carries the full correction context in the same request body.
- Cost is roughly 1–2 cents per card (design spec); the key check that prevents a doomed call lives in the importer, not here.

Created and maintained by Nori.
