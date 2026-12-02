from __future__ import annotations

import dataclasses
import json
import os
import tomllib
import typing
from dataclasses import dataclass
from pathlib import Path

import tomli_w

from recipe_manager.errors import ConfigError

DEFAULT_MODEL = "google/gemini-3-flash-preview"

KEY_ENV = {
    "openrouter": "OPENROUTER_API_KEY",
    "brave": "BRAVE_SEARCH_API_KEY",
}


@dataclass
class Config:
    vision_model: str = DEFAULT_MODEL
    output_dir: str = "."
    default_servings: int = 2


def config_dir() -> Path:
    override = os.environ.get("RECIPE_MANAGER_CONFIG")
    if override:
        return Path(override)
    return Path.home() / ".config" / "recipe-manager"


def load_config() -> Config:
    path = config_dir() / "config.toml"
    if not path.exists():
        return Config()
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid config file {path}: {exc}") from exc
    hints = typing.get_type_hints(Config)
    known: dict[str, typing.Any] = {}
    for key, value in data.items():
        expected = hints.get(key)
        if expected is None:
            continue
        if expected is int and isinstance(value, bool):
            raise ConfigError(
                f"Invalid type for {key} in {path}: "
                f"expected {expected.__name__}, got {type(value).__name__}"
            )
        if not isinstance(value, expected):
            raise ConfigError(
                f"Invalid type for {key} in {path}: "
                f"expected {expected.__name__}, got {type(value).__name__}"
            )
        known[key] = value
    return Config(**known)


def save_config(cfg: Config) -> Path:
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "config.toml"
    path.write_text(tomli_w.dumps(dataclasses.asdict(cfg)))
    return path


def _keys_path() -> Path:
    return config_dir() / "keys.json"


def get_key(name: str) -> str | None:
    env = KEY_ENV.get(name)
    if env and os.environ.get(env):
        return os.environ[env]
    path = _keys_path()
    if path.exists():
        try:
            keys: dict[str, str] = json.loads(path.read_text())
            return keys.get(name)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid keys file {path}: {exc}") from exc
    return None


def set_key(name: str, value: str) -> Path:
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = _keys_path()
    if path.exists():
        path.chmod(0o600)  # self-heal pre-existing loose permissions before writing
        try:
            keys = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid keys file {path}: {exc}") from exc
    else:
        keys = {}
    keys[name] = value
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(keys, fh, indent=2)
    return path
