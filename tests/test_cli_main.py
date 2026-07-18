import json
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

import recipe_manager.console as console_module
from recipe_manager.cli.main import cli, handle_errors
from recipe_manager.errors import RecipeManagerError


def test_version():
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_help_lists_program():
    result = CliRunner().invoke(cli, ["-h"])
    assert result.exit_code == 0
    assert "recipes" in result.output


def test_console_is_shared_singleton():
    from recipe_manager.cli.main import console as main_console

    assert console_module.console is main_console


def test_handle_errors_styles_recipe_manager_error(capsys):
    @handle_errors
    def boom():
        raise RecipeManagerError("etwas kaputt")

    with pytest.raises(SystemExit) as exc_info:
        boom()
    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    assert "Error:" in out and "etwas kaputt" in out


def test_handle_errors_prints_traceback_when_verbose():
    @handle_errors
    def boom():
        raise RuntimeError("boom")

    @click.command()
    @click.pass_context
    def runner(ctx):
        ctx.obj = {"verbose": True}
        boom()

    result = CliRunner().invoke(runner, [])
    assert result.exit_code == 1
    assert "Traceback" in result.output
    assert "Unexpected error" in result.output and "boom" in result.output


def test_handle_errors_hides_traceback_without_verbose():
    @handle_errors
    def boom():
        raise RuntimeError("boom")

    @click.command()
    @click.pass_context
    def runner(ctx):
        ctx.obj = {"verbose": False}
        boom()

    result = CliRunner().invoke(runner, [])
    assert result.exit_code == 1
    assert "Traceback" not in result.output
    assert "Unexpected error" in result.output


def test_json_error_envelope_for_config_error(tmp_path, monkeypatch):
    # Reproduces the real "malformed config.toml -> ConfigError" case end-to-end
    # through a command decorated with handle_errors, under --json.
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    (cfg_dir / "config.toml").write_text("vision_model = ")  # invalid TOML
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(cfg_dir))

    result = CliRunner().invoke(cli, ["--json", "import", "hellofresh", "--title", "X"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"]
    assert result.output.count("\n") == 1


def test_json_error_envelope_for_unexpected_exception(tmp_path, monkeypatch):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch(
        "recipe_manager.cli.import_cmd.load_config", side_effect=ValueError("kaputt")
    ):
        result = CliRunner().invoke(cli, ["--json", "import", "hellofresh", "--title", "X"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"] == "ValueError: kaputt"
    assert result.output.count("\n") == 1


def test_json_suppresses_traceback_with_verbose_flag(tmp_path, monkeypatch):
    """Verify that --json suppresses the rich traceback even when -v is set."""
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with patch(
        "recipe_manager.cli.import_cmd.load_config", side_effect=ValueError("kaputt")
    ):
        result = CliRunner().invoke(
            cli, ["-v", "--json", "import", "hellofresh", "--title", "X"]
        )

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"] == "ValueError: kaputt"
    assert result.output.count("\n") == 1
    assert "Traceback" not in result.output
