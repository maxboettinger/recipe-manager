from pathlib import Path
from unittest.mock import patch

import pytest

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


def test_qr_path_no_extraction(importer):
    images = [Path("front.jpg"), Path("back.jpg")]
    with (
        patch(
            "recipe_manager.importers.hellofresh.decode_qr",
            side_effect=[None, "https://hf.li/x"],
        ),
        patch(
            "recipe_manager.importers.hellofresh.resolve_recipe_url",
            return_value="https://www.hellofresh.de/recipes/b-1",
        ),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
        patch("recipe_manager.importers.hellofresh.search") as searched,
    ):
        outcomes = importer.run(images, servings=2)
    assert len(outcomes) == 1 and outcomes[0].recipe is ONLINE
    searched.assert_not_called()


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


def test_title_only_search_not_found_is_error():
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: None)
    with patch("recipe_manager.importers.hellofresh.search", return_value=[]):
        outcomes = imp.run([], title="Unbekanntes Rezept")
    assert outcomes[0].error is not None


def test_extraction_oserror_isolated():
    def raising_extract(images):
        raise OSError("disk")

    imp = HelloFreshImporter(Config(), client=object(), extract=raising_extract)
    outcomes = imp.run([Path("front.jpg")], offline=True)
    assert len(outcomes) == 1
    assert outcomes[0].error is not None
    assert "disk" in outcomes[0].error


def test_fetch_failure_isolated(importer):
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value="https://hf.li/x"),
        patch(
            "recipe_manager.importers.hellofresh.resolve_recipe_url",
            return_value="https://www.hellofresh.de/recipes/b-1",
        ),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe",
            side_effect=SourceNotFound("boom"),
        ),
    ):
        outcomes = importer.run([Path("back.jpg")])
    assert outcomes[0].error == "boom"
