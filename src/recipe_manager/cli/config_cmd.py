import dataclasses

import click

from recipe_manager import config
from recipe_manager.cli.main import cli, console, handle_errors

_FIELDS = {f.name for f in dataclasses.fields(config.Config)}


@cli.group("config")
def config_group() -> None:
    """Read and write configuration."""


@config_group.command("get")
@click.argument("key", type=click.Choice(sorted(_FIELDS)))
@handle_errors
def config_get(key: str) -> None:
    console.print(str(getattr(config.load_config(), key)))


@config_group.command("set")
@click.argument("key", type=click.Choice(sorted(_FIELDS)))
@click.argument("value")
@handle_errors
def config_set(key: str, value: str) -> None:
    cfg = config.load_config()
    current = getattr(cfg, key)
    coerced: int | str
    if isinstance(current, int):
        try:
            coerced = int(value)
        except ValueError:
            raise click.BadParameter(f"{key} expects an integer, got {value!r}") from None
    else:
        coerced = value
    setattr(cfg, key, coerced)
    path = config.save_config(cfg)
    console.print(f"[green]✓[/] {key} = {coerced} ({path})")


@config_group.command("path")
@handle_errors
def config_path() -> None:
    console.print(str(config.config_dir() / "config.toml"))
