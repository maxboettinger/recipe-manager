from unittest.mock import patch

from click.testing import CliRunner

from recipe_manager.cli.main import cli
from recipe_manager.importers.hellofresh import HelloFreshImporter
from recipe_manager.models import ImportOutcome, Recipe

RECIPE = Recipe(title="Bunny Burger", servings="2")


def _run(args, outcomes, tmp_path, monkeypatch, input=None):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.UrlImporter") as url_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika") as opener,
    ):
        hf_cls.return_value.run.return_value = outcomes
        url_cls.return_value.run.return_value = outcomes
        result = CliRunner().invoke(cli, args, input=input)
    return result, opener


def test_import_hellofresh_writes_archive_and_opens(tmp_path, monkeypatch):
    out = tmp_path / "out"
    result, opener = _run(
        ["import", "hellofresh", "--title", "Bunny", "--yes", "--output", str(out)],
        [ImportOutcome("Bunny", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0, result.output
    files = list(out.glob("*.paprikarecipes"))
    assert len(files) == 1
    opener.assert_called_once()


def test_import_no_open_flag(tmp_path, monkeypatch):
    result, opener = _run(
        [
            "import",
            "hellofresh",
            "--title",
            "B",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("B", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0
    opener.assert_not_called()


def test_import_requires_input(tmp_path, monkeypatch):
    result, _ = _run(["import", "hellofresh"], [], tmp_path, monkeypatch)
    assert result.exit_code != 0
    assert "IMAGES" in result.output or "--title" in result.output


def test_failed_outcome_sets_exit_code(tmp_path, monkeypatch):
    result, _ = _run(
        [
            "import",
            "hellofresh",
            "--title",
            "X",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("X", error="nicht gefunden")],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 1
    assert "nicht gefunden" in result.output


def test_unexpected_error_rendered_short(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls:
        hf_cls.return_value.run.side_effect = RuntimeError("boom")
        result = CliRunner().invoke(cli, ["import", "hellofresh", "--title", "X", "--yes"])
    assert result.exit_code == 1
    assert "Unexpected error" in result.output and "boom" in result.output


def test_import_url_command(tmp_path, monkeypatch):
    result, _ = _run(
        [
            "import",
            "url",
            "https://example.org/r",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("https://example.org/r", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0
    assert list((tmp_path / "o").glob("*.paprikarecipes"))


def test_hint_is_rendered_alongside_error(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    outcome = ImportOutcome(
        "Bunny Burger",
        error="nicht gefunden",
        hint="Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche.",
    )
    with patch.object(HelloFreshImporter, "run", return_value=[outcome]):
        result = CliRunner().invoke(
            cli,
            ["import", "hellofresh", "--title", "Bunny Burger", "--yes", "--no-open",
             "--output", str(tmp_path)],
        )
    assert result.exit_code == 1
    assert "nicht gefunden" in result.output
    assert "keys set brave" in result.output


def test_hint_is_rendered(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    outcome = ImportOutcome(
        "Bunny Burger",
        recipe=Recipe(title="Bunny Burger"),
        hint="Tipp: 'recipes keys set brave' aktiviert die Online-Titelsuche.",
    )
    with patch.object(HelloFreshImporter, "run", return_value=[outcome]):
        result = CliRunner().invoke(
            cli,
            ["import", "hellofresh", "--title", "Bunny Burger", "--yes", "--no-open",
             "--output", str(tmp_path)],
        )
    assert "keys set brave" in result.output
