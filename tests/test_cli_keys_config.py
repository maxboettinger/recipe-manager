import json

from click.testing import CliRunner

from recipe_manager.cli.main import cli


def test_keys_set_and_list(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    runner = CliRunner()
    result = runner.invoke(cli, ["keys", "set", "openrouter"], input="sk-or-abc\n")
    assert result.exit_code == 0
    assert json.loads((tmp_path / "keys.json").read_text())["openrouter"] == "sk-or-abc"

    result = runner.invoke(cli, ["keys", "list"])
    assert "openrouter" in result.output
    assert "sk-or-abc" not in result.output  # never print secrets


def test_keys_path(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["keys", "path"])
    assert str(tmp_path / "keys.json") in result.output


def test_config_set_get_path(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(cli, ["config", "set", "default_servings", "4"]).exit_code == 0
    result = runner.invoke(cli, ["config", "get", "default_servings"])
    assert "4" in result.output
    assert str(tmp_path / "config.toml") in runner.invoke(cli, ["config", "path"]).output


def test_config_set_unknown_key_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["config", "set", "nope", "1"])
    assert result.exit_code != 0
