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
