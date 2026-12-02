from __future__ import annotations

import httpx
from pydantic import ValidationError

from recipe_manager.errors import RecipeManagerError
from recipe_manager.models import ImportOutcome
from recipe_manager.registry import register
from recipe_manager.sources.scraper import scrape_url


@register
class UrlImporter:
    name = "url"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._own_client = client is None
        self.client = client or httpx.Client(follow_redirects=True, timeout=20)

    def run(self, urls: list[str]) -> list[ImportOutcome]:
        outcomes = []
        try:
            for url in urls:
                try:
                    outcomes.append(ImportOutcome(url, recipe=scrape_url(url, self.client)))
                except (RecipeManagerError, httpx.HTTPError, ValidationError, OSError) as exc:
                    outcomes.append(ImportOutcome(url, error=str(exc)))
        finally:
            if self._own_client:
                self.client.close()
        return outcomes
