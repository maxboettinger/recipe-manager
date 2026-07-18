from pathlib import Path

import httpx
import pytest

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.hellofresh_web import Candidate, _filter_relevant, fetch_recipe, search

FIXTURES = Path(__file__).parent / "fixtures"


def _client(html: str) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html)),
        follow_redirects=True,
    )


def test_fetch_recipe_parses_full_recipe():
    client = _client((FIXTURES / "hf_recipe_page.html").read_text())
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", client, servings=2)
    assert r.title.startswith("Hoppel hoppel: Bunny Burger")
    assert "Karotten-Bun" in r.title
    assert r.servings == "2"
    assert r.prep_time == "30 Min." and r.total_time == "40 Min."
    assert r.difficulty == "Einfach"
    names = [i.name for i in r.ingredients]
    assert "Ofenkartoffel" in names and "Olivenöl" in names
    kartoffel = next(i for i in r.ingredients if i.name == "Ofenkartoffel")
    assert kartoffel.amount == "350 g" and kartoffel.pantry is False
    oel = next(i for i in r.ingredients if i.name == "Olivenöl")
    assert oel.pantry is True
    # steps sorted by index, html stripped, markdown kept
    assert r.steps[0].text.startswith("Heize den **Backofen**")
    assert "<p>" not in r.steps[1].text
    assert r.nutrition.per_portion["Brennwert"] == "968 kcal"
    assert r.tags == ["Vegetarisch", "Family"]
    assert r.categories == ["HelloFresh", "Vegetarisch", "Family"]
    assert r.allergens == ["Senf", "Soja"]
    assert r.image_url == (
        "https://img.hellofresh.com/c_fit,f_auto,fl_lossy,h_1100,q_auto,w_2600"
        "/hellofresh_s3/image/hero.jpg"
    )
    assert r.source == "HelloFresh"


def test_fetch_recipe_scales_to_4_servings():
    client = _client((FIXTURES / "hf_recipe_page.html").read_text())
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", client, servings=4)
    kartoffel = next(i for i in r.ingredients if i.name == "Ofenkartoffel")
    assert kartoffel.amount == "700 g"
    assert r.servings == "4"


def test_fetch_recipe_raises_without_next_data():
    with pytest.raises(SourceNotFound):
        fetch_recipe("https://www.hellofresh.de/recipes/x-1", _client("<html></html>"))


def test_search_returns_recipe_candidates_only():
    client = _client((FIXTURES / "hf_search_page.html").read_text())
    results = search("bunny burger", client)
    assert [c.url for c in results] == [
        "https://www.hellofresh.de/recipes/beyond-carrot-burger-673b0209c06e75e7a7e48d7f",
        "https://www.hellofresh.de/recipes/bunny-burger-999",
    ]
    assert results[0].title.startswith("Hoppel hoppel")


def test_fetch_recipe_parses_next_data_with_swapped_attribute_order():
    html = (
        '<script type="application/json" id="__NEXT_DATA__">'
        '{"props":{"pageProps":{"ssrPayload":{"recipe":'
        '{"name":"Nudeln","ingredients":[],"steps":[],"yields":[]}}}}}'
        "</script>"
    )
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", _client(html))
    assert r.title == "Nudeln"


def test_fetch_recipe_raises_on_malformed_next_data():
    html = '<script id="__NEXT_DATA__" type="application/json">{not json</script>'
    with pytest.raises(SourceNotFound):
        fetch_recipe("https://www.hellofresh.de/recipes/x-1", _client(html))


def test_fetch_recipe_raises_source_not_found_on_404():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(404, text="nope")),
        follow_redirects=True,
    )
    with pytest.raises(SourceNotFound):
        fetch_recipe("https://www.hellofresh.de/recipes/gone-1", client)


def test_fetch_recipe_drops_utensils_with_no_usable_label():
    html = (FIXTURES / "hf_recipe_page.html").read_text()
    html = html.replace(
        '"utensils":[{"name":"Backblech"}]',
        '"utensils":[{"name":"Backblech"},{},{"foo":"bar"}]',
    )
    client = _client(html)
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", client, servings=2)
    assert r.utensils == ["Backblech"]


def test_filter_relevant_falls_back_to_substring_when_all_tokens_too_short():
    candidates = [Candidate("ab Salat", "u1"), Candidate("Zwiebelkuchen", "u2")]
    assert [c.title for c in _filter_relevant("ab", candidates)] == ["ab Salat"]


def test_filter_relevant_returns_input_unchanged_for_blank_query():
    candidates = [Candidate("ab Salat", "u1"), Candidate("Zwiebelkuchen", "u2")]
    assert _filter_relevant("  ", candidates) == candidates


def test_search_raises_source_not_found_on_500():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(500, text="oops")),
        follow_redirects=True,
    )
    with pytest.raises(SourceNotFound):
        search("bunny burger", client)


def test_search_filters_irrelevant_candidates():
    html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"nav":[{"name":"Beliebte Rezepte","websiteUrl":'
        '"https://www.hellofresh.de/recipes/popular-1"}],"results":{"items":['
        '{"name":"Bunny Burger mit Beyond Meat","websiteUrl":'
        '"https://www.hellofresh.de/recipes/bunny-burger-2"}]}}}'
        "</script>"
    )
    results = search("bunny burger", _client(html))
    assert [c.url for c in results] == ["https://www.hellofresh.de/recipes/bunny-burger-2"]
