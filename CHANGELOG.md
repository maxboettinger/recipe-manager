# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-07-18

### Added

- Global `--json` flag (before the subcommand) that switches `import` and `doctor` to a
  single machine-readable JSON object on stdout; `import` becomes non-interactive in
  this mode. The "exactly one JSON object on stdout" contract holds even on failure
  (`{"ok": false, "error": "..."}`, exit 1).
- `--servings` now validated as an `IntRange(2, 4)` with a clear CLI error outside that
  range, instead of failing later during extraction.
- QR decode retry ladder (autocontrast + upscale passes) for photographed cards that
  don't decode on the first attempt.
- `.paprikarecipes` archive output uniquifies filenames instead of overwriting when a
  name collision occurs.
- `recipes doctor` gained a config-directory writability probe.
- Packaging for public release: MIT license, PyPI metadata, and GitHub Actions CI.

### Changed

- Full polish pass across sources/importers/config/CLI: case-insensitive host matching,
  more robust regexes, resource hygiene (owned HTTP clients closed), defensive copies in
  the online/card merge to prevent aliasing, and tighter hint scoping in error output.
- Adopted `ruff format`, an extended `ruff` lint rule set, and `mypy --strict-equality`
  type checking across the codebase, with `pre-commit` wired to run all of the above.

### Removed

- The unused `mistral` key slot: `recipes keys set mistral` is no longer offered and
  `MISTRAL_API_KEY` is no longer read. The tool never had a Mistral integration.

## [1.1.0] - 2026-07-18

### Added

- Brave Search API fallback for `import hellofresh --title`: when hellofresh.de's live
  search page no longer server-renders results, the importer falls back to a Brave
  Search query scoped to `hellofresh.de/recipes`. Configured via `recipes keys set
  brave` (or the `BRAVE_SEARCH_API_KEY` env var).
- `recipes doctor` now reports the optional Brave key status alongside the other
  readiness checks.

### Changed

- Card-preserving degradation: if the online lookup fails after a successful vision
  extraction, the card-only recipe is now kept and imported (with a hint) instead of
  being discarded.

## [1.0.0] - 2026-07-18

### Added

- Initial release of the `recipes` CLI.
- `recipes import hellofresh` — imports photographed Hello Fresh (Germany) recipe cards
  (front/back) via local QR decode first, falling back to vision extraction (OpenRouter)
  plus an online hellofresh.de lookup that is merged with the card data. Also accepts a
  direct `--url`.
- `recipes import url` — imports from any of the 500+ sites supported by
  `recipe-scrapers`.
- Recipes are written as a `.paprikarecipes` archive (Paprika 3's native import format —
  no auth required, photos embedded, categories auto-created) and opened in Paprika
  automatically.
- `recipes keys` / `recipes config` — manage stored API keys (`openrouter`, `mistral`)
  and configuration (`vision_model`, `output_dir`, `default_servings`).
- `recipes doctor` — checks Python version, QR decoder, keys, config directory, and
  network reachability.

[1.2.0]: https://github.com/maxboettinger/recipe-manager/releases/tag/v1.2.0
[1.1.0]: https://github.com/maxboettinger/recipe-manager/releases/tag/v1.1.0
[1.0.0]: https://github.com/maxboettinger/recipe-manager/releases/tag/v1.0.0
