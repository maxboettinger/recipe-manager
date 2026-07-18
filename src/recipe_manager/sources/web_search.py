from __future__ import annotations

import re

import httpx

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.hellofresh_web import Candidate

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
# Recipe pages only: a non-empty slug, not the search page; group(0) is the
# canonical URL with query/fragment stripped.
RECIPE_URL = re.compile(
    r"^(?i:https?://(?:www\.)?hellofresh\.de)/recipes/(?!search(?:$|[/?#]))[^/?#]+"
)
TITLE_SUFFIX = re.compile(r"\s*(?:Rezept\s*)?\|\s*HelloFresh\s*$", re.IGNORECASE)


def search_brave(title: str, client: httpx.Client, api_key: str) -> list[Candidate]:
    """Find hellofresh.de recipe pages for a title via the Brave Search API."""
    # Sanitize quotes in title to prevent injection in quoted phrase
    sanitized_title = title.replace('"', " ")
    resp = client.get(
        BRAVE_ENDPOINT,
        params={"q": f'site:hellofresh.de/recipes "{sanitized_title}"', "count": 10},
        headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
    )
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"Brave Search returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
    try:
        body = resp.json()
    except ValueError as exc:
        raise SourceNotFound(f"Brave Search returned invalid JSON: {exc}") from exc
    # Type-guard: body must be a dict
    if not isinstance(body, dict):
        raise SourceNotFound("Brave Search returned non-dict JSON body")
    # Type-guard: web field must be a dict (or missing)
    web = body.get("web")
    if not isinstance(web, dict):
        return []
    # Type-guard: results must be a list (or missing)
    results = web.get("results")
    if not isinstance(results, list):
        return []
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
    return [
        Candidate(title=cand_title, url=cand_url)
        for cand_url, cand_title in list(found.items())[:10]
    ]
