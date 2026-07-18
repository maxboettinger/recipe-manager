import httpx

from recipe_manager.importers.url import UrlImporter
from recipe_manager.registry import IMPORTER_REGISTRY

PAGE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Recipe",
 "name":"Spaghetti Carbonara",
 "description":"Klassiker.",
 "recipeIngredient":["200 g Spaghetti","2 Eier"],
 "recipeInstructions":[{"@type":"HowToStep","text":"Nudeln kochen."},
                       {"@type":"HowToStep","text":"Mischen."}],
 "recipeYield":"2",
 "totalTime":"PT25M",
 "image":"https://example.org/img.jpg"}
</script></head><body>x</body></html>
"""


def _client() -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=PAGE)),
        follow_redirects=True,
    )


def test_url_importer_registered():
    assert IMPORTER_REGISTRY["url"] is UrlImporter


def test_run_scrapes_recipe():
    outcomes = UrlImporter(client=_client()).run(["https://example.org/rezept"])
    assert len(outcomes) == 1 and outcomes[0].error is None
    recipe = outcomes[0].recipe
    assert recipe.title == "Spaghetti Carbonara"
    assert [i.name for i in recipe.ingredients] == ["200 g Spaghetti", "2 Eier"]
    assert len(recipe.steps) == 2
    assert recipe.source_url == "https://example.org/rezept"
    assert recipe.image_url == "https://example.org/img.jpg"


def test_run_isolates_failures():
    def handler(request: httpx.Request) -> httpx.Response:
        if "bad" in str(request.url):
            return httpx.Response(500)
        return httpx.Response(200, text=PAGE)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    outcomes = UrlImporter(client=client).run(["https://example.org/bad", "https://example.org/ok"])
    assert outcomes[0].error is not None
    assert outcomes[1].recipe is not None
