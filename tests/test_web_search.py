from __future__ import annotations

import httpx
import pytest

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.web_search import search_brave


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def brave_response(results):
    return httpx.Response(200, json={"web": {"results": results}})


def test_sends_site_restricted_query_and_token():
    seen = {}

    def handler(request):
        seen["params"] = dict(request.url.params)
        seen["token"] = request.headers.get("X-Subscription-Token")
        return brave_response([])

    with make_client(handler) as client:
        assert search_brave("Bunny Burger", client, "KEY123") == []
    assert seen["token"] == "KEY123"
    assert seen["params"]["q"] == 'site:hellofresh.de/recipes "Bunny Burger"'


def test_parses_filters_dedupes_and_strips_title_suffix():
    results = [
        {
            "title": "Bunny Burger mit Beyond Meat Rezept | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/bunny-burger-abc123?utm_source=x",
        },
        {  # same recipe, fragment variant -> deduped away
            "title": "Bunny Burger mit Beyond Meat Rezept | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/bunny-burger-abc123#steps",
        },
        {  # search page itself -> filtered
            "title": "Rezepte | HelloFresh",
            "url": "https://www.hellofresh.de/recipes/search?q=bunny",
        },
        {  # non-recipe hellofresh page -> filtered
            "title": "Blog",
            "url": "https://www.hellofresh.de/blog/bunny-burger",
        },
        {  # foreign domain -> filtered
            "title": "Reddit",
            "url": "https://www.reddit.com/r/hellofresh/abc",
        },
        {  # no www, plain "| HelloFresh" suffix -> kept, suffix stripped
            "title": "Zweiter Treffer | HelloFresh",
            "url": "https://hellofresh.de/recipes/zweiter-treffer-def456",
        },
    ]
    with make_client(lambda r: brave_response(results)) as client:
        candidates = search_brave("Bunny Burger", client, "k")
    assert [c.url for c in candidates] == [
        "https://www.hellofresh.de/recipes/bunny-burger-abc123",
        "https://hellofresh.de/recipes/zweiter-treffer-def456",
    ]
    assert candidates[0].title == "Bunny Burger mit Beyond Meat"
    assert candidates[1].title == "Zweiter Treffer"


def test_host_matching_is_case_insensitive_but_path_is_not():
    results = [
        {
            "title": "Uppercase Host | HelloFresh",
            "url": "HTTPS://WWW.HELLOFRESH.DE/recipes/abc-1",
        },
        {
            "title": "Uppercase Path | HelloFresh",
            "url": "https://www.hellofresh.de/RECIPES/abc-2",
        },
    ]
    with make_client(lambda r: brave_response(results)) as client:
        candidates = search_brave("x", client, "k")
    assert [c.url for c in candidates] == ["HTTPS://WWW.HELLOFRESH.DE/recipes/abc-1"]


def test_caps_at_ten_candidates():
    results = [
        {"title": f"R{i}", "url": f"https://www.hellofresh.de/recipes/r-{i}"} for i in range(15)
    ]
    with make_client(lambda r: brave_response(results)) as client:
        assert len(search_brave("R", client, "k")) == 10


def test_empty_and_missing_results_return_empty_list():
    with make_client(lambda r: httpx.Response(200, json={})) as client:
        assert search_brave("x", client, "k") == []
    with make_client(lambda r: httpx.Response(200, json={"web": None})) as client:
        assert search_brave("x", client, "k") == []


def test_http_error_raises_source_not_found():
    with (
        make_client(lambda r: httpx.Response(429, json={"error": "rate limit"})) as client,
        pytest.raises(SourceNotFound, match="429"),
    ):
        search_brave("x", client, "k")


def test_invalid_json_raises_source_not_found():
    with (
        make_client(lambda r: httpx.Response(200, text="<html>not json</html>")) as client,
        pytest.raises(SourceNotFound),
    ):
        search_brave("x", client, "k")


def test_truthy_non_dict_body_raises_source_not_found():
    """200 with json=[1, 2] → raises SourceNotFound"""
    with (
        make_client(lambda r: httpx.Response(200, json=[1, 2])) as client,
        pytest.raises(SourceNotFound),
    ):
        search_brave("x", client, "k")


def test_non_dict_web_field_returns_empty_list():
    """200 with json={"web": "oops"} → returns []"""
    with make_client(lambda r: httpx.Response(200, json={"web": "oops"})) as client:
        assert search_brave("x", client, "k") == []


def test_title_with_quotes_sanitized_in_query():
    """title 'Omas "beste" Knödel' → q param has no inner double quotes"""
    seen = {}

    def handler(request):
        seen["q"] = dict(request.url.params)["q"]
        return brave_response([])

    with make_client(handler) as client:
        search_brave('Omas "beste" Knödel', client, "k")
    # Quotes replaced with spaces; outer quotes remain
    assert seen["q"] == 'site:hellofresh.de/recipes "Omas  beste  Knödel"'
