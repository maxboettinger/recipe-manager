from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from recipe_manager.errors import SourceNotFound
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step

BASE = "https://www.hellofresh.de"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.5",
}
CDN = "https://img.hellofresh.com/c_fit,f_auto,fl_lossy,h_1100,q_auto,w_2600/hellofresh_s3{path}"
DIFFICULTY = {1: "Einfach", 2: "Mittel", 3: "Anspruchsvoll"}


@dataclass
class Candidate:
    title: str
    url: str


def new_client() -> httpx.Client:
    return httpx.Client(headers=HEADERS, follow_redirects=True, timeout=20)


def _next_data(html: str) -> dict[str, Any]:
    match = re.search(r'<script[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise SourceNotFound("Page contains no __NEXT_DATA__ (layout change or bot challenge).")
    try:
        data: dict[str, Any] = json.loads(match.group(1))
        return data
    except json.JSONDecodeError as exc:
        raise SourceNotFound(f"__NEXT_DATA__ is not valid JSON: {exc}") from exc


def _duration(iso: str | None) -> str:
    if not iso:
        return ""
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", iso)
    if not match:
        return iso
    parts = []
    if match.group(1):
        parts.append(f"{int(match.group(1))} Std.")
    if match.group(2):
        parts.append(f"{int(match.group(2))} Min.")
    return " ".join(parts)


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def _format_amount(amount: float | str | None, unit: str) -> str | None:
    if amount is None:
        return unit or None
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    return f"{amount} {unit}".strip()


def _difficulty(raw: dict[str, Any]) -> str:
    level = raw.get("difficulty")
    return DIFFICULTY.get(level, "") if isinstance(level, int) else ""


def _parse_recipe(raw: dict[str, Any], servings: int) -> Recipe:
    title = " ".join(part for part in [raw.get("name"), raw.get("headline")] if part).strip()
    by_id = {i.get("id"): i for i in raw.get("ingredients") or []}
    yields = raw.get("yields") or []
    chosen = next((y for y in yields if y.get("yields") == servings), yields[0] if yields else None)
    ingredients: list[Ingredient] = []
    if chosen:
        for entry in chosen.get("ingredients") or []:
            info = by_id.get(entry.get("id")) or {}
            name = info.get("name") or str(entry.get("id"))
            ingredients.append(
                Ingredient(
                    name=name,
                    amount=_format_amount(entry.get("amount"), entry.get("unit") or ""),
                    pantry=not info.get("shipped", True),
                )
            )
    steps = [
        Step(text=_strip_html(s.get("instructionsMarkdown") or s.get("instructions") or ""))
        for s in sorted(raw.get("steps") or [], key=lambda s: s.get("index", 0))
    ]
    per_portion = {
        n["name"]: _format_amount(n.get("amount"), n.get("unit") or "") or ""
        for n in raw.get("nutrition") or []
        if n.get("name")
    }
    tags = [t["name"] for t in raw.get("tags") or [] if t.get("name")]
    image_url = raw.get("imageLink") or (
        CDN.format(path=raw["imagePath"]) if raw.get("imagePath") else ""
    )
    source_url = raw.get("websiteUrl") or (
        f"{BASE}/recipes/{raw['slug']}-{raw['id']}" if raw.get("slug") and raw.get("id") else ""
    )
    return Recipe(
        title=title or "Unbenanntes Rezept",
        description=raw.get("description") or "",
        ingredients=ingredients,
        steps=[s for s in steps if s.text],
        nutrition=Nutrition(per_portion=per_portion),
        servings=str(chosen.get("yields")) if chosen else str(servings),
        prep_time=_duration(raw.get("prepTime")),
        total_time=_duration(raw.get("totalTime")) or _duration(raw.get("prepTime")),
        difficulty=_difficulty(raw),
        categories=["HelloFresh", *tags],
        tags=tags,
        allergens=[a["name"] for a in raw.get("allergens") or [] if a.get("name")],
        utensils=[
            label
            for u in raw.get("utensils") or []
            if u and (label := (u.get("name") or u.get("type")))
        ],
        source="HelloFresh",
        source_url=source_url,
        image_url=image_url,
    )


def fetch_recipe(url: str, client: httpx.Client, servings: int = 2) -> Recipe:
    return parse_recipe_page(client.get(url, headers=HEADERS), servings)


def parse_recipe_page(resp: httpx.Response, servings: int) -> Recipe:
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"HelloFresh returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
    data = _next_data(resp.text)
    try:
        recipe = data["props"]["pageProps"]["ssrPayload"]["recipe"]
    except (KeyError, TypeError):
        recipe = None
    if not isinstance(recipe, dict) or not recipe:
        raise SourceNotFound(f"No recipe payload found at {resp.url}.")
    try:
        return _parse_recipe(recipe, servings)
    except (AttributeError, KeyError, TypeError) as exc:
        raise SourceNotFound(f"Invalid recipe payload at {resp.url}.") from exc


def _walk_candidates(node: object, found: dict[str, str]) -> None:
    if isinstance(node, dict):
        name, url = node.get("name"), node.get("websiteUrl") or node.get("url")
        if isinstance(name, str) and isinstance(url, str) and "/recipes/" in url:
            found.setdefault(url, name)
        for value in node.values():
            _walk_candidates(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_candidates(item, found)


def _filter_relevant(query: str, candidates: list[Candidate]) -> list[Candidate]:
    tokens = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 2]
    if not tokens:
        stripped = query.lower().strip()
        if not stripped:
            return candidates
        return [cand for cand in candidates if stripped in cand.title.lower()]
    scored = []
    for cand in candidates:
        title = cand.title.lower()
        hits = sum(1 for t in tokens if t in title)
        if hits:
            scored.append((hits, cand))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [cand for _, cand in scored]


def search(query: str, client: httpx.Client) -> list[Candidate]:
    resp = client.get(f"{BASE}/recipes/search", params={"q": query}, headers=HEADERS)
    try:
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceNotFound(
            f"HelloFresh returned {exc.response.status_code} for {exc.request.url}"
        ) from exc
    found: dict[str, str] = {}
    _walk_candidates(_next_data(resp.text), found)
    candidates = [Candidate(title=title, url=url) for url, title in found.items()]
    return _filter_relevant(query, candidates)[:10]
