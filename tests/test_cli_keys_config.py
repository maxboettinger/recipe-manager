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
    assert str(tmp_path / "keys.json") in result.output.replace("\n", "")


def test_config_set_get_path(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(cli, ["config", "set", "default_servings", "4"]).exit_code == 0
    result = runner.invoke(cli, ["config", "get", "default_servings"])
    assert "4" in result.output
    path_result = runner.invoke(cli, ["config", "path"]).output.replace("\n", "")
    assert str(tmp_path / "config.toml") in path_result


def test_config_set_echoes_coerced_int_value(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["config", "set", "default_servings", "03"])
    assert result.exit_code == 0
    flat = result.output.replace("\n", "")
    assert "= 3 (" in flat  # coerced int, not the raw "03" string
    assert "03" not in flat


def test_config_set_unknown_key_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["config", "set", "nope", "1"])
    assert result.exit_code != 0


def test_config_set_non_integer_value_fails_cleanly(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["config", "set", "default_servings", "abc"])
    assert result.exit_code != 0
    assert "integer" in result.output
    assert "Traceback" not in result.output


def test_corrupted_config_fails_cleanly(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    (tmp_path / "config.toml").write_text("not [valid toml")
    result = CliRunner().invoke(cli, ["config", "get", "default_servings"])
    assert result.exit_code == 1
    assert "Invalid config file" in result.output
    assert "Traceback" not in result.output
