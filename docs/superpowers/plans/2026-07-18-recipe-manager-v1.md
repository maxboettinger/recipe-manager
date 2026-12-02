# recipe-manager v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the `recipes` CLI that imports Hello Fresh card photos and recipe URLs into Paprika 3 via `.paprikarecipes` files.

**Architecture:** Canonical Pydantic `Recipe` model at the hub; independent layers (`sources/` fetch+parse, `extraction/` vision LLM, `export/` Paprika writer, `importers/` orchestrators in a tiny registry); Click+rich CLI on top that contains no business logic.

**Tech Stack:** Python 3.13, uv, hatchling, click, rich, httpx, pydantic v2, recipe-scrapers, zxing-cpp, pillow, tomli-w; pytest + pytest-httpx + ruff for dev.

Spec: `docs/superpowers/specs/2026-07-18-recipe-manager-design.md`

## Global Constraints

- Python `>=3.13`; dependency manager is **uv** (`uv add`, `uv run`, `uv.lock` committed).
- Console command is **`recipes`**; distribution/package name is **`recipe-manager`** / `recipe_manager`.
- `src/` layout: all code under `src/recipe_manager/`.
- Vision model default: **`google/gemini-3-flash-preview`** via OpenRouter (`https://openrouter.ai/api/v1/chat/completions`).
- Hello Fresh: **public pages only** — never use `gw.hellofresh.com` or tokens scraped from HTML.
- All Hello Fresh HTTP: browser UA + `Accept-Language: de-DE,de;q=0.9,en;q=0.5`, `follow_redirects=True`, timeout 20s.
- Photos embedded in Paprika files: JPEG, max 2048×2048.
- Config dir: `~/.config/recipe-manager/` (override via `RECIPE_MANAGER_CONFIG` env var); `keys.json` must be mode 0600.
- Key resolution order: env var (`OPENROUTER_API_KEY`) → stored `keys.json`.
- CLI layer (`cli/`) contains no business logic; importers/sources/export never import from `cli/`.
- Run tests with `uv run pytest`, lint with `uv run ruff check .` — both must pass before every commit.

---

### Task 1: Project scaffolding + root CLI

**Files:**
- Modify: `pyproject.toml`
- Delete: `main.py`
- Create: `src/recipe_manager/__init__.py`, `src/recipe_manager/cli/__init__.py`, `src/recipe_manager/cli/main.py`
- Test: `tests/test_cli_main.py`

**Interfaces:**
- Produces: Click group `cli` and module-level `console: rich.console.Console` in `recipe_manager.cli.main` — every later CLI task imports both (`from recipe_manager.cli.main import cli, console`).

- [ ] **Step 1: Replace pyproject.toml**

```toml
[project]
name = "recipe-manager"
version = "0.1.0"
description = "Import recipes from anywhere into Paprika 3"
readme = "README.md"
requires-python = ">=3.13"
dependencies = [
    "click>=8.1",
    "rich>=13.7",
    "httpx>=0.27",
    "pydantic>=2.7",
    "recipe-scrapers>=15",
    "zxing-cpp>=2.2",
    "pillow>=10",
    "tomli-w>=1.0",
]

[project.scripts]
recipes = "recipe_manager.cli.main:cli"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/recipe_manager"]

[dependency-groups]
dev = [
    "pytest>=8",
    "pytest-httpx>=0.30",
    "qrcode[pil]>=7.4",
    "ruff>=0.5",
]

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Delete `main.py`** (uv init artifact): `rm main.py`

- [ ] **Step 3: Write the failing test** — `tests/test_cli_main.py`

```python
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
```

- [ ] **Step 4: Run test to verify it fails**

Run: `uv sync && uv run pytest tests/test_cli_main.py -v`
Expected: FAIL (ModuleNotFoundError: recipe_manager)

- [ ] **Step 5: Create the package**

`src/recipe_manager/__init__.py`:

```python
__version__ = "0.1.0"
```

`src/recipe_manager/cli/__init__.py`: empty file.

`src/recipe_manager/cli/main.py`:

```python
import click
from rich.console import Console

console = Console()


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="recipe-manager", prog_name="recipes")
@click.option("-v", "--verbose", is_flag=True, help="Show tracebacks and debug detail.")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """Import recipes from anywhere into Paprika 3."""
    ctx.obj = {"verbose": verbose}


# Command modules register themselves against `cli` on import (appended in later tasks).
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `uv sync && uv run pytest tests/test_cli_main.py -v` — Expected: 2 PASS.
Also verify the entry point: `uv run recipes -h` prints help.

- [ ] **Step 7: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A
git commit -m "feat: scaffold recipe-manager package with recipes CLI entry point"
```

---

### Task 2: Canonical models, errors, registry

**Files:**
- Create: `src/recipe_manager/models.py`, `src/recipe_manager/errors.py`, `src/recipe_manager/registry.py`
- Modify: `src/recipe_manager/cli/main.py` (add `handle_errors`)
- Test: `tests/test_models.py`, `tests/test_registry.py`

**Interfaces:**
- Produces:
  - `models.Ingredient(name: str, amount: str | None = None, pantry: bool = False)`
  - `models.Step(title: str | None = None, text: str)`
  - `models.Nutrition(per_portion: dict[str, str] = {}, per_100g: dict[str, str] = {})`
  - `models.Recipe(title: str, description="", ingredients=[], steps=[], nutrition=Nutrition(), servings="", prep_time="", total_time="", difficulty="", categories=[], tags=[], allergens=[], utensils=[], tips=[], source="", source_url="", image_url="", card_number: str | None = None, notes="")` — all Pydantic BaseModel.
  - `models.ImportOutcome(source_ref: str, recipe: Recipe | None = None, error: str | None = None)` — dataclass.
  - `errors`: `RecipeManagerError` and subclasses `ConfigError`, `ExtractionError`, `SourceNotFound`, `AmbiguousMatch`, `ExportError`.
  - `registry.IMPORTER_REGISTRY: dict[str, type]` and `registry.register(cls)` decorator (keys on `cls.name`).
  - `cli.main.handle_errors(fn)` decorator: catches `RecipeManagerError`, prints red message, `SystemExit(1)`.

- [ ] **Step 1: Write failing tests**

`tests/test_models.py`:

```python
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def test_recipe_minimal_defaults():
    r = Recipe(title="Bunny Burger")
    assert r.title == "Bunny Burger"
    assert r.ingredients == [] and r.steps == [] and r.categories == []
    assert r.nutrition.per_portion == {}


def test_recipe_full_roundtrip():
    r = Recipe(
        title="Bunny Burger mit Beyond Meat",
        ingredients=[
            Ingredient(name="Karotten Buns", amount="2"),
            Ingredient(name="Olivenöl", pantry=True),
        ],
        steps=[Step(title="Kleine Vorbereitung", text="Backofen auf 220 °C vorheizen.")],
        nutrition=Nutrition(per_portion={"Brennwert": "968 kcal"}),
        tags=["Vegetarisch", "Family"],
    )
    again = Recipe.model_validate(r.model_dump())
    assert again == r
    assert again.ingredients[1].pantry is True
```

`tests/test_registry.py`:

```python
from recipe_manager.registry import IMPORTER_REGISTRY, register


def test_register_adds_class_by_name():
    @register
    class DummyImporter:
        name = "dummy"

    assert IMPORTER_REGISTRY["dummy"] is DummyImporter
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_models.py tests/test_registry.py -v` → FAIL (no module).

- [ ] **Step 3: Implement**

`src/recipe_manager/models.py`:

```python
from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field


class Ingredient(BaseModel):
    name: str
    amount: str | None = None  # "350 g", "2", "nach Geschmack"
    pantry: bool = False  # Basiszutat aus der eigenen Küche


class Step(BaseModel):
    title: str | None = None
    text: str


class Nutrition(BaseModel):
    per_portion: dict[str, str] = Field(default_factory=dict)
    per_100g: dict[str, str] = Field(default_factory=dict)


class Recipe(BaseModel):
    title: str
    description: str = ""
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    nutrition: Nutrition = Field(default_factory=Nutrition)
    servings: str = ""
    prep_time: str = ""
    total_time: str = ""
    difficulty: str = ""
    categories: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    utensils: list[str] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
    source: str = ""
    source_url: str = ""
    image_url: str = ""
    card_number: str | None = None
    notes: str = ""


@dataclass
class ImportOutcome:
    source_ref: str
    recipe: Recipe | None = None
    error: str | None = None
```

`src/recipe_manager/errors.py`:

```python
class RecipeManagerError(Exception):
    """Base for all expected recipe-manager failures."""


class ConfigError(RecipeManagerError):
    pass


class ExtractionError(RecipeManagerError):
    pass


class SourceNotFound(RecipeManagerError):
    pass


class AmbiguousMatch(RecipeManagerError):
    def __init__(self, message: str, candidates: list):
        super().__init__(message)
        self.candidates = candidates


class ExportError(RecipeManagerError):
    pass
```

`src/recipe_manager/registry.py`:

```python
IMPORTER_REGISTRY: dict[str, type] = {}


def register(cls: type) -> type:
    IMPORTER_REGISTRY[cls.name] = cls
    return cls
```

Append to `src/recipe_manager/cli/main.py` (below the `cli` group, above the command-module imports comment):

```python
import functools

from recipe_manager.errors import RecipeManagerError


def handle_errors(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except RecipeManagerError as exc:
            console.print(f"[red]Error:[/] {exc}")
            raise SystemExit(1) from exc

    return wrapper
```

(Move the `import functools` to the top of the file with the other imports.)

- [ ] **Step 4: Run tests** — `uv run pytest -v` → all PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add canonical Recipe models, error hierarchy, importer registry"
```

---

### Task 3: Config and key management services

**Files:**
- Create: `src/recipe_manager/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `config.Config` dataclass: `vision_model: str = "google/gemini-3-flash-preview"`, `output_dir: str = "."`, `default_servings: int = 2`
  - `config.config_dir() -> Path` (honors `RECIPE_MANAGER_CONFIG` env)
  - `config.load_config() -> Config`, `config.save_config(cfg: Config) -> Path`
  - `config.get_key(name: str) -> str | None`, `config.set_key(name: str, value: str) -> Path`
  - `config.KEY_ENV = {"openrouter": "OPENROUTER_API_KEY", "mistral": "MISTRAL_API_KEY"}`

- [ ] **Step 1: Write failing tests** — `tests/test_config.py`

```python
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
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_config.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/config.py`

```python
from __future__ import annotations

import dataclasses
import json
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

import tomli_w

DEFAULT_MODEL = "google/gemini-3-flash-preview"

KEY_ENV = {"openrouter": "OPENROUTER_API_KEY", "mistral": "MISTRAL_API_KEY"}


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
    data = tomllib.loads(path.read_text())
    known = {f.name for f in dataclasses.fields(Config)}
    return Config(**{k: v for k, v in data.items() if k in known})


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
        return json.loads(path.read_text()).get(name)
    return None


def set_key(name: str, value: str) -> Path:
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = _keys_path()
    keys = json.loads(path.read_text()) if path.exists() else {}
    keys[name] = value
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(keys, fh, indent=2)
    path.chmod(0o600)  # self-heal pre-existing loose permissions
    return path
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_config.py -v` → 5 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add TOML config and 0600 key storage with env-var precedence"
```

---

### Task 4: `recipes keys` and `recipes config` commands

**Files:**
- Create: `src/recipe_manager/cli/keys_cmd.py`, `src/recipe_manager/cli/config_cmd.py`
- Modify: `src/recipe_manager/cli/main.py` (register command modules)
- Test: `tests/test_cli_keys_config.py`

**Interfaces:**
- Consumes: `config.*` from Task 3; `cli`, `console` from Task 1.
- Produces: CLI commands `recipes keys set|list|path`, `recipes config get|set|path`.

- [ ] **Step 1: Write failing tests** — `tests/test_cli_keys_config.py`

```python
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
    assert str(tmp_path / "keys.json") in result.output


def test_config_set_get_path(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    runner = CliRunner()
    assert runner.invoke(cli, ["config", "set", "default_servings", "4"]).exit_code == 0
    result = runner.invoke(cli, ["config", "get", "default_servings"])
    assert "4" in result.output
    assert str(tmp_path / "config.toml") in runner.invoke(cli, ["config", "path"]).output


def test_config_set_unknown_key_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path))
    result = CliRunner().invoke(cli, ["config", "set", "nope", "1"])
    assert result.exit_code != 0
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_cli_keys_config.py -v` → FAIL (no such command).

- [ ] **Step 3: Implement**

`src/recipe_manager/cli/keys_cmd.py`:

```python
import click

from recipe_manager import config
from recipe_manager.cli.main import cli, console


@cli.group("keys")
def keys_group() -> None:
    """Manage API keys."""


@keys_group.command("set")
@click.argument("name", type=click.Choice(sorted(config.KEY_ENV)))
def keys_set(name: str) -> None:
    """Store an API key (prompted, never echoed)."""
    value = click.prompt(f"{name} API key", hide_input=True)
    path = config.set_key(name, value.strip())
    console.print(f"[green]✓[/] Stored key for [bold]{name}[/] in {path}")


@keys_group.command("list")
def keys_list() -> None:
    """List which keys are configured (values never shown)."""
    for name in sorted(config.KEY_ENV):
        stored = config.get_key(name)
        status = "[green]set[/]" if stored else "[dim]not set[/]"
        console.print(f"{name}: {status}")


@keys_group.command("path")
def keys_path() -> None:
    """Print the keys file location."""
    console.print(str(config.config_dir() / "keys.json"))
```

`src/recipe_manager/cli/config_cmd.py`:

```python
import dataclasses

import click

from recipe_manager import config
from recipe_manager.cli.main import cli, console

_FIELDS = {f.name: f.type for f in dataclasses.fields(config.Config)}


@cli.group("config")
def config_group() -> None:
    """Read and write configuration."""


@config_group.command("get")
@click.argument("key", type=click.Choice(sorted(_FIELDS)))
def config_get(key: str) -> None:
    console.print(str(getattr(config.load_config(), key)))


@config_group.command("set")
@click.argument("key", type=click.Choice(sorted(_FIELDS)))
@click.argument("value")
def config_set(key: str, value: str) -> None:
    cfg = config.load_config()
    current = getattr(cfg, key)
    setattr(cfg, key, int(value) if isinstance(current, int) else value)
    path = config.save_config(cfg)
    console.print(f"[green]✓[/] {key} = {value} ({path})")


@config_group.command("path")
def config_path() -> None:
    console.print(str(config.config_dir() / "config.toml"))
```

In `src/recipe_manager/cli/main.py`, replace the trailing comment with:

```python
from recipe_manager.cli import config_cmd, keys_cmd  # noqa: E402,F401  (registers commands)
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_cli_keys_config.py -v` → 4 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add recipes keys and recipes config commands"
```

---

### Task 5: Paprika exporter

**Files:**
- Create: `src/recipe_manager/export/__init__.py` (empty), `src/recipe_manager/export/paprika.py`
- Test: `tests/test_paprika_export.py`

**Interfaces:**
- Consumes: `models.Recipe`.
- Produces:
  - `paprika.to_paprika_dict(recipe: Recipe, photo_bytes: bytes | None = None) -> dict`
  - `paprika.prepare_photo(data: bytes) -> bytes` (RGB JPEG ≤2048px)
  - `paprika.download_photo(url: str, client: httpx.Client) -> bytes | None`
  - `paprika.build_archive(items: list[tuple[Recipe, bytes | None]], out_dir: Path) -> Path`
  - `paprika.open_in_paprika(path: Path) -> None`

- [ ] **Step 1: Write failing tests** — `tests/test_paprika_export.py`

```python
import gzip
import io
import json
import zipfile
from pathlib import Path

from PIL import Image

from recipe_manager.export.paprika import build_archive, prepare_photo, to_paprika_dict
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def _recipe() -> Recipe:
    return Recipe(
        title="Bunny Burger mit Beyond Meat",
        description="Ein Burger.",
        ingredients=[
            Ingredient(name="Karotten Buns", amount="2"),
            Ingredient(name="Olivenöl", amount="1 EL", pantry=True),
        ],
        steps=[Step(title="Vorbereitung", text="Ofen vorheizen."), Step(text="Braten.")],
        nutrition=Nutrition(per_portion={"Brennwert": "968 kcal"}, per_100g={"Fett": "7,8 g"}),
        servings="2",
        prep_time="30 Min.",
        total_time="40 Min.",
        categories=["HelloFresh", "Vegetarisch"],
        allergens=["Senf", "Soja"],
        tips=["Brötchen mit Margarine bestreichen."],
        source="HelloFresh",
        source_url="https://www.hellofresh.de/recipes/x-1",
        image_url="https://img.hellofresh.com/x.jpg",
        card_number="24",
    )


def test_to_paprika_dict_fields():
    d = to_paprika_dict(_recipe())
    assert d["name"] == "Bunny Burger mit Beyond Meat"
    assert d["uid"] == d["uid"].upper() and len(d["uid"]) == 36
    assert len(d["hash"]) == 64
    assert d["categories"] == ["HelloFresh", "Vegetarisch"]
    assert "Zutaten:" in d["ingredients"] and "Basiszutaten" in d["ingredients"]
    assert "2 Karotten Buns" in d["ingredients"]
    assert d["directions"].startswith("1. **Vorbereitung:** Ofen vorheizen.")
    assert "2. Braten." in d["directions"]
    assert "Pro Portion:" in d["nutritional_info"] and "Pro 100 g:" in d["nutritional_info"]
    assert "Allergene: Senf, Soja" in d["notes"]
    assert d["rating"] == 0 and d["photo_data"] is None
    assert d["source_url"] == "https://www.hellofresh.de/recipes/x-1"


def test_to_paprika_dict_embeds_photo():
    img = Image.new("RGB", (100, 80), "red")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    d = to_paprika_dict(_recipe(), photo_bytes=buf.getvalue())
    assert d["photo_data"] and d["photo"] and len(d["photo_hash"]) == 64


def test_prepare_photo_resizes_to_2048():
    big = Image.new("RGB", (3000, 1500), "blue")
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    out = Image.open(io.BytesIO(prepare_photo(buf.getvalue())))
    assert out.format == "JPEG"
    assert max(out.size) <= 2048


def test_build_archive_roundtrip(tmp_path: Path):
    path = build_archive([(_recipe(), None)], tmp_path)
    assert path.suffix == ".paprikarecipes" and path.exists()
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        assert names[0].endswith(".paprikarecipe")
        payload = json.loads(gzip.decompress(zf.read(names[0])))
    assert payload["name"] == "Bunny Burger mit Beyond Meat"
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_paprika_export.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/export/paprika.py`

```python
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

import httpx
from PIL import Image

from recipe_manager.errors import ExportError
from recipe_manager.models import Recipe

MAX_PHOTO_PX = 2048


def _ingredient_line(ing) -> str:
    return f"{ing.amount} {ing.name}".strip() if ing.amount else ing.name


def _ingredients_text(recipe: Recipe) -> str:
    main = [i for i in recipe.ingredients if not i.pantry]
    pantry = [i for i in recipe.ingredients if i.pantry]
    lines: list[str] = []
    if pantry:
        lines.append("Zutaten:")
    lines += [_ingredient_line(i) for i in main]
    if pantry:
        lines += ["", "Basiszutaten (aus Deiner Küche):"]
        lines += [_ingredient_line(i) for i in pantry]
    return "\n".join(lines)


def _directions_text(recipe: Recipe) -> str:
    parts = []
    for idx, step in enumerate(recipe.steps, 1):
        if step.title:
            parts.append(f"{idx}. **{step.title}:** {step.text}")
        else:
            parts.append(f"{idx}. {step.text}")
    return "\n\n".join(parts)


def _nutrition_text(recipe: Recipe) -> str:
    blocks = []
    if recipe.nutrition.per_portion:
        rows = "\n".join(f"{k}: {v}" for k, v in recipe.nutrition.per_portion.items())
        blocks.append(f"Pro Portion:\n{rows}")
    if recipe.nutrition.per_100g:
        rows = "\n".join(f"{k}: {v}" for k, v in recipe.nutrition.per_100g.items())
        blocks.append(f"Pro 100 g:\n{rows}")
    return "\n\n".join(blocks)


def _notes_text(recipe: Recipe) -> str:
    blocks = []
    if recipe.allergens:
        blocks.append("Allergene: " + ", ".join(recipe.allergens))
    if recipe.utensils:
        blocks.append("Utensilien: " + ", ".join(recipe.utensils))
    if recipe.tips:
        blocks.append("Tipps:\n" + "\n".join(f"- {t}" for t in recipe.tips))
    if recipe.card_number:
        blocks.append(f"HelloFresh Kartennummer: {recipe.card_number}")
    if recipe.notes:
        blocks.append(recipe.notes)
    blocks.append(f"Importiert mit recipe-manager am {datetime.now():%Y-%m-%d}.")
    return "\n\n".join(blocks)


def to_paprika_dict(recipe: Recipe, photo_bytes: bytes | None = None) -> dict:
    uid = str(uuid.uuid4()).upper()
    data = {
        "uid": uid,
        "name": recipe.title,
        "description": recipe.description,
        "ingredients": _ingredients_text(recipe),
        "directions": _directions_text(recipe),
        "notes": _notes_text(recipe),
        "nutritional_info": _nutrition_text(recipe),
        "servings": recipe.servings,
        "prep_time": recipe.prep_time,
        "cook_time": "",
        "total_time": recipe.total_time,
        "difficulty": recipe.difficulty,
        "categories": list(recipe.categories),
        "rating": 0,
        "source": recipe.source,
        "source_url": recipe.source_url,
        "image_url": recipe.image_url or None,
        "photo": None,
        "photo_data": None,
        "photo_hash": None,
        "photo_large": None,
        "photos": [],
        "created": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
    }
    if photo_bytes:
        data["photo"] = f"{uid}.jpg"
        data["photo_data"] = base64.b64encode(photo_bytes).decode("ascii")
        data["photo_hash"] = hashlib.sha256(photo_bytes).hexdigest()
    payload = {k: v for k, v in data.items() if k != "hash"}
    data["hash"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return data


def prepare_photo(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((MAX_PHOTO_PX, MAX_PHOTO_PX))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()


def download_photo(url: str, client: httpx.Client) -> bytes | None:
    try:
        resp = client.get(url)
        resp.raise_for_status()
        return prepare_photo(resp.content)
    except (httpx.HTTPError, OSError):
        return None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[/\\:*?"<>|]+', "-", name).strip() or "recipe"
    return cleaned[:120]


def build_archive(items: list[tuple[Recipe, bytes | None]], out_dir: Path) -> Path:
    if not items:
        raise ExportError("No recipes to export.")
    out_dir.mkdir(parents=True, exist_ok=True)
    if len(items) == 1:
        stem = _safe_filename(items[0][0].title)
    else:
        stem = f"recipes-{datetime.now():%Y%m%d-%H%M%S}"
    path = out_dir / f"{stem}.paprikarecipes"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
        for idx, (recipe, photo) in enumerate(items):
            blob = gzip.compress(
                json.dumps(to_paprika_dict(recipe, photo), ensure_ascii=False).encode()
            )
            entry = f"{_safe_filename(recipe.title) or f'recipe-{idx}'}.paprikarecipe"
            zf.writestr(entry, blob)
    return path


def open_in_paprika(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_paprika_export.py -v` → 4 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add .paprikarecipes exporter with photo embedding"
```

---

### Task 6: QR code source

**Files:**
- Create: `src/recipe_manager/sources/__init__.py` (empty), `src/recipe_manager/sources/qr.py`
- Test: `tests/test_qr.py`

**Interfaces:**
- Produces:
  - `qr.decode_qr(path: Path) -> str | None` — first http(s) URL found in barcodes, else None (also None when the file has no barcode or can't be opened).
  - `qr.resolve_recipe_url(url: str, client: httpx.Client) -> str | None` — follows redirects; returns final URL if it contains `/recipes/`, else None.
  - `qr.HEADERS` — browser UA + `Accept-Language: de-DE,de;q=0.9,en;q=0.5` dict (shared by later HF tasks via import from here or duplicated in `hellofresh_web`; canonical copy lives in `sources/hellofresh_web.py` after Task 7 — for this task define locally).

- [ ] **Step 1: Write failing tests** — `tests/test_qr.py`

```python
from pathlib import Path

import httpx
import qrcode

from recipe_manager.sources.qr import decode_qr, resolve_recipe_url


def _qr_image(tmp_path: Path, payload: str) -> Path:
    path = tmp_path / "qr.png"
    qrcode.make(payload).save(path)
    return path


def test_decode_qr_reads_url(tmp_path):
    path = _qr_image(tmp_path, "https://hf.li/abc123")
    assert decode_qr(path) == "https://hf.li/abc123"


def test_decode_qr_none_for_plain_image(tmp_path):
    from PIL import Image

    path = tmp_path / "plain.jpg"
    Image.new("RGB", (200, 200), "white").save(path)
    assert decode_qr(path) is None


def test_resolve_recipe_url_follows_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hf.li":
            return httpx.Response(
                302, headers={"location": "https://www.hellofresh.de/recipes/bunny-burger-1"}
            )
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    assert (
        resolve_recipe_url("https://hf.li/abc", client)
        == "https://www.hellofresh.de/recipes/bunny-burger-1"
    )


def test_resolve_recipe_url_rejects_non_recipe():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="home")),
        follow_redirects=True,
    )
    assert resolve_recipe_url("https://www.hellofresh.de/", client) is None
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_qr.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/sources/qr.py`

```python
from __future__ import annotations

from pathlib import Path

import httpx
import zxingcpp
from PIL import Image


def decode_qr(path: Path) -> str | None:
    try:
        image = Image.open(path)
    except OSError:
        return None
    for result in zxingcpp.read_barcodes(image):
        text = result.text or ""
        if text.startswith(("http://", "https://")):
            return text
    return None


def resolve_recipe_url(url: str, client: httpx.Client) -> str | None:
    try:
        resp = client.get(url)
    except httpx.HTTPError:
        return None
    final = str(resp.url)
    return final if "/recipes/" in final else None
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_qr.py -v` → 4 PASS.

- [ ] **Step 5: Sanity-check against the real example card** (informational, not a test):

Run: `uv run python -c "from pathlib import Path; from recipe_manager.sources.qr import decode_qr; print(decode_qr(Path('examples/hello_fresh_back.jpeg')))"`
Record the output in the commit message body (URL or None — photographed QRs may fail; the vision fallback covers that).

- [ ] **Step 6: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add QR decoding and redirect resolution for recipe cards"
```

---

### Task 7: Hello Fresh web source (fetch, parse, search)

**Files:**
- Create: `src/recipe_manager/sources/hellofresh_web.py`
- Create: `tests/fixtures/hf_recipe_page.html`, `tests/fixtures/hf_search_page.html`
- Test: `tests/test_hellofresh_web.py`

**Interfaces:**
- Consumes: `models.Recipe`, `errors.SourceNotFound`.
- Produces:
  - `hellofresh_web.HEADERS: dict[str, str]` (canonical UA/Accept-Language constants)
  - `hellofresh_web.new_client() -> httpx.Client` (HEADERS, follow_redirects=True, timeout=20)
  - `hellofresh_web.Candidate` dataclass: `title: str`, `url: str`
  - `hellofresh_web.fetch_recipe(url: str, client: httpx.Client, servings: int = 2) -> Recipe`
  - `hellofresh_web.search(query: str, client: httpx.Client) -> list[Candidate]`

- [ ] **Step 1: Create fixtures**

`tests/fixtures/hf_recipe_page.html`:

```html
<html><head><title>r</title></head><body>
<script id="__NEXT_DATA__" type="application/json">
{"props":{"pageProps":{"ssrPayload":{"recipe":{
  "id":"673b0209c06e75e7a7e48d7f",
  "name":"Hoppel hoppel: Bunny Burger mit Beyond Meat",
  "headline":"und Karotten-Bun, dazu Möhrchen-Sticks & Pommes",
  "description":"Ein Oster-Burger für die ganze Familie.",
  "slug":"beyond-carrot-burger",
  "websiteUrl":"https://www.hellofresh.de/recipes/beyond-carrot-burger-673b0209c06e75e7a7e48d7f",
  "prepTime":"PT30M","totalTime":"PT40M","difficulty":1,
  "imageLink":"https://img.hellofresh.com/hero.jpg",
  "tags":[{"name":"Vegetarisch"},{"name":"Family"}],
  "allergens":[{"name":"Senf"},{"name":"Soja"}],
  "utensils":[{"name":"Backblech"}],
  "nutrition":[{"name":"Brennwert","amount":968,"unit":"kcal"},{"name":"Fett","amount":51.2,"unit":"g"}],
  "ingredients":[
    {"id":"i1","name":"Ofenkartoffel","shipped":true},
    {"id":"i2","name":"Karotten Buns","shipped":true},
    {"id":"i3","name":"Olivenöl","shipped":false}],
  "yields":[
    {"yields":2,"ingredients":[{"id":"i1","amount":350,"unit":"g"},{"id":"i2","amount":2,"unit":""},{"id":"i3","amount":1,"unit":"Esslöffel"}]},
    {"yields":4,"ingredients":[{"id":"i1","amount":700,"unit":"g"},{"id":"i2","amount":4,"unit":""},{"id":"i3","amount":2,"unit":"Esslöffel"}]}],
  "steps":[
    {"index":2,"instructionsMarkdown":"<p>Kartoffeln in Spalten schneiden.</p>"},
    {"index":1,"instructionsMarkdown":"Heize den **Backofen** auf 220 °C vor."}]
}}}}}
</script></body></html>
```

`tests/fixtures/hf_search_page.html`:

```html
<html><body>
<script id="__NEXT_DATA__" type="application/json">
{"props":{"pageProps":{"results":{"items":[
  {"name":"Hoppel hoppel: Bunny Burger mit Beyond Meat","websiteUrl":"https://www.hellofresh.de/recipes/beyond-carrot-burger-673b0209c06e75e7a7e48d7f"},
  {"name":"Bunny Burger mit Rinderhack","websiteUrl":"https://www.hellofresh.de/recipes/bunny-burger-999"},
  {"name":"Unrelated","websiteUrl":"https://www.hellofresh.de/plans"}
]}}}}
</script></body></html>
```

- [ ] **Step 2: Write failing tests** — `tests/test_hellofresh_web.py`

```python
from pathlib import Path

import httpx
import pytest

from recipe_manager.errors import SourceNotFound
from recipe_manager.sources.hellofresh_web import fetch_recipe, search

FIXTURES = Path(__file__).parent / "fixtures"


def _client(html: str) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html)),
        follow_redirects=True,
    )


def test_fetch_recipe_parses_full_recipe():
    client = _client((FIXTURES / "hf_recipe_page.html").read_text())
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", client, servings=2)
    assert r.title.startswith("Hoppel hoppel: Bunny Burger")
    assert "Karotten-Bun" in r.title
    assert r.servings == "2"
    assert r.prep_time == "30 Min." and r.total_time == "40 Min."
    assert r.difficulty == "Einfach"
    names = [i.name for i in r.ingredients]
    assert "Ofenkartoffel" in names and "Olivenöl" in names
    kartoffel = next(i for i in r.ingredients if i.name == "Ofenkartoffel")
    assert kartoffel.amount == "350 g" and kartoffel.pantry is False
    oel = next(i for i in r.ingredients if i.name == "Olivenöl")
    assert oel.pantry is True
    # steps sorted by index, html stripped, markdown kept
    assert r.steps[0].text.startswith("Heize den **Backofen**")
    assert "<p>" not in r.steps[1].text
    assert r.nutrition.per_portion["Brennwert"] == "968 kcal"
    assert r.tags == ["Vegetarisch", "Family"]
    assert r.categories == ["HelloFresh", "Vegetarisch", "Family"]
    assert r.allergens == ["Senf", "Soja"]
    assert r.image_url == "https://img.hellofresh.com/hero.jpg"
    assert r.source == "HelloFresh"


def test_fetch_recipe_scales_to_4_servings():
    client = _client((FIXTURES / "hf_recipe_page.html").read_text())
    r = fetch_recipe("https://www.hellofresh.de/recipes/x-1", client, servings=4)
    kartoffel = next(i for i in r.ingredients if i.name == "Ofenkartoffel")
    assert kartoffel.amount == "700 g"
    assert r.servings == "4"


def test_fetch_recipe_raises_without_next_data():
    with pytest.raises(SourceNotFound):
        fetch_recipe("https://www.hellofresh.de/recipes/x-1", _client("<html></html>"))


def test_search_returns_recipe_candidates_only():
    client = _client((FIXTURES / "hf_search_page.html").read_text())
    results = search("bunny burger", client)
    assert [c.url for c in results] == [
        "https://www.hellofresh.de/recipes/beyond-carrot-burger-673b0209c06e75e7a7e48d7f",
        "https://www.hellofresh.de/recipes/bunny-burger-999",
    ]
    assert results[0].title.startswith("Hoppel hoppel")
```

- [ ] **Step 3: Run to verify failure** — `uv run pytest tests/test_hellofresh_web.py -v` → FAIL.

- [ ] **Step 4: Implement** — `src/recipe_manager/sources/hellofresh_web.py`

```python
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from recipe_manager.errors import SourceNotFound
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step

BASE = "https://www.hellofresh.de"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.5",
}
CDN = "https://img.hellofresh.com/c_fit,f_auto,fl_lossy,h_1100,q_auto,w_2600/hellofresh_s3{path}"
DIFFICULTY = {1: "Einfach", 2: "Mittel", 3: "Anspruchsvoll"}


@dataclass
class Candidate:
    title: str
    url: str


def new_client() -> httpx.Client:
    return httpx.Client(headers=HEADERS, follow_redirects=True, timeout=20)


def _next_data(html: str) -> dict:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', html, re.S
    )
    if not match:
        raise SourceNotFound("Page contains no __NEXT_DATA__ (layout change or bot challenge).")
    return json.loads(match.group(1))


def _duration(iso: str | None) -> str:
    if not iso:
        return ""
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", iso)
    if not match:
        return iso
    parts = []
    if match.group(1):
        parts.append(f"{int(match.group(1))} Std.")
    if match.group(2):
        parts.append(f"{int(match.group(2))} Min.")
    return " ".join(parts)


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def _format_amount(amount, unit: str) -> str | None:
    if amount is None:
        return unit or None
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    return f"{amount} {unit}".strip()


def _parse_recipe(raw: dict, servings: int) -> Recipe:
    title = " ".join(part for part in [raw.get("name"), raw.get("headline")] if part).strip()
    by_id = {i.get("id"): i for i in raw.get("ingredients") or []}
    yields = raw.get("yields") or []
    chosen = next((y for y in yields if y.get("yields") == servings), yields[0] if yields else None)
    ingredients: list[Ingredient] = []
    if chosen:
        for entry in chosen.get("ingredients") or []:
            info = by_id.get(entry.get("id")) or {}
            name = info.get("name") or str(entry.get("id"))
            ingredients.append(
                Ingredient(
                    name=name,
                    amount=_format_amount(entry.get("amount"), entry.get("unit") or ""),
                    pantry=not info.get("shipped", True),
                )
            )
    steps = [
        Step(text=_strip_html(s.get("instructionsMarkdown") or s.get("instructions") or ""))
        for s in sorted(raw.get("steps") or [], key=lambda s: s.get("index", 0))
    ]
    per_portion = {
        n["name"]: _format_amount(n.get("amount"), n.get("unit") or "") or ""
        for n in raw.get("nutrition") or []
        if n.get("name")
    }
    tags = [t["name"] for t in raw.get("tags") or [] if t.get("name")]
    image_url = raw.get("imageLink") or (
        CDN.format(path=raw["imagePath"]) if raw.get("imagePath") else ""
    )
    source_url = raw.get("websiteUrl") or (
        f"{BASE}/recipes/{raw['slug']}-{raw['id']}" if raw.get("slug") and raw.get("id") else ""
    )
    return Recipe(
        title=title or "Unbenanntes Rezept",
        description=raw.get("description") or "",
        ingredients=ingredients,
        steps=[s for s in steps if s.text],
        nutrition=Nutrition(per_portion=per_portion),
        servings=str(chosen.get("yields")) if chosen else str(servings),
        prep_time=_duration(raw.get("prepTime")),
        total_time=_duration(raw.get("totalTime")) or _duration(raw.get("prepTime")),
        difficulty=DIFFICULTY.get(raw.get("difficulty"), ""),
        categories=["HelloFresh", *tags],
        tags=tags,
        allergens=[a["name"] for a in raw.get("allergens") or [] if a.get("name")],
        utensils=[u.get("name") or u.get("type") for u in raw.get("utensils") or [] if u],
        source="HelloFresh",
        source_url=source_url,
        image_url=image_url,
    )


def fetch_recipe(url: str, client: httpx.Client, servings: int = 2) -> Recipe:
    resp = client.get(url, headers=HEADERS)
    resp.raise_for_status()
    data = _next_data(resp.text)
    raw = ((data.get("props") or {}).get("pageProps") or {}).get("ssrPayload") or {}
    recipe = raw.get("recipe")
    if not recipe:
        raise SourceNotFound(f"No recipe payload found at {url}.")
    return _parse_recipe(recipe, servings)


def _walk_candidates(node, found: dict[str, str]) -> None:
    if isinstance(node, dict):
        name, url = node.get("name"), node.get("websiteUrl") or node.get("url")
        if isinstance(name, str) and isinstance(url, str) and "/recipes/" in url:
            found.setdefault(url, name)
        for value in node.values():
            _walk_candidates(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_candidates(item, found)


def search(query: str, client: httpx.Client) -> list[Candidate]:
    resp = client.get(f"{BASE}/recipes/search", params={"q": query}, headers=HEADERS)
    resp.raise_for_status()
    found: dict[str, str] = {}
    _walk_candidates(_next_data(resp.text), found)
    return [Candidate(title=title, url=url) for url, title in found.items()][:10]
```

- [ ] **Step 5: Run tests** — `uv run pytest tests/test_hellofresh_web.py -v` → 4 PASS.

- [ ] **Step 6: Live smoke check** (informational; skip silently if offline):

Run: `uv run python -c "from recipe_manager.sources.hellofresh_web import *; c=new_client(); print(fetch_recipe('https://www.hellofresh.de/recipes/beyond-carrot-burger-673b0209c06e75e7a7e48d7f', c).title)"`
Expected: prints the Bunny Burger title. If the field names differ from the fixture assumptions (e.g. `imageLink`), adjust `_parse_recipe` AND the fixture to match reality, re-run tests.

- [ ] **Step 7: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add hellofresh.de public page source (fetch, parse, search)"
```

---

### Task 8: Card schema + vision extraction (OpenRouter)

**Files:**
- Create: `src/recipe_manager/extraction/__init__.py` (empty), `src/recipe_manager/extraction/card_schema.py`, `src/recipe_manager/extraction/vision.py`
- Test: `tests/test_vision.py`

**Interfaces:**
- Consumes: `errors.ExtractionError`.
- Produces:
  - `card_schema.CardIngredient(name, amount_2p=None, amount_3p=None, amount_4p=None, pantry=False)`
  - `card_schema.CardStep(title=None, text)`
  - `card_schema.CardExtraction(title=None, subtitle=None, tags=[], total_time=None, kcal_per_portion=None, card_number=None, ingredients=[], nutrition_per_portion={}, nutrition_per_100g={}, allergens=[], steps=[], tips=[])`
  - `vision.extract_card(image_paths: list[Path], api_key: str, model: str, client: httpx.Client | None = None) -> CardExtraction`
  - `vision.OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"`

- [ ] **Step 1: Write failing tests** — `tests/test_vision.py`

```python
import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from recipe_manager.errors import ExtractionError
from recipe_manager.extraction.vision import extract_card

GOOD = json.dumps(
    {
        "title": "Bunny Burger",
        "subtitle": "mit Beyond Meat",
        "tags": ["Vegetarisch"],
        "total_time": "30 – 40 Minuten",
        "kcal_per_portion": "968 kcal",
        "card_number": "24",
        "ingredients": [
            {"name": "Karotten Buns", "amount_2p": "2", "amount_4p": "4", "pantry": False}
        ],
        "steps": [{"title": "Kleine Vorbereitung", "text": "Ofen vorheizen."}],
        "allergens": ["Senf"],
        "tips": [],
        "nutrition_per_portion": {"Brennwert": "968 kcal"},
        "nutrition_per_100g": {},
    }
)


def _image(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    Image.new("RGB", (2500, 1800), "white").save(path, format="JPEG")
    return path


def _completion(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_extract_card_happy_path(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_completion(GOOD))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    card = extract_card(
        [_image(tmp_path, "front.jpg"), _image(tmp_path, "back.jpg")],
        api_key="sk-or-test",
        model="google/gemini-3-flash-preview",
        client=client,
    )
    assert card.title == "Bunny Burger" and card.card_number == "24"
    body = json.loads(requests[0].content)
    assert body["model"] == "google/gemini-3-flash-preview"
    assert requests[0].headers["authorization"] == "Bearer sk-or-test"
    images = [p for p in body["messages"][0]["content"] if p["type"] == "image_url"]
    assert len(images) == 2
    assert images[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert body["response_format"]["type"] == "json_schema"


def test_extract_card_retries_once_on_invalid_json(tmp_path):
    responses = [_completion("not json at all"), _completion(GOOD)]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=responses.pop(0))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    card = extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)
    assert card.title == "Bunny Burger"
    assert responses == []


def test_extract_card_fails_after_retry(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion("nope")))
    )
    with pytest.raises(ExtractionError):
        extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)


def test_images_are_downscaled(tmp_path):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion(GOOD))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    extract_card([_image(tmp_path, "big.jpg")], "k", "m", client=client)
    import base64

    part = next(p for p in captured["body"]["messages"][0]["content"] if p["type"] == "image_url")
    raw = base64.b64decode(part["image_url"]["url"].split(",", 1)[1])
    img = Image.open(io.BytesIO(raw))
    assert max(img.size) <= 2000
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_vision.py -v` → FAIL.

- [ ] **Step 3: Implement**

`src/recipe_manager/extraction/card_schema.py`:

```python
from __future__ import annotations

from pydantic import BaseModel, Field


class CardIngredient(BaseModel):
    name: str
    amount_2p: str | None = None
    amount_3p: str | None = None
    amount_4p: str | None = None
    pantry: bool = False


class CardStep(BaseModel):
    title: str | None = None
    text: str


class CardExtraction(BaseModel):
    """Everything readable from a photographed HelloFresh card. All fields optional."""

    title: str | None = None
    subtitle: str | None = None
    tags: list[str] = Field(default_factory=list)
    total_time: str | None = None
    kcal_per_portion: str | None = None
    card_number: str | None = None
    ingredients: list[CardIngredient] = Field(default_factory=list)
    nutrition_per_portion: dict[str, str] = Field(default_factory=dict)
    nutrition_per_100g: dict[str, str] = Field(default_factory=dict)
    allergens: list[str] = Field(default_factory=list)
    steps: list[CardStep] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
```

`src/recipe_manager/extraction/vision.py`:

```python
from __future__ import annotations

import base64
import io
from pathlib import Path

import httpx
from PIL import Image
from pydantic import ValidationError

from recipe_manager.errors import ExtractionError
from recipe_manager.extraction.card_schema import CardExtraction

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_UPLOAD_PX = 2000

PROMPT = (
    "These photos show the front and back of a HelloFresh Germany printed recipe card. "
    "Extract the complete recipe into the given JSON schema. Keep all text in German "
    "exactly as printed (including units like 'EL', 'TL', 'g'). For ingredients, read the "
    "2-4 person table into amount_2p/amount_3p/amount_4p including units. Mark "
    "'Basiszutaten aus Deiner Küche' items with pantry=true. Include every numbered "
    "cooking step; put the step heading into title. Use null for anything not readable."
)


def _encode_image(path: Path) -> str:
    img = Image.open(path).convert("RGB")
    img.thumbnail((MAX_UPLOAD_PX, MAX_UPLOAD_PX))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def extract_card(
    image_paths: list[Path],
    api_key: str,
    model: str,
    client: httpx.Client | None = None,
) -> CardExtraction:
    client = client or httpx.Client(timeout=90)
    content: list[dict] = [{"type": "text", "text": PROMPT}]
    for path in image_paths:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{_encode_image(path)}"},
            }
        )
    body = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "card_extraction",
                "strict": True,
                "schema": CardExtraction.model_json_schema(),
            },
        },
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            resp = client.post(OPENROUTER_URL, headers=headers, json=body)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ExtractionError(f"OpenRouter request failed: {exc}") from exc
        raw = resp.json()["choices"][0]["message"]["content"]
        try:
            return CardExtraction.model_validate_json(raw)
        except ValidationError as exc:
            last_error = exc
            body["messages"] = body["messages"] + [
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": f"That was not valid for the schema: {exc}. "
                    "Return only corrected JSON.",
                },
            ]
    raise ExtractionError(f"Model returned invalid JSON twice: {last_error}")
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_vision.py -v` → 4 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add vision extraction of card photos via OpenRouter JSON schema"
```

---

### Task 9: Merge policy

**Files:**
- Create: `src/recipe_manager/merge.py`
- Test: `tests/test_merge.py`

**Interfaces:**
- Consumes: `models.Recipe`, `card_schema.CardExtraction`.
- Produces:
  - `merge.card_to_recipe(card: CardExtraction, servings: int) -> Recipe`
  - `merge.merge_recipes(online: Recipe | None, card: Recipe | None) -> Recipe | None` — online wins field-by-field; empty/falsy online fields filled from card; returns whichever exists if the other is None.

- [ ] **Step 1: Write failing tests** — `tests/test_merge.py`

```python
from recipe_manager.extraction.card_schema import CardExtraction, CardIngredient, CardStep
from recipe_manager.merge import card_to_recipe, merge_recipes
from recipe_manager.models import Recipe


def _card() -> CardExtraction:
    return CardExtraction(
        title="Bunny Burger",
        subtitle="mit Beyond Meat",
        tags=["Vegetarisch", "Family"],
        total_time="30 – 40 Minuten",
        card_number="24",
        ingredients=[
            CardIngredient(name="Karotten Buns", amount_2p="2", amount_4p="4"),
            CardIngredient(name="Olivenöl", amount_2p="1 EL", pantry=True),
        ],
        steps=[CardStep(title="Vorbereitung", text="Ofen vorheizen.")],
        allergens=["Senf"],
        nutrition_per_portion={"Brennwert": "968 kcal"},
        tips=["Mit Margarine bestreichen."],
    )


def test_card_to_recipe_picks_serving_amount():
    r2 = card_to_recipe(_card(), servings=2)
    assert r2.title == "Bunny Burger mit Beyond Meat"
    assert next(i for i in r2.ingredients if i.name == "Karotten Buns").amount == "2"
    r4 = card_to_recipe(_card(), servings=4)
    assert next(i for i in r4.ingredients if i.name == "Karotten Buns").amount == "4"
    # 4P amount missing for pantry item -> falls back to 2P
    assert next(i for i in r4.ingredients if i.name == "Olivenöl").amount == "1 EL"
    assert r2.categories == ["HelloFresh", "Vegetarisch", "Family"]
    assert r2.card_number == "24"
    assert r2.steps[0].title == "Vorbereitung"


def test_merge_online_wins_card_fills_gaps():
    online = Recipe(
        title="Online Title", description="", tips=[], card_number=None, total_time="40 Min."
    )
    card = card_to_recipe(_card(), servings=2)
    merged = merge_recipes(online, card)
    assert merged.title == "Online Title"  # online wins
    assert merged.total_time == "40 Min."  # online wins
    assert merged.card_number == "24"  # card fills gap
    assert merged.tips == ["Mit Margarine bestreichen."]  # card fills gap


def test_merge_handles_missing_sides():
    card = card_to_recipe(_card(), servings=2)
    assert merge_recipes(None, card) is card
    online = Recipe(title="X")
    assert merge_recipes(online, None) is online
    assert merge_recipes(None, None) is None
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_merge.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/merge.py`

```python
from __future__ import annotations

from recipe_manager.extraction.card_schema import CardExtraction
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def _amount_for(ing, servings: int) -> str | None:
    by_servings = {2: ing.amount_2p, 3: ing.amount_3p, 4: ing.amount_4p}
    return by_servings.get(servings) or ing.amount_2p


def card_to_recipe(card: CardExtraction, servings: int) -> Recipe:
    title = " ".join(part for part in [card.title, card.subtitle] if part).strip()
    return Recipe(
        title=title or "Unbenanntes Rezept",
        ingredients=[
            Ingredient(name=i.name, amount=_amount_for(i, servings), pantry=i.pantry)
            for i in card.ingredients
        ],
        steps=[Step(title=s.title, text=s.text) for s in card.steps],
        nutrition=Nutrition(
            per_portion=card.nutrition_per_portion, per_100g=card.nutrition_per_100g
        ),
        servings=str(servings),
        total_time=card.total_time or "",
        categories=["HelloFresh", *card.tags],
        tags=card.tags,
        allergens=card.allergens,
        tips=card.tips,
        source="HelloFresh",
        card_number=card.card_number,
    )


def _empty(value) -> bool:
    if isinstance(value, Nutrition):
        return not value.per_portion and not value.per_100g
    return value in (None, "", [], {})


def merge_recipes(online: Recipe | None, card: Recipe | None) -> Recipe | None:
    if online is None:
        return card
    if card is None:
        return online
    merged = online.model_copy(deep=True)
    for field in Recipe.model_fields:
        if _empty(getattr(merged, field)) and not _empty(getattr(card, field)):
            setattr(merged, field, getattr(card, field))
    if _empty(online.nutrition.per_100g) and not _empty(card.nutrition.per_100g):
        merged.nutrition.per_100g = card.nutrition.per_100g
    return merged
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_merge.py -v` → 3 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add card-to-recipe conversion and online-first merge policy"
```

---

### Task 10: Rich UI (preview, confirm/edit, candidate picker)

**Files:**
- Create: `src/recipe_manager/ui.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: `models.Recipe`, `sources.hellofresh_web.Candidate`, `cli.main.console`.
- Produces:
  - `ui.preview(recipe: Recipe) -> None` — rich panel + tables on the shared console.
  - `ui.confirm(recipe: Recipe, assume_yes: bool = False) -> Recipe | None` — returns (possibly edited) recipe to import, or None to skip.
  - `ui.pick_candidate(candidates: list[Candidate]) -> Candidate | None` — numbered table, prompt for index, 0 cancels.

- [ ] **Step 1: Write failing tests** — `tests/test_ui.py`

```python
from unittest.mock import patch

from recipe_manager.models import Ingredient, Recipe, Step
from recipe_manager.sources.hellofresh_web import Candidate
from recipe_manager.ui import confirm, pick_candidate, preview


def _recipe() -> Recipe:
    return Recipe(
        title="Bunny Burger",
        ingredients=[Ingredient(name="Buns", amount="2")],
        steps=[Step(text="Ofen vorheizen.")],
        servings="2",
        total_time="40 Min.",
        source_url="https://www.hellofresh.de/recipes/x",
    )


def test_preview_renders(capsys):
    preview(_recipe())
    out = capsys.readouterr().out
    assert "Bunny Burger" in out and "Buns" in out


def test_confirm_assume_yes_returns_recipe():
    r = _recipe()
    assert confirm(r, assume_yes=True) is r


def test_confirm_skip():
    with patch("click.prompt", return_value="s"):
        assert confirm(_recipe()) is None


def test_confirm_edit_title_then_accept():
    answers = iter(["e", "title", "Neuer Titel", "y"])
    with patch("click.prompt", side_effect=lambda *a, **k: next(answers)):
        result = confirm(_recipe())
    assert result is not None and result.title == "Neuer Titel"


def test_pick_candidate():
    cands = [Candidate("A", "http://a"), Candidate("B", "http://b")]
    with patch("click.prompt", return_value=2):
        assert pick_candidate(cands) is cands[1]
    with patch("click.prompt", return_value=0):
        assert pick_candidate(cands) is None
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_ui.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/ui.py`

```python
from __future__ import annotations

import click
from rich.panel import Panel
from rich.table import Table

from recipe_manager.cli.main import console
from recipe_manager.models import Recipe
from recipe_manager.sources.hellofresh_web import Candidate

EDITABLE_FIELDS = [
    "title",
    "description",
    "servings",
    "prep_time",
    "total_time",
    "difficulty",
    "source",
    "source_url",
    "notes",
]


def preview(recipe: Recipe) -> None:
    meta = " · ".join(
        part
        for part in [
            f"{recipe.servings} Portionen" if recipe.servings else "",
            recipe.total_time,
            recipe.difficulty,
            ", ".join(recipe.tags),
        ]
        if part
    )
    console.print(Panel(f"[bold]{recipe.title}[/]\n[dim]{meta}[/]", expand=False))
    if recipe.description:
        console.print(recipe.description, style="italic")
    table = Table(title="Zutaten", show_header=False, box=None, padding=(0, 1))
    for ing in recipe.ingredients:
        label = f"[dim](Basis)[/] {ing.name}" if ing.pantry else ing.name
        table.add_row(ing.amount or "", label)
    console.print(table)
    for idx, step in enumerate(recipe.steps, 1):
        title = f"[bold]{step.title}:[/] " if step.title else ""
        console.print(f"  {idx}. {title}{step.text}")
    footer = " · ".join(
        part
        for part in [
            recipe.source_url,
            "Foto ✓" if recipe.image_url else "kein Foto",
            f"Karte #{recipe.card_number}" if recipe.card_number else "",
        ]
        if part
    )
    console.print(f"[dim]{footer}[/]")


def _edit(recipe: Recipe) -> Recipe:
    console.print("Editierbare Felder: " + ", ".join(EDITABLE_FIELDS))
    field = click.prompt("Feld", type=click.Choice(EDITABLE_FIELDS))
    current = getattr(recipe, field)
    value = click.prompt(f"Neuer Wert für {field}", default=current or "")
    return recipe.model_copy(update={field: value})


def confirm(recipe: Recipe, assume_yes: bool = False) -> Recipe | None:
    preview(recipe)
    if assume_yes:
        return recipe
    while True:
        choice = click.prompt("Importieren? [y]es / [e]dit / [s]kip", default="y")
        choice = str(choice).strip().lower()
        if choice in ("y", "yes", ""):
            return recipe
        if choice in ("s", "skip", "n", "no"):
            return None
        if choice in ("e", "edit"):
            recipe = _edit(recipe)
            preview(recipe)


def pick_candidate(candidates: list[Candidate]) -> Candidate | None:
    table = Table(title="Mehrere Treffer auf hellofresh.de")
    table.add_column("#", justify="right")
    table.add_column("Rezept")
    table.add_column("URL", style="dim")
    for idx, cand in enumerate(candidates, 1):
        table.add_row(str(idx), cand.title, cand.url)
    console.print(table)
    choice = click.prompt("Nummer wählen (0 = abbrechen)", type=int, default=1)
    if choice < 1 or choice > len(candidates):
        return None
    return candidates[choice - 1]
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_ui.py -v` → 5 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add rich preview, confirm/edit loop, and candidate picker"
```

---

### Task 11: Generic URL scraper source + importer

**Files:**
- Create: `src/recipe_manager/sources/scraper.py`, `src/recipe_manager/importers/__init__.py` (empty), `src/recipe_manager/importers/url.py`
- Test: `tests/test_url_importer.py`

**Interfaces:**
- Consumes: `models.Recipe`, `models.ImportOutcome`, `registry.register`, `errors.SourceNotFound`.
- Produces:
  - `scraper.scrape_url(url: str, client: httpx.Client) -> Recipe`
  - `importers.url.UrlImporter` with `name = "url"`, `__init__(self, client: httpx.Client | None = None)`, `run(self, urls: list[str]) -> list[ImportOutcome]`

- [ ] **Step 1: Write failing tests** — `tests/test_url_importer.py`

```python
import httpx

from recipe_manager.importers.url import UrlImporter
from recipe_manager.registry import IMPORTER_REGISTRY

PAGE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Recipe",
 "name":"Spaghetti Carbonara",
 "description":"Klassiker.",
 "recipeIngredient":["200 g Spaghetti","2 Eier"],
 "recipeInstructions":[{"@type":"HowToStep","text":"Nudeln kochen."},
                       {"@type":"HowToStep","text":"Mischen."}],
 "recipeYield":"2",
 "totalTime":"PT25M",
 "image":"https://example.org/img.jpg"}
</script></head><body>x</body></html>
"""


def _client() -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=PAGE)),
        follow_redirects=True,
    )


def test_url_importer_registered():
    assert IMPORTER_REGISTRY["url"] is UrlImporter


def test_run_scrapes_recipe():
    outcomes = UrlImporter(client=_client()).run(["https://example.org/rezept"])
    assert len(outcomes) == 1 and outcomes[0].error is None
    recipe = outcomes[0].recipe
    assert recipe.title == "Spaghetti Carbonara"
    assert [i.name for i in recipe.ingredients] == ["200 g Spaghetti", "2 Eier"]
    assert len(recipe.steps) == 2
    assert recipe.source_url == "https://example.org/rezept"
    assert recipe.image_url == "https://example.org/img.jpg"


def test_run_isolates_failures():
    def handler(request: httpx.Request) -> httpx.Response:
        if "bad" in str(request.url):
            return httpx.Response(500)
        return httpx.Response(200, text=PAGE)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    outcomes = UrlImporter(client=client).run(["https://example.org/bad", "https://example.org/ok"])
    assert outcomes[0].error is not None
    assert outcomes[1].recipe is not None
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_url_importer.py -v` → FAIL.

- [ ] **Step 3: Implement**

`src/recipe_manager/sources/scraper.py`:

```python
from __future__ import annotations

from urllib.parse import urlparse

import httpx
from recipe_scrapers import scrape_html

from recipe_manager.errors import SourceNotFound
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step

GENERIC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}


def _try(fn, default=None):
    try:
        value = fn()
        return value if value is not None else default
    except Exception:  # recipe-scrapers raises many exception types per missing field
        return default


def scrape_url(url: str, client: httpx.Client) -> Recipe:
    resp = client.get(url, headers=GENERIC_HEADERS)
    resp.raise_for_status()
    try:
        scraped = scrape_html(resp.text, org_url=url)
    except Exception as exc:
        raise SourceNotFound(f"No recipe found at {url}: {exc}") from exc
    title = _try(scraped.title)
    if not title:
        raise SourceNotFound(f"No recipe title found at {url}.")
    instructions = _try(scraped.instructions, default="") or ""
    steps = [Step(text=line.strip()) for line in instructions.split("\n") if line.strip()]
    total_minutes = _try(scraped.total_time)
    nutrients = _try(scraped.nutrients, default={}) or {}
    site = _try(scraped.site_name) or urlparse(url).netloc
    return Recipe(
        title=title,
        description=_try(scraped.description, default="") or "",
        ingredients=[Ingredient(name=i) for i in (_try(scraped.ingredients, default=[]) or [])],
        steps=steps,
        nutrition=Nutrition(per_portion={k: str(v) for k, v in nutrients.items()}),
        servings=str(_try(scraped.yields, default="") or ""),
        total_time=f"{total_minutes} Min." if total_minutes else "",
        categories=[site] if site else [],
        source=site,
        source_url=url,
        image_url=_try(scraped.image, default="") or "",
    )
```

`src/recipe_manager/importers/url.py`:

```python
from __future__ import annotations

import httpx

from recipe_manager.errors import RecipeManagerError
from recipe_manager.models import ImportOutcome
from recipe_manager.registry import register
from recipe_manager.sources.scraper import scrape_url


@register
class UrlImporter:
    name = "url"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(follow_redirects=True, timeout=20)

    def run(self, urls: list[str]) -> list[ImportOutcome]:
        outcomes = []
        for url in urls:
            try:
                outcomes.append(ImportOutcome(url, recipe=scrape_url(url, self.client)))
            except (RecipeManagerError, httpx.HTTPError) as exc:
                outcomes.append(ImportOutcome(url, error=str(exc)))
        return outcomes
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_url_importer.py -v` → 3 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add generic URL importer via recipe-scrapers"
```

---

### Task 12: Hello Fresh importer orchestrator

**Files:**
- Create: `src/recipe_manager/importers/hellofresh.py`
- Test: `tests/test_hellofresh_importer.py`

**Interfaces:**
- Consumes: `config.Config`, `qr.decode_qr/resolve_recipe_url`, `hellofresh_web.fetch_recipe/search/new_client/Candidate`, `vision.extract_card`, `merge.card_to_recipe/merge_recipes`, `models.ImportOutcome`, `registry.register`, `errors.*`, `config.get_key`.
- Produces:
  - `importers.hellofresh.HelloFreshImporter` with `name = "hellofresh"`,
    `__init__(self, config: Config, client: httpx.Client | None = None, extract=None, choose=None)`
    (`extract(images: list[Path]) -> CardExtraction`; `choose(candidates) -> Candidate | None`, defaults to first candidate),
    `run(self, images: list[Path], *, title: str | None = None, url: str | None = None, servings: int = 2, offline: bool = False) -> list[ImportOutcome]`

Pipeline rules (from spec): explicit `--url` wins; else QR-decode every image (skip when offline) — each **distinct** resolved recipe URL becomes one online recipe with no LLM call; images without QR are grouped as ONE card and go through extraction → title search → fetch → merge; `--title` without images searches directly; offline/not-found → card-only recipe; per-card failures isolated into `ImportOutcome.error`.

- [ ] **Step 1: Write failing tests** — `tests/test_hellofresh_importer.py`

```python
from pathlib import Path
from unittest.mock import patch

import pytest

from recipe_manager.config import Config
from recipe_manager.errors import SourceNotFound
from recipe_manager.extraction.card_schema import CardExtraction
from recipe_manager.importers.hellofresh import HelloFreshImporter
from recipe_manager.models import Recipe
from recipe_manager.registry import IMPORTER_REGISTRY
from recipe_manager.sources.hellofresh_web import Candidate

ONLINE = Recipe(title="Online Bunny Burger", source_url="https://www.hellofresh.de/recipes/b-1")


@pytest.fixture
def importer():
    return HelloFreshImporter(Config(), client=object(), extract=None, choose=None)


def test_registered():
    assert IMPORTER_REGISTRY["hellofresh"] is HelloFreshImporter


def test_explicit_url_short_circuits(importer):
    with patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE) as f:
        outcomes = importer.run([], url="https://www.hellofresh.de/recipes/b-1")
    assert outcomes[0].recipe is ONLINE
    f.assert_called_once()


def test_qr_path_no_extraction(importer):
    images = [Path("front.jpg"), Path("back.jpg")]
    with (
        patch(
            "recipe_manager.importers.hellofresh.decode_qr",
            side_effect=[None, "https://hf.li/x"],
        ),
        patch(
            "recipe_manager.importers.hellofresh.resolve_recipe_url",
            return_value="https://www.hellofresh.de/recipes/b-1",
        ),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
        patch("recipe_manager.importers.hellofresh.search") as searched,
    ):
        outcomes = importer.run(images, servings=2)
    assert len(outcomes) == 1 and outcomes[0].recipe is ONLINE
    searched.assert_not_called()


def test_no_qr_falls_back_to_extraction_and_search():
    card = CardExtraction(title="Bunny Burger", subtitle="mit Beyond Meat")
    calls = {}

    def fake_extract(images):
        calls["extracted"] = list(images)
        return card

    imp = HelloFreshImporter(Config(), client=object(), extract=fake_extract)
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value=None),
        patch(
            "recipe_manager.importers.hellofresh.search",
            return_value=[Candidate("Bunny", "https://www.hellofresh.de/recipes/b-1")],
        ),
        patch("recipe_manager.importers.hellofresh.fetch_recipe", return_value=ONLINE),
    ):
        outcomes = imp.run([Path("f.jpg")])
    assert calls["extracted"] == [Path("f.jpg")]
    assert outcomes[0].recipe.title == "Online Bunny Burger"


def test_offline_uses_card_only():
    card = CardExtraction(title="Bunny Burger")
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: card)
    outcomes = imp.run([Path("f.jpg")], offline=True)
    assert outcomes[0].recipe.title == "Bunny Burger"
    assert outcomes[0].error is None


def test_title_only_search_not_found_is_error():
    imp = HelloFreshImporter(Config(), client=object(), extract=lambda images: None)
    with patch("recipe_manager.importers.hellofresh.search", return_value=[]):
        outcomes = imp.run([], title="Unbekanntes Rezept")
    assert outcomes[0].error is not None


def test_fetch_failure_isolated(importer):
    with (
        patch("recipe_manager.importers.hellofresh.decode_qr", return_value="https://hf.li/x"),
        patch(
            "recipe_manager.importers.hellofresh.resolve_recipe_url",
            return_value="https://www.hellofresh.de/recipes/b-1",
        ),
        patch(
            "recipe_manager.importers.hellofresh.fetch_recipe",
            side_effect=SourceNotFound("boom"),
        ),
    ):
        outcomes = importer.run([Path("back.jpg")])
    assert outcomes[0].error == "boom"
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_hellofresh_importer.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/importers/hellofresh.py`

```python
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

from recipe_manager.config import Config, get_key
from recipe_manager.errors import ExtractionError, RecipeManagerError, SourceNotFound
from recipe_manager.extraction.card_schema import CardExtraction
from recipe_manager.extraction.vision import extract_card
from recipe_manager.merge import card_to_recipe, merge_recipes
from recipe_manager.models import ImportOutcome
from recipe_manager.registry import register
from recipe_manager.sources.hellofresh_web import (
    Candidate,
    fetch_recipe,
    new_client,
    search,
)
from recipe_manager.sources.qr import decode_qr, resolve_recipe_url


@register
class HelloFreshImporter:
    name = "hellofresh"

    def __init__(
        self,
        config: Config,
        client: httpx.Client | None = None,
        extract: Callable[[list[Path]], CardExtraction] | None = None,
        choose: Callable[[list[Candidate]], Candidate | None] | None = None,
    ):
        self.config = config
        self.client = client or new_client()
        self.extract = extract or self._default_extract
        self.choose = choose or (lambda candidates: candidates[0])

    def _default_extract(self, images: list[Path]) -> CardExtraction:
        api_key = get_key("openrouter")
        if not api_key:
            raise ExtractionError(
                "No OpenRouter API key configured. Run: recipes keys set openrouter"
            )
        return extract_card(images, api_key=api_key, model=self.config.vision_model)

    def run(
        self,
        images: list[Path],
        *,
        title: str | None = None,
        url: str | None = None,
        servings: int = 2,
        offline: bool = False,
    ) -> list[ImportOutcome]:
        if url:
            return [self._fetch_outcome(url, servings)]
        outcomes: list[ImportOutcome] = []
        qr_urls: list[str] = []
        matched_images: set[Path] = set()
        if not offline:
            for image in images:
                raw = decode_qr(image)
                if not raw:
                    continue
                resolved = resolve_recipe_url(raw, self.client)
                if resolved:
                    matched_images.add(image)
                    if resolved not in qr_urls:
                        qr_urls.append(resolved)
        for recipe_url in qr_urls:
            outcomes.append(self._fetch_outcome(recipe_url, servings))
        remaining = [i for i in images if i not in matched_images]
        if not qr_urls and (remaining or title):
            outcomes.append(self._extract_outcome(remaining, title, servings, offline))
        return outcomes

    def _fetch_outcome(self, url: str, servings: int) -> ImportOutcome:
        try:
            return ImportOutcome(url, recipe=fetch_recipe(url, self.client, servings))
        except (RecipeManagerError, httpx.HTTPError) as exc:
            return ImportOutcome(url, error=str(exc))

    def _extract_outcome(
        self, images: list[Path], title: str | None, servings: int, offline: bool
    ) -> ImportOutcome:
        ref = title or ", ".join(p.name for p in images)
        try:
            card = self.extract(images) if images else None
            if not title and card:
                title = " ".join(p for p in [card.title, card.subtitle] if p).strip() or None
            online = None
            if title and not offline:
                candidates = search(title, self.client)
                if candidates:
                    picked = self.choose(candidates) if len(candidates) > 1 else candidates[0]
                    if picked:
                        online = fetch_recipe(picked.url, self.client, servings)
            card_recipe = card_to_recipe(card, servings) if card else None
            recipe = merge_recipes(online, card_recipe)
            if recipe is None:
                raise SourceNotFound(f"Rezept nicht gefunden: {ref}")
            return ImportOutcome(ref, recipe=recipe)
        except (RecipeManagerError, httpx.HTTPError) as exc:
            return ImportOutcome(ref, error=str(exc))
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_hellofresh_importer.py -v` → 7 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add HelloFresh importer orchestrating QR, extraction, search, merge"
```

---

### Task 13: `recipes import` commands

**Files:**
- Create: `src/recipe_manager/cli/import_cmd.py`
- Modify: `src/recipe_manager/cli/main.py` (register module)
- Test: `tests/test_cli_import.py`

**Interfaces:**
- Consumes: `HelloFreshImporter`, `UrlImporter`, `ui.confirm/pick_candidate`, `paprika.build_archive/download_photo/open_in_paprika`, `config.load_config`, `handle_errors`.
- Produces: `recipes import hellofresh` and `recipes import url` commands per spec flags.

- [ ] **Step 1: Write failing tests** — `tests/test_cli_import.py`

```python
from unittest.mock import patch

from click.testing import CliRunner

from recipe_manager.cli.main import cli
from recipe_manager.models import ImportOutcome, Recipe

RECIPE = Recipe(title="Bunny Burger", servings="2")


def _run(args, outcomes, tmp_path, monkeypatch, input=None):
    monkeypatch.setenv("RECIPE_MANAGER_CONFIG", str(tmp_path / "cfg"))
    with (
        patch("recipe_manager.cli.import_cmd.HelloFreshImporter") as hf_cls,
        patch("recipe_manager.cli.import_cmd.UrlImporter") as url_cls,
        patch("recipe_manager.cli.import_cmd.open_in_paprika") as opener,
    ):
        hf_cls.return_value.run.return_value = outcomes
        url_cls.return_value.run.return_value = outcomes
        result = CliRunner().invoke(cli, args, input=input)
    return result, opener


def test_import_hellofresh_writes_archive_and_opens(tmp_path, monkeypatch):
    out = tmp_path / "out"
    result, opener = _run(
        ["import", "hellofresh", "--title", "Bunny", "--yes", "--output", str(out)],
        [ImportOutcome("Bunny", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0, result.output
    files = list(out.glob("*.paprikarecipes"))
    assert len(files) == 1
    opener.assert_called_once()


def test_import_no_open_flag(tmp_path, monkeypatch):
    result, opener = _run(
        [
            "import",
            "hellofresh",
            "--title",
            "B",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("B", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0
    opener.assert_not_called()


def test_import_requires_input(tmp_path, monkeypatch):
    result, _ = _run(["import", "hellofresh"], [], tmp_path, monkeypatch)
    assert result.exit_code != 0
    assert "IMAGES" in result.output or "--title" in result.output


def test_failed_outcome_sets_exit_code(tmp_path, monkeypatch):
    result, _ = _run(
        [
            "import",
            "hellofresh",
            "--title",
            "X",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("X", error="nicht gefunden")],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 1
    assert "nicht gefunden" in result.output


def test_import_url_command(tmp_path, monkeypatch):
    result, _ = _run(
        [
            "import",
            "url",
            "https://example.org/r",
            "--yes",
            "--no-open",
            "--output",
            str(tmp_path / "o"),
        ],
        [ImportOutcome("https://example.org/r", recipe=RECIPE)],
        tmp_path,
        monkeypatch,
    )
    assert result.exit_code == 0
    assert list((tmp_path / "o").glob("*.paprikarecipes"))
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_cli_import.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/cli/import_cmd.py`

```python
from __future__ import annotations

from pathlib import Path

import click
import httpx

from recipe_manager import ui
from recipe_manager.cli.main import cli, console, handle_errors
from recipe_manager.config import Config, load_config
from recipe_manager.export.paprika import build_archive, download_photo, open_in_paprika
from recipe_manager.importers.hellofresh import HelloFreshImporter
from recipe_manager.importers.url import UrlImporter
from recipe_manager.models import ImportOutcome


@cli.group("import")
def import_group() -> None:
    """Import recipes into Paprika."""


def _finish(
    outcomes: list[ImportOutcome],
    cfg: Config,
    output: Path | None,
    yes: bool,
    no_open: bool,
) -> None:
    accepted = []
    failed = False
    for outcome in outcomes:
        if outcome.error:
            failed = True
            console.print(f"[red]✗ {outcome.source_ref}: {outcome.error}[/]")
            continue
        recipe = ui.confirm(outcome.recipe, assume_yes=yes)
        if recipe:
            accepted.append(recipe)
        else:
            console.print(f"[dim]Übersprungen: {outcome.recipe.title}[/]")
    if accepted:
        out_dir = output or Path(cfg.output_dir)
        with httpx.Client(follow_redirects=True, timeout=20) as client:
            items = [
                (r, download_photo(r.image_url, client) if r.image_url else None) for r in accepted
            ]
        path = build_archive(items, out_dir)
        console.print(f"[green]✓[/] {len(accepted)} Rezept(e) → {path}")
        if not no_open:
            open_in_paprika(path)
            console.print("[dim]In Paprika geöffnet — Import dort bestätigen.[/]")
    if failed:
        raise SystemExit(1)


@import_group.command("hellofresh")
@click.argument("images", nargs=-1, type=click.Path(exists=True, path_type=Path))
@click.option("--title", help="Recipe title to search for (skips extraction).")
@click.option("--url", help="Exact hellofresh.de recipe URL (skips QR/search).")
@click.option("--servings", type=int, default=None, help="Serving count for amounts (2/3/4).")
@click.option("--yes", is_flag=True, help="Import without confirmation prompts.")
@click.option("--offline", is_flag=True, help="No web lookups; card images only.")
@click.option("--output", type=click.Path(path_type=Path), default=None)
@click.option("--no-open", is_flag=True, help="Do not open the file in Paprika.")
@handle_errors
def import_hellofresh(images, title, url, servings, yes, offline, output, no_open):
    """Import photographed HelloFresh recipe cards (front/back IMAGES)."""
    if not images and not title and not url:
        raise click.UsageError("Provide card IMAGES, --title, or --url.")
    cfg = load_config()
    importer = HelloFreshImporter(cfg, choose=ui.pick_candidate)
    outcomes = importer.run(
        list(images),
        title=title,
        url=url,
        servings=servings or cfg.default_servings,
        offline=offline,
    )
    if not outcomes:
        raise click.UsageError("Nothing to import.")
    _finish(outcomes, cfg, output, yes, no_open)


@import_group.command("url")
@click.argument("urls", nargs=-1, required=True)
@click.option("--yes", is_flag=True, help="Import without confirmation prompts.")
@click.option("--output", type=click.Path(path_type=Path), default=None)
@click.option("--no-open", is_flag=True, help="Do not open the file in Paprika.")
@handle_errors
def import_url(urls, yes, output, no_open):
    """Import recipes from any supported website URL."""
    cfg = load_config()
    outcomes = UrlImporter().run(list(urls))
    _finish(outcomes, cfg, output, yes, no_open)
```

In `src/recipe_manager/cli/main.py`, extend the registration import:

```python
from recipe_manager.cli import config_cmd, import_cmd, keys_cmd  # noqa: E402,F401
```

Note: `ui` imports `console` from `cli.main`, and `import_cmd` imports `ui` — this is safe because `import_cmd` is imported at the END of `main.py` (after `console` exists). Keep that ordering.

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_cli_import.py -v` → 5 PASS. Then the full suite: `uv run pytest` → all PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add recipes import hellofresh and import url commands"
```

---

### Task 14: `recipes doctor`

**Files:**
- Create: `src/recipe_manager/cli/doctor_cmd.py`
- Modify: `src/recipe_manager/cli/main.py` (register module)
- Test: `tests/test_doctor.py`

**Interfaces:**
- Consumes: `config`, `console`, `cli`.
- Produces: `recipes doctor` — table of checks, exit 0 if all pass, 1 otherwise.

- [ ] **Step 1: Write failing tests** — `tests/test_doctor.py`

```python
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
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_doctor.py -v` → FAIL.

- [ ] **Step 3: Implement** — `src/recipe_manager/cli/doctor_cmd.py`

```python
from __future__ import annotations

import sys

import httpx
from rich.table import Table

from recipe_manager import config
from recipe_manager.cli.main import cli, console
from recipe_manager.sources.hellofresh_web import BASE, HEADERS


def _check_network() -> bool:
    try:
        resp = httpx.get(BASE, headers=HEADERS, timeout=10, follow_redirects=True)
        return resp.status_code < 500
    except httpx.HTTPError:
        return False


def _check_zxing() -> bool:
    try:
        import zxingcpp  # noqa: F401

        return True
    except ImportError:
        return False


@cli.command("doctor")
def doctor() -> None:
    """Check that recipe-manager is ready to use."""
    checks = [
        ("Python >= 3.13", sys.version_info >= (3, 13), sys.version.split()[0]),
        ("QR decoder (zxing-cpp)", _check_zxing(), ""),
        ("OpenRouter key", bool(config.get_key("openrouter")), "recipes keys set openrouter"),
        ("Config dir", True, str(config.config_dir())),
        ("hellofresh.de reachable", _check_network(), ""),
    ]
    table = Table(title="recipes doctor")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail", style="dim")
    ok = True
    for name, passed, detail in checks:
        ok = ok and passed
        table.add_row(name, "[green]✓[/]" if passed else "[red]✗[/]", detail)
    console.print(table)
    if not ok:
        raise SystemExit(1)
```

In `src/recipe_manager/cli/main.py`, extend the registration import:

```python
from recipe_manager.cli import config_cmd, doctor_cmd, import_cmd, keys_cmd  # noqa: E402,F401
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_doctor.py -v` → 2 PASS.

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check . && uv run ruff format .
git add -A && git commit -m "feat: add recipes doctor readiness checks"
```

---

### Task 15: End-to-end verification, README, docs

**Files:**
- Modify: `README.md`, `.gitignore`
- Test: full suite + live run

- [ ] **Step 1: Full suite + lint**

Run: `uv run pytest -v` (all pass) and `uv run ruff check .` (clean).

- [ ] **Step 2: Live end-to-end run with the real example card** (needs network; needs OpenRouter key only if the QR path fails):

```bash
uv run recipes doctor
uv run recipes import hellofresh examples/hello_fresh_.front.jpeg examples/hello_fresh_back.jpeg --output /tmp/recipes-test --no-open
```

Expected: preview panel shows the Bunny Burger recipe with German ingredients and steps; confirm with `y`; a `.paprikarecipes` file appears in `/tmp/recipes-test`. Then verify the archive: `python -c "import zipfile,gzip,json,glob; p=glob.glob('/tmp/recipes-test/*.paprikarecipes')[0]; z=zipfile.ZipFile(p); print(json.loads(gzip.decompress(z.read(z.namelist()[0])))['name'])"`.
If the photographed QR does not decode and no key is set, run again with `--title "Bunny Burger mit Beyond Meat"` — that path needs no key.
Fix any real-world parsing mismatches uncovered here (adjust `_parse_recipe` + fixtures together).

- [ ] **Step 3: Write README.md** — cover: what it is, install (`uv tool install .`), quickstart (`recipes keys set openrouter`, `recipes import hellofresh front.jpg back.jpg`), all commands with one-line descriptions, how the Hello Fresh pipeline works (QR → online → OCR fallback), config/keys locations, development (uv sync, pytest, ruff). Follow the structure of the design spec's CLI section; keep it under ~120 lines.

- [ ] **Step 4: Ensure `.gitignore`** contains `*.paprikarecipes` (test artifacts) in addition to existing entries.

- [ ] **Step 5: Update documentation per user's global instructions** — invoke the `nori-docs` workflow (updating-noridocs skill) to generate/refresh module docs for the new codebase.

- [ ] **Step 6: Final commit**

```bash
uv run pytest && uv run ruff check .
git add -A && git commit -m "docs: add README and project documentation"
```

---

## Self-Review Notes

- **Spec coverage:** CLI surface (Tasks 1, 4, 13, 14), QR-first flow (6, 12), vision fallback (8, 12), search+candidate picking (7, 10, 12), merge policy (9), preview/confirm/edit (10), Paprika mapping incl. photos/categories/notes (5), config/keys (3, 4), url importer (11), error isolation + exit codes (12, 13), testing strategy (all tasks, offline via MockTransport/fakes), README/docs (15). `--servings` default from config (13). Out-of-scope items (API push, pluggy) correctly absent.
- **Known intentional simplifications:** `Recipe.notes`/`photo` edit loop covers string fields only; `search()` walks `__NEXT_DATA__` generically to survive layout changes; Task 7 Step 6 and Task 15 Step 2 are the reality-check points where fixture assumptions get corrected against the live site.
- **Type consistency check:** `ImportOutcome(source_ref, recipe, error)` used identically in Tasks 2, 11, 12, 13. `Candidate(title, url)` in 7, 10, 12. `extract(images) -> CardExtraction` callable shape in 8, 12. `build_archive(items: list[tuple[Recipe, bytes | None]], out_dir) -> Path` in 5, 13. `handle_errors` defined Task 2, used Task 13.
