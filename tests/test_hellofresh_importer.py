from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest
from pydantic import ValidationError

from recipe_manager.config import Config
from recipe_manager.errors import SourceNotFound
from recipe_manager.extraction.card_schema import CardExtraction
from recipe_manager.importers.hellofresh import HelloFreshImporter
from recipe_manager.models import Recipe
from recipe_manager.registry import IMPORTER_REGISTRY
from recipe_manager.sources.hellofresh_web import Candidate

ONLINE = Recipe(title="Online Bunny Burger", source_url="https://www.hellofresh.de/recipes/b-1")


@pytest.fixture
def importer():
    return HelloFreshImporter(Config(), client=object(), extract=None, choose=None)


def test_registered():
    assert IMPORTER_REGISTRY["hellofresh"] is HelloFreshImporter


def test_explicit_url_short_circuits(importer):
    with patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE) as f:
        outcomes = importer.run([], url="https://www.hellofresh.de/recipes/b-1")
    assert outcomes[0].recipe is ONLINE
    f.assert_called_once()


PAGE = (Path(__file__).parent / "fixtures" / "hf_recipe_page.html").read_text()
SHORT = "https://hf.li/x"
FINAL = "https://www.hellofresh.de/recipes/b-1"


def test_qr_reuses_redirect_for_duplicate_cards_only_within_run(httpx_mock):
    images = [Path("front.jpg"), Path("back.jpg"), Path("copy.jpg")]
    for _ in range(2):
        httpx_mock.add_response(url=SHORT, status_code=302, headers={"location": FINAL})
        httpx_mock.add_response(url=FINAL, text=PAGE)
    with (
        httpx.Client(follow_redirects=True) as client,
        patch(
            "recipe_manager.importers.hellofresh.decode_qr", side_effect=[None, SHORT, SHORT] * 2
        ),
    ):
        imp = HelloFreshImporter(Config(), client=client, extract=lambda _: pytest.fail("vision"))
        for servings in (2, 4):
            [outcome] = imp.run(images, servings=servings)
            assert outcome.source_ref == FINAL
            assert outcome.recipe.servings == str(servings)
            assert outcome.recipe.title.startswith("Hoppel hoppel")
    requests = httpx_mock.get_requests()
    assert [str(r.url) for r in requests] == [SHORT, FINAL] * 2
    for request in requests[1::2]:
        assert request.headers.get("Accept-Language", "").startswith("de-DE")
        assert "Mozilla" in request.headers["User-Agent"]


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (200, "unavailable"),
        (503, "busy"),
        (200, '<script id="__NEXT_DATA__">[]</script>'),
        (200, PAGE.replace('"ingredients":[', '"ingredients":["bad",', 1)),
    ],
    ids=["no-payload", "http-error", "invalid-root", "invalid-ingredient"],
)
def test_unusable_qr_page_retries_final_url_once(httpx_mock, status, text):
    httpx_mock.add_response(url=SHORT, status_code=302, headers={"location": FINAL})
    httpx_mock.add_response(url=FINAL, status_code=status, text=text)
    httpx_mock.add_response(url=FINAL, text=PAGE)
    with (
        httpx.Client(follow_redirects=True) as client,
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=SHORT),
    ):
        [outcome] = HelloFreshImporter(Config(), client=client).run([Path("card.jpg")])
    assert outcome.recipe.title.startswith("Hoppel hoppel")


def test_failed_resolution_does_not_suppress_second_attempt(httpx_mock):
    httpx_mock.add_exception(httpx.ConnectError("timeout"), url=FINAL)
    httpx_mock.add_response(url=FINAL, text=PAGE)
    with (
        httpx.Client() as client,
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=FINAL),
    ):
        [outcome] = HelloFreshImporter(Config(), client=client).run([Path("a"), Path("b")])
    assert outcome.recipe.title.startswith("Hoppel hoppel")


def test_unresolved_codes_fall_back_to_all_images(httpx_mock):
    images = [Path("front.jpg"), Path("back.jpg")]
    httpx_mock.add_response(url=SHORT, text="home")
    httpx_mock.add_exception(httpx.ConnectError("timeout"), url=FINAL)
    with (
        httpx.Client() as client,
        patch("recipe_manager.importers.hellofresh.decode_qr", side_effect=[SHORT, FINAL]),
    ):
        extract = Mock(return_value=CardExtraction(card_number="24"))
        [outcome] = HelloFreshImporter(Config(), client=client, extract=extract).run(images)
    extract.assert_called_once_with(images)
    assert outcome.recipe.card_number == "24"


def test_no_qr_falls_back_to_extraction_and_search():
    card = CardExtraction(title="Bunny Burger", subtitle="mit Beyond Meat")
    calls = {}

    def fake_extract(images):
        calls["extracted"] = list(images)
        return card

    imp = HelloFreshImporter(Config(), client=object(), extract=fake_extract)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch(
            "recipe_manager.importers.hellofresh.search",
            return_value=[Candidate("Bunny", "https://www.hellofresh.de/recipes/b-1")],
        ),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert calls["extracted"] == [Path("f.jpg")]
    assert outcomes[0].recipe.title == "Online Bunny Burger"


def test_offline_uses_card_only():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    outcomes = imp.run([Path("f.jpg")], offline=True)
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert outcomes[0].error is None


def test_extraction_oserror_isolated():
    def raising_extract(images):
        raise OSError("disk")

    imp = HelloFreshImporter(Config(), client=object(), extract=raising_extract)
    outcomes = imp.run([Path("front.jpg")], offline=True)
    assert len(outcomes) == 1
    assert outcomes[0].error is not None
    assert "disk" in outcomes[0].error


def test_qr_order_and_failure_isolation_with_multiple_links_to_one_recipe(httpx_mock):
    bad = "https://www.hellofresh.de/recipes/bad"
    httpx_mock.add_response(url=bad, status_code=503)
    httpx_mock.add_response(url=FINAL, text=PAGE)
    httpx_mock.add_response(url=SHORT, status_code=302, headers={"location": FINAL})
    httpx_mock.add_response(url=FINAL, text=PAGE)
    httpx_mock.add_response(url=bad, status_code=404)
    with (
        httpx.Client(follow_redirects=True) as client,
        patch("recipe_manager.importers.hellofresh.decode_qr", side_effect=[bad, FINAL, SHORT]),
    ):
        outcomes = HelloFreshImporter(Config(), client=client).run(
            [Path("a"), Path("b"), Path("c")]
        )
    assert [o.source_ref for o in outcomes] == [bad, FINAL]
    assert outcomes[0].error and "404" in outcomes[0].error
    assert outcomes[1].recipe.title.startswith("Hoppel hoppel")


FALLBACK = [Candidate("Bunny Burger", "https://www.hellofresh.de/recipes/b-1")]


def test_web_search_consulted_only_when_search_empty():
    seen = []

    def fake_web_search(title):
        seen.append(title)
        return FALLBACK

    imp = HelloFreshImporter(Config(), client=object(), web_search=fake_web_search)
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Bunny Burger")
    assert seen == ["Bunny Burger"]
    assert outcomes[0].recipe is ONLINE
    assert outcomes[0].error is None


def test_web_search_skipped_when_search_has_hits():
    seen = []
    imp = HelloFreshImporter(Config(), client=object(), web_search=lambda t: seen.append(t) or [])
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=FALLBACK),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Bunny Burger")
    assert seen == []
    assert outcomes[0].recipe is ONLINE


def test_no_brave_key_degrades_to_card_with_hint():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert "keys set brave" in outcomes[0].hint  # ty: ignore[unsupported-operator]  # hint is str | None; a None fails the test


def test_web_search_failure_keeps_card_recipe():
    card = CardExtraction(title="Bunny Burger")

    def broken_web_search(title):
        raise SourceNotFound("Brave Search returned 500")

    imp = HelloFreshImporter(
        Config(), client=object(), extract=lambda images: card, web_search=broken_web_search
    )
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value="key"),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert outcomes[0].hint is None


def test_fetch_failure_after_extraction_keeps_card_recipe():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=FALLBACK),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe",
            side_effect=SourceNotFound("bot challenge"),
        ),
        patch("recipe_manager.importers.hellofresh.get_key", return_value="key"),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"


def test_fetch_validation_error_after_extraction_keeps_card_recipe():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=FALLBACK),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe",
            side_effect=ValidationError.from_exception_data("Recipe", []),
        ),
        patch("recipe_manager.importers.hellofresh.get_key", return_value="key"),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"


def test_injected_web_search_no_key_no_hits_card_present_no_hint():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(
        Config(), client=object(), extract=lambda images: card, web_search=lambda t: []
    )
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert outcomes[0].error is None
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert outcomes[0].hint is None


def test_title_only_not_found_error_carries_hint_without_key():
    imp = HelloFreshImporter(Config(), client=object())
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=[]),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Unbekanntes Rezept")
    assert "Rezept nicht gefunden" in outcomes[0].error  # ty: ignore[unsupported-operator]  # error is str | None; a None fails the test
    assert "keys set brave" in outcomes[0].hint  # ty: ignore[unsupported-operator]  # hint is str | None; a None fails the test


def test_title_only_lookup_raises_carries_hint_without_key():
    imp = HelloFreshImporter(Config(), client=object())
    with (
        patch(
            "recipe_manager.importers.hellofresh.search",
            side_effect=SourceNotFound("bot challenge"),
        ),
        patch("recipe_manager.importers.hellofresh.get_key", return_value=None),
    ):
        outcomes = imp.run([], title="Bunny Burger")
    assert "bot challenge" in outcomes[0].error  # ty: ignore[unsupported-operator]  # error is str | None; a None fails the test
    assert "keys set brave" in outcomes[0].hint  # ty: ignore[unsupported-operator]  # hint is str | None; a None fails the test
