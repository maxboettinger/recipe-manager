import subprocess
import sys
from unittest.mock import patch

from recipe_manager.models import Ingredient, Recipe, Step
from recipe_manager.sources.hellofresh_web import Candidate
from recipe_manager.ui import confirm, pick_candidate, preview


def test_ui_does_not_import_cli_main():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import recipe_manager.ui, sys; "
            "assert 'recipe_manager.cli.main' not in sys.modules",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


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


def test_confirm_invalid_input_then_accept():
    answers = iter(["q", "y"])
    with patch("click.prompt", side_effect=lambda *a, **k: next(answers)):
        result = confirm(_recipe())
    assert result is not None and result.title == "Bunny Burger"


def test_confirm_two_consecutive_edits():
    answers = iter(
        ["e", "title", "Erster Titel", "e", "servings", "4", "y"]
    )
    with patch("click.prompt", side_effect=lambda *a, **k: next(answers)):
        result = confirm(_recipe())
    assert result is not None
    assert result.title == "Erster Titel"
    assert result.servings == "4"


def test_pick_candidate():
    cands = [Candidate("A", "http://a"), Candidate("B", "http://b")]
    with patch("click.prompt", return_value=2):
        assert pick_candidate(cands) is cands[1]
    with patch("click.prompt", return_value=0):
        assert pick_candidate(cands) is None
