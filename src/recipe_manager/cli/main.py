import functools

import click
from rich.console import Console

from recipe_manager.errors import RecipeManagerError

console = Console(width=200)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="recipe-manager", prog_name="recipes")
@click.option("-v", "--verbose", is_flag=True, help="Show tracebacks and debug detail.")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """Import recipes from anywhere into Paprika 3."""
    ctx.obj = {"verbose": verbose}


def handle_errors(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except RecipeManagerError as exc:
            console.print(f"[red]Error:[/] {exc}")
            raise SystemExit(1) from exc

    return wrapper


from recipe_manager.cli import config_cmd, keys_cmd  # noqa: E402,F401  (registers commands)
