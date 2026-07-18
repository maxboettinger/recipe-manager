import json
import os
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from recipe_manager.cli.doctor_cmd import _check_config_dir, _symbol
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


def test_doctor_config_dir_check_passes_for_writable_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["doctor"])
    assert result.exit_code == 0
    assert "config dir" in result.output.lower()


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="permission checks are bypassed when running as root",
)
def test_doctor_config_dir_check_fails_for_readonly_dir(monkeypatch, tmp_path):
    tmp_path.chmod(0o500)
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    try:
        with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
            result = CliRunner().invoke(cli, ["doctor"])
        assert result.exit_code == 1
    finally:
        tmp_path.chmod(0o700)


def test_check_config_dir_probes_writability(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    ok, detail = _check_config_dir()
    assert ok is True
    assert detail == str(tmp_path)
    assert not (tmp_path / ".doctor-probe").exists()  # probe file cleaned up


def test_doctor_json_output(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-x")
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["--json", "doctor"])
    payload = json.loads(result.output)
    assert result.output.count("\n") == 1  # single JSON object, nothing else
    assert payload["ok"] == (result.exit_code == 0)
    assert payload["ok"] is True
    brave = next(c for c in payload["checks"] if "brave" in c["name"].lower())
    assert brave["required"] is False
    names = {c["name"] for c in payload["checks"]}
    assert {"passed", "required", "detail", "name"} <= set(next(iter(payload["checks"])).keys())
    assert len(names) == len(payload["checks"])


def test_doctor_json_output_reflects_failure_exit_code(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with patch("recipe_manager.cli.doctor_cmd._check_network", return_value=True):
        result = CliRunner().invoke(cli, ["--json", "doctor"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False


def test_symbol_returns_expected_markers():
    assert _symbol(True, True) == "[green]✓[/]"
    assert _symbol(False, True) == "[red]✗[/]"
    assert _symbol(False, False) == "[yellow]○[/]"
