from unittest.mock import patch

from recipe_manager.models import Ingredient, Recipe, Step
from recipe_manager.sources.hellofresh_web import Candidate
from recipe_manager.ui import confirm, pick_candidate, preview


def _recipe() -> Recipe:
    return Recipe(
        title="Bunny Burger",
        ingredients=[Ingredient(name="Buns", amount="2")],
        steps=[Step(text="Ofen vorheizen.")],
        servings="2",
        total_time="40 Min.",
        source_url="https://www.hellofresh.de/recipes/x",
    )


def test_preview_renders(capsys):
    preview(_recipe())
    out = capsys.readouterr().out
    assert "Bunny Burger" in out and "Buns" in out


def test_confirm_assume_yes_returns_recipe():
    r = _recipe()
    assert confirm(r, assume_yes=True) is r


def test_confirm_skip():
    with patch("click.prompt", return_value="s"):
        assert confirm(_recipe()) is None


def test_confirm_edit_title_then_accept():
    answers = iter(["e", "title", "Neuer Titel", "y"])
    with patch("click.prompt", side_effect=lambda *a, **k: next(answers)):
        result = confirm(_recipe())
    assert result is not None and result.title == "Neuer Titel"


def test_pick_candidate():
    cands = [Candidate("A", "http://a"), Candidate("B", "http://b")]
    with patch("click.prompt", return_value=2):
        assert pick_candidate(cands) is cands[1]
    with patch("click.prompt", return_value=0):
        assert pick_candidate(cands) is None
