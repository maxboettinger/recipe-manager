from unittest.mock import patch

from click.testing import CliRunner

from recipe_manager.cli.main import cli


def test_doctor_all_good(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "openrouter" in result.output.lower()


def test_doctor_fails_without_key(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["doctor"])
    assert result.exit_code == 1


def test_doctor_brave_key_is_optional(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["doctor"])
    assert result.exit_code == 0  # missing brave key never fails doctor
    assert "brave" in result.output.lower()
    assert "optional" in result.output.lower()
