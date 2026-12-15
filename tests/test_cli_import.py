import gzip
import io
import json
import zipfile
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from PIL import Image

from recipe_manager.cli.main import cli
from recipe_manager.models import ImportOutcome, Recipe
from recipe_manager.sources.hellofresh_web import Candidate

RECIPE = Recipe(title="Bunny Burger", servings="2")


def _run(args, outcomes, tmp_path, monkeypatch, input=None):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.importers.hellofresh.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.importers.url.UrlImporter") as url_cls,
        patch("recipe_manager.export.paprika.open_in_paprika") as opener,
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


def test_unexpected_error_rendered_short(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch("recipe_manager.importers.hellofresh.HelloFreshImporter") as hf_cls:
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


@pytest.mark.parametrize("failed", [False, True])
def test_hint_is_rendered(tmp_path, monkeypatch, failed):
    outcome = ImportOutcome(
        "Bunny",
        recipe=None if failed else RECIPE,
        error="nicht gefunden" if failed else None,
        hint="Tipp: recipes keys set brave",
    )
    result, _ = _run(
        [
            "import",
            "hellofresh",
            "--title",
            "Bunny",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path),
        ],
        [outcome],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == (1 if failed else 0)
    assert "keys set brave" in result.output
    if failed:
        assert "nicht gefunden" in result.output
        assert not list(tmp_path.glob("*.paprikarecipes"))


@pytest.mark.parametrize("servings", [0, 1, 5])
def test_servings_out_of_range_exits_2(servings, tmp_path, monkeypatch):
    result, _ = _run(
        ["import", "hellofresh", "--title", "X", "--servings", str(servings)],
        [],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 2
    assert "servings" in result.output.lower() and "2" in result.output


@pytest.mark.parametrize("servings", [2, 3, 4])
def test_servings_in_range_passed_through(tmp_path, monkeypatch, servings):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    with patch("recipe_manager.importers.hellofresh.HelloFreshImporter") as importer:
        importer.return_value.run.return_value = []
        result = CliRunner().invoke(
            cli, ["import", "hellofresh", "--title", "X", "--servings", str(servings)]
        )
    assert result.exit_code == 0, result.output
    assert importer.return_value.run.call_args.kwargs["servings"] == servings


def test_json_mixed_results(tmp_path, monkeypatch):
    outcomes = [
        ImportOutcome("Bunny", recipe=RECIPE),
        ImportOutcome("Missing", error="nicht gefunden", hint="Tipp: xyz"),
    ]
    result, opener = _run(
        ["--json", "import", "hellofresh", "--title", "X", "--no-open", "--output", str(tmp_path)],
        outcomes,
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 1, result.output
    payload = json.loads(result.output)
    assert payload["archive"] is not None
    assert payload["outcomes"] == [
        {
            "source_ref": "Bunny",
            "status": "imported",
            "title": "Bunny Burger",
            "error": None,
            "hint": None,
        },
        {
            "source_ref": "Missing",
            "status": "error",
            "title": None,
            "error": "nicht gefunden",
            "hint": "Tipp: xyz",
        },
    ]
    assert result.output.count("\n") == 1
    opener.assert_not_called()


def test_json_selects_first_candidate_and_exports_without_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    candidates = [
        Candidate("Käse", "https://example.org/a"),
        Candidate("B", "https://example.org/b"),
    ]
    with (
        patch("recipe_manager.importers.hellofresh.search", return_value=candidates),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe", return_value=Recipe(title="Käse")
        ) as fetch,
    ):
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
                str(tmp_path),
            ],
        )
    assert result.exit_code == 0, result.output
    assert fetch.call_args.args[0] == candidates[0].url
    assert "Käse" in result.output
    [outcome] = json.loads(result.output)["outcomes"]
    assert outcome["status"] == "imported"
    assert outcome["title"] == "Käse"


def test_json_no_archive_when_nothing_accepted(tmp_path, monkeypatch):
    result, opener = _run(
        ["--json", "import", "hellofresh", "--title", "X", "--output", str(tmp_path)],
        [ImportOutcome("Missing", error="nicht gefunden")],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 1
    assert json.loads(result.output)["archive"] is None
    opener.assert_not_called()


def test_skip_then_edit_without_photo_client(tmp_path, monkeypatch):
    with patch("httpx.Client", side_effect=AssertionError("unexpected photo client")):
        result, opener = _run(
            ["import", "url", "a", "b", "--output", str(tmp_path)],
            [
                ImportOutcome("a", recipe=Recipe(title="Skip", image_url="https://example.org/a")),
                ImportOutcome("b", recipe=RECIPE),
            ],
            tmp_path,
            monkeypatch,
            input="s\ne\ntitle\nEdited\ny\n",
        )
    assert result.exit_code == 0, result.output
    assert "Übersprungen: Skip" in result.output
    opener.assert_called_once_with(tmp_path / "Edited.paprikarecipes")


def test_json_mixed_photos_preserve_archive_order(tmp_path, monkeypatch, httpx_mock):
    photo = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(photo, format="PNG")
    httpx_mock.add_response(url="https://example.org/a", content=photo.getvalue())
    httpx_mock.add_response(url="https://example.org/c", status_code=404)
    result, _ = _run(
        ["--json", "import", "url", "a", "b", "c", "--output", str(tmp_path), "--no-open"],
        [
            ImportOutcome("a", recipe=Recipe(title="A", image_url="https://example.org/a")),
            ImportOutcome("b", recipe=RECIPE),
            ImportOutcome("c", recipe=Recipe(title="C", image_url="https://example.org/c")),
        ],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0, result.output
    with zipfile.ZipFile(json.loads(result.output)["archive"]) as archive:
        recipes = [json.loads(gzip.decompress(archive.read(name))) for name in archive.namelist()]
    assert [r["name"] for r in recipes] == ["A", "Bunny Burger", "C"]
    assert [bool(r["photo_data"]) for r in recipes] == [True, False, False]
