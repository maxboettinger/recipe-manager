import json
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
            [
                "import",
                "hellofresh",
                "--title",
                "Bunny Burger",
                "--yes",
                "--no-open",
                "--output",
                str(tmp_path),
            ],
        )
    assert result.exit_code == 1
    assert "nicht gefunden" in result.output
    assert "keys set brave" in result.output


def test_servings_out_of_range_exits_2(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch("recipe_manager.cli.import_cmd.HelloFreshImporter"):
        result = CliRunner().invoke(
            cli, ["import", "hellofresh", "--title", "X", "--servings", "0"]
        )
    assert result.exit_code == 2
    assert "servings" in result.output.lower() and "2" in result.output


def test_servings_in_range_passed_through(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika"),
    ):
        hf_cls.return_value.run.return_value = [ImportOutcome("X", recipe=RECIPE)]
        result = CliRunner().invoke(
            cli,
            [
                "import",
                "hellofresh",
                "--title",
                "X",
                "--servings",
                "3",
                "--yes",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 0, result.output
    _, kwargs = hf_cls.return_value.run.call_args
    assert kwargs["servings"] == 3


def test_json_flag_outputs_single_json_object_and_hides_rich_output(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    outcomes = [
        ImportOutcome("Bunny", recipe=RECIPE),
        ImportOutcome("Missing", error="nicht gefunden", hint="Tipp: xyz"),
    ]
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika") as opener,
    ):
        hf_cls.return_value.run.return_value = outcomes
        result = CliRunner().invoke(
            cli,
            [
                "--json",
                "import",
                "hellofresh",
                "--title",
                "X",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 1, result.output
    payload = json.loads(result.output)
    statuses = [o["status"] for o in payload["outcomes"]]
    assert statuses == ["imported", "error"]
    assert payload["archive"] is not None
    assert payload["outcomes"][1]["error"] == "nicht gefunden"
    assert payload["outcomes"][1]["hint"] == "Tipp: xyz"
    # json.loads succeeding on the whole of stdout already proves no rich text
    # leaked in before/after the payload (mixed content would fail to parse).
    assert result.output.count("\n") == 1
    opener.assert_not_called()


def test_json_flag_forces_non_interactive_confirmation(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    outcomes = [ImportOutcome("Bunny", recipe=RECIPE)]
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika"),
    ):
        hf_cls.return_value.run.return_value = outcomes
        # no --yes, no stdin input: would hang/abort if confirm() prompted interactively
        result = CliRunner().invoke(
            cli,
            [
                "--json",
                "import",
                "hellofresh",
                "--title",
                "X",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["outcomes"][0]["status"] == "imported"
    assert payload["outcomes"][0]["title"] == "Bunny Burger"


def test_json_flag_archive_none_when_nothing_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    outcomes = [ImportOutcome("Missing", error="nicht gefunden")]
    with patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls:
        hf_cls.return_value.run.return_value = outcomes
        result = CliRunner().invoke(
            cli,
            [
                "--json",
                "import",
                "hellofresh",
                "--title",
                "X",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["archive"] is None


def test_json_output_preserves_umlauts_unescaped(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    recipe = Recipe(title="Zwiebelkuchen mit Käse", servings="2")
    outcomes = [ImportOutcome("Zwiebelkuchen", recipe=recipe)]
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika"),
    ):
        hf_cls.return_value.run.return_value = outcomes
        result = CliRunner().invoke(
            cli,
            [
                "--json",
                "import",
                "hellofresh",
                "--title",
                "X",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 0, result.output
    # ensure_ascii=False is pinned: raw stdout carries the literal umlaut, not ä.
    assert "Käse" in result.output
    payload = json.loads(result.output)
    assert payload["outcomes"][0]["title"] == "Zwiebelkuchen mit Käse"


def test_servings_boundary_2_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika"),
    ):
        hf_cls.return_value.run.return_value = [ImportOutcome("X", recipe=RECIPE)]
        result = CliRunner().invoke(
            cli,
            [
                "import",
                "hellofresh",
                "--title",
                "X",
                "--servings",
                "2",
                "--yes",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 0, result.output
    _, kwargs = hf_cls.return_value.run.call_args
    assert kwargs["servings"] == 2


def test_servings_boundary_4_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika"),
    ):
        hf_cls.return_value.run.return_value = [ImportOutcome("X", recipe=RECIPE)]
        result = CliRunner().invoke(
            cli,
            [
                "import",
                "hellofresh",
                "--title",
                "X",
                "--servings",
                "4",
                "--yes",
                "--no-open",
                "--output",
                str(tmp_path / "o"),
            ],
        )
    assert result.exit_code == 0, result.output
    _, kwargs = hf_cls.return_value.run.call_args
    assert kwargs["servings"] == 4


def test_servings_boundary_5_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch("recipe_manager.cli.import_cmd.HelloFreshImporter"):
        result = CliRunner().invoke(
            cli, ["import", "hellofresh", "--title", "X", "--servings", "5"]
        )
    assert result.exit_code == 2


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
            [
                "import",
                "hellofresh",
                "--title",
                "Bunny Burger",
                "--yes",
                "--no-open",
                "--output",
                str(tmp_path),
            ],
        )
    assert "keys set brave" in result.output
