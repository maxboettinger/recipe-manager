from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlparse

import httpx
from recipe_scrapers import scrape_html

from recipe_manager.errors import SourceNotFound
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step

GENERIC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}


def _try[T](fn: Callable[[], T | None], default: T | None = None) -> T | None:
    try:
        value = fn()
        return value if value is not None else default
    except Exception:  # recipe-scrapers raises many exception types per missing field
        return default


def scrape_url(url: str, client: httpx.Client) -> Recipe:
    resp = client.get(url, headers=GENERIC_HEADERS)
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"{urlparse(url).netloc} returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
    try:
        scraped = scrape_html(resp.text, org_url=url, supported_only=False)
    except Exception as exc:
        raise SourceNotFound(f"No recipe found at {url}: {exc}") from exc
    title = _try(scraped.title)
    if not title:
        raise SourceNotFound(f"No recipe title found at {url}.")
    instructions = _try(scraped.instructions, default="") or ""
    steps = [Step(text=line.strip()) for line in instructions.split("\n") if line.strip()]
    total_minutes = _try(scraped.total_time)
    nutrients = _try(scraped.nutrients, default={}) or {}
    site = _try(scraped.site_name) or urlparse(url).netloc
    return Recipe(
        title=title,
        description=_try(scraped.description, default="") or "",
        ingredients=[Ingredient(name=i) for i in (_try(scraped.ingredients, default=[]) or [])],
        steps=steps,
        nutrition=Nutrition(per_portion={k: str(v) for k, v in nutrients.items()}),
        servings=str(_try(scraped.yields, default="") or ""),
        total_time=f"{total_minutes} Min." if total_minutes else "",
        categories=[site] if site else [],
        source=site,
        source_url=url,
        image_url=_try(scraped.image, default="") or "",
    )
