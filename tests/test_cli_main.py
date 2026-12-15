import json
import subprocess
import sys
from unittest.mock import patch

import pytest
from click.testing import CliRunner

import recipe_manager.console as console_module
from recipe_manager.cli.main import cli, handle_errors
from recipe_manager.errors import RecipeManagerError


def test_version():
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert "1.2.0" in result.output


def test_help_lists_commands_without_loading_import_dependencies():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from recipe_manager.cli.main import cli; "
            "cli(standalone_mode=False); print(*sys.modules, file=sys.stderr)",
            "-h",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    for command in ("config", "doctor", "import", "keys"):
        assert command in result.stdout
    assert not {"recipe_scrapers", "zxingcpp", "PIL", "httpx", "pydantic"}.intersection(
        result.stderr.split()
    )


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


@pytest.mark.parametrize("verbose", [False, True])
def test_unexpected_error_traceback_requires_verbose(verbose):
    args = ["-v"] if verbose else []
    with patch("recipe_manager.cli.import_cmd.load_config", side_effect=RuntimeError("boom")):
        result = CliRunner().invoke(cli, [*args, "import", "hellofresh", "--title", "X"])
    assert result.exit_code == 1
    assert ("Traceback" in result.output) == verbose
    assert "Unexpected error" in result.output and "boom" in result.output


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


@pytest.mark.parametrize("flags", [["--json"], ["-v", "--json"]])
def test_json_error_envelope_suppresses_traceback(flags):
    with patch("recipe_manager.cli.import_cmd.load_config", side_effect=ValueError("kaputt")):
        result = CliRunner().invoke(cli, [*flags, "import", "hellofresh", "--title", "X"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"] == "ValueError: kaputt"
    assert result.output.count("\n") == 1
    assert "Traceback" not in result.output
