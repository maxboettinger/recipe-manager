import functools

import click
from rich.console import Console

from recipe_manager.errors import RecipeManagerError

console = Console()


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
        except (SystemExit, click.exceptions.Abort, click.ClickException):
            raise
        except Exception as exc:
            ctx = click.get_current_context(silent=True)
            if ctx and ctx.obj and ctx.obj.get("verbose"):
                console.print_exception()
            console.print(f"[red]Unexpected error:[/] {type(exc).__name__}: {exc}")
            raise SystemExit(1) from exc

    return wrapper


from recipe_manager.cli import config_cmd, doctor_cmd, import_cmd, keys_cmd  # noqa: E402,F401
