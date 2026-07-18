from click.testing import CliRunner

from recipe_manager.cli.main import cli


def test_version():
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_help_lists_program():
    result = CliRunner().invoke(cli, ["-h"])
    assert result.exit_code == 0
    assert "recipes" in result.output
