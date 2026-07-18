import click

from recipe_manager import config
from recipe_manager.cli.main import cli, console, handle_errors


@cli.group("keys")
def keys_group() -> None:
    """Manage API keys."""


@keys_group.command("set")
@click.argument("name", type=click.Choice(sorted(config.KEY_ENV)))
@handle_errors
def keys_set(name: str) -> None:
    """Store an API key (prompted, never echoed)."""
    value = click.prompt(f"{name} API key", hide_input=True)
    path = config.set_key(name, value.strip())
    console.print(f"[green]✓[/] Stored key for [bold]{name}[/] in {path}")


@keys_group.command("list")
@handle_errors
def keys_list() -> None:
    """List which keys are configured (values never shown)."""
    for name in sorted(config.KEY_ENV):
        stored = config.get_key(name)
        status = "[green]set[/]" if stored else "[dim]not set[/]"
        console.print(f"{name}: {status}")


@keys_group.command("path")
@handle_errors
def keys_path() -> None:
    """Print the keys file location."""
    console.print(str(config.config_dir() / "keys.json"))
