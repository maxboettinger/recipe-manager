from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
from pydantic import ValidationError

from recipe_manager.config import Config, get_key
from recipe_manager.errors import ExtractionError, RecipeManagerError, SourceNotFound
from recipe_manager.extraction.card_schema import CardExtraction
from recipe_manager.extraction.vision import extract_card
from recipe_manager.merge import card_to_recipe, merge_recipes
from recipe_manager.models import ImportOutcome
from recipe_manager.registry import register
from recipe_manager.sources.hellofresh_web import (
    Candidate,
    fetch_recipe,
    new_client,
    parse_recipe_page,
    search,
)
from recipe_manager.sources.qr import decode_qr, resolve_recipe_page
from recipe_manager.sources.web_search import search_brave

HINT_BRAVE = "Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche."


@register
class HelloFreshImporter:
    name = "hellofresh"

    def __init__(
        self,
        config: Config,
        client: httpx.Client | None = None,
        extract: Callable[[list[Path]], CardExtraction] | None = None,
        choose: Callable[[list[Candidate]], Candidate | None] | None = None,
        web_search: Callable[[str], list[Candidate]] | None = None,
    ) -> None:
        self.config = config
        self.client = client or new_client()
        self.extract = extract or self._default_extract
        self.choose = choose or (lambda candidates: candidates[0])
        self._default_search = web_search is None
        self.web_search = web_search or self._default_web_search

    def _default_extract(self, images: list[Path]) -> CardExtraction:
        api_key = get_key("openrouter")
        if not api_key:
            raise ExtractionError(
                "No OpenRouter API key configured. Run: recipes keys set openrouter"
            )
        return extract_card(images, api_key=api_key, model=self.config.vision_model)

    def _default_web_search(self, title: str) -> list[Candidate]:
        api_key = get_key("brave")
        if not api_key:
            return []
        return search_brave(title, self.client, api_key)

    def run(
        self,
        images: list[Path],
        *,
        title: str | None = None,
        url: str | None = None,
        servings: int = 2,
        offline: bool = False,
    ) -> list[ImportOutcome]:
        if url:
            return [self._fetch_outcome(url, servings)]
        if not offline and images:
            outcomes = self._qr_outcomes(images, servings)
            if outcomes:
                return outcomes
        if images or title:
            return [self._extract_outcome(images, title, servings, offline)]
        return []

    def _qr_outcomes(self, images: list[Path], servings: int) -> list[ImportOutcome]:
        by_url: dict[str, ImportOutcome | None] = {}
        resolved: set[str] = set()
        for image in images:
            raw = decode_qr(image)
            if not raw or raw in resolved:
                continue
            page = resolve_recipe_page(raw, self.client)
            if page is None:
                continue
            url = str(page.url)
            if by_url.get(url) is None:
                try:
                    recipe = parse_recipe_page(page, servings)
                except (RecipeManagerError, ValidationError):
                    # Keep the original direct fetch for failed or incomplete redirect pages.
                    by_url[url] = None
                    continue
                by_url[url] = ImportOutcome(url, recipe=recipe)
            resolved.update((raw, url))
        return [outcome or self._fetch_outcome(url, servings) for url, outcome in by_url.items()]

    def _fetch_outcome(self, url: str, servings: int) -> ImportOutcome:
        try:
            return ImportOutcome(url, recipe=fetch_recipe(url, self.client, servings))
        except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError) as exc:
            return ImportOutcome(url, error=str(exc))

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
                no_key = self._default_search and not get_key("brave")
                try:
                    candidates = search(title, self.client)
                    if not candidates:
                        candidates = self.web_search(title)
                    if candidates:
                        picked = self.choose(candidates) if len(candidates) > 1 else candidates[0]
                        if picked:
                            online = fetch_recipe(picked.url, self.client, servings)
                except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError):
                    # A failed online lookup must not discard a paid extraction.
                    if no_key:
                        hint = HINT_BRAVE
                    if card is None:
                        raise
                if online is None and no_key:
                    hint = HINT_BRAVE
            card_recipe = card_to_recipe(card, servings) if card else None
            recipe = merge_recipes(online, card_recipe)
            if recipe is None:
                raise SourceNotFound(f"Rezept nicht gefunden: {ref}")
            return ImportOutcome(ref, recipe=recipe, hint=hint)
        except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError) as exc:
            return ImportOutcome(ref, error=str(exc), hint=hint)
