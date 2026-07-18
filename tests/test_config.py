import json

from recipe_manager.config import Config, get_key, load_config, save_config, set_key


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
