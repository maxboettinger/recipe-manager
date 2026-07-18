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
