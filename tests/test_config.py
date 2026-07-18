import json
import os
from pathlib import Path

import pytest

from recipe_manager.config import KEY_ENV, Config, get_key, load_config, save_config, set_key
from recipe_manager.errors import ConfigError


def test_key_env_covers_openrouter_and_brave_only():
    assert set(KEY_ENV) == {"openrouter", "brave"}
    assert "mistral" not in KEY_ENV


def test_load_config_defaults_when_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    cfg = load_config()
    assert cfg.vision_model == "google/gemini-3-flash-preview"
    assert cfg.default_servings == 2


def test_save_and_load_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    save_config(Config(default_servings=4, output_dir="/tmp/out"))
    cfg = load_config()
    assert cfg.default_servings == 4
    assert cfg.output_dir == "/tmp/out"


def test_load_config_ignores_unknown_keys(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    (tmp_path / "config.toml").write_text('bogus = "x"\ndefault_servings = 3\n')
    assert load_config().default_servings == 3


def test_load_config_rejects_wrong_type(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    (tmp_path / "config.toml").write_text("vision_model = 3\n")
    with pytest.raises(ConfigError, match="vision_model"):
        load_config()


def test_load_config_rejects_wrong_type_for_int_field(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    (tmp_path / "config.toml").write_text('default_servings = "vier"\n')
    with pytest.raises(ConfigError, match="default_servings"):
        load_config()


def test_load_config_rejects_bool_for_int_field(monkeypatch, tmp_path):
    # bool is a subclass of int in Python, so isinstance(True, int) is True; TOML
    # `default_servings = true` must not silently pass as a valid int.
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    (tmp_path / "config.toml").write_text("default_servings = true\n")
    with pytest.raises(ConfigError, match="default_servings"):
        load_config()


def test_set_key_writes_0600_and_get_key_reads(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    path = set_key("openrouter", "sk-or-123")
    assert path.stat().st_mode & 0o777 == 0o600
    assert json.loads(path.read_text())["openrouter"] == "sk-or-123"
    assert get_key("openrouter") == "sk-or-123"
    assert get_key("unknown") is None


def test_env_var_beats_stored_key(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    set_key("openrouter", "stored")
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env")
    assert get_key("openrouter") == "from-env"


def test_set_key_chmods_preexisting_file_before_writing(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    keys_path = tmp_path / "keys.json"
    keys_path.write_text("{}")
    keys_path.chmod(0o644)

    calls: list[tuple[str, int]] = []
    orig_chmod = Path.chmod
    orig_open = os.open

    def tracking_chmod(self, mode, *args, **kwargs):
        if self == keys_path:
            calls.append(("chmod", mode))
        return orig_chmod(self, mode, *args, **kwargs)

    def tracking_open(path, flags, mode=0o777, *args, **kwargs):
        if str(path) == str(keys_path):
            calls.append(("open", mode))
        return orig_open(path, flags, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "chmod", tracking_chmod)
    monkeypatch.setattr(os, "open", tracking_open)

    set_key("openrouter", "sk-or-123")

    assert calls[0] == ("chmod", 0o600), "file must be chmod'd 0600 before it is opened for writing"
    assert calls[1] == ("open", 0o600)
    assert keys_path.stat().st_mode & 0o777 == 0o600
