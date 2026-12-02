import functools
import json
from collections.abc import Callable

import click

from recipe_manager.console import console
from recipe_manager.errors import RecipeManagerError


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="recipe-manager", prog_name="recipes")
@click.option("-v", "--verbose", is_flag=True, help="Show tracebacks and debug detail.")
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit machine-readable JSON on stdout instead of rich output.",
)
@click.pass_context
def cli(ctx: click.Context, verbose: bool, as_json: bool) -> None:
    """Import recipes from anywhere into Paprika 3."""
    ctx.obj = {"verbose": verbose, "json": as_json}


def handle_errors[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return fn(*args, **kwargs)
        except RecipeManagerError as exc:
            ctx = click.get_current_context(silent=True)
            if ctx and ctx.obj and ctx.obj.get("json"):
                click.echo(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            else:
                console.print(f"[red]Error:[/] {exc}")
            raise SystemExit(1) from exc
        except (SystemExit, click.exceptions.Abort, click.ClickException):
            raise
        except Exception as exc:
            ctx = click.get_current_context(silent=True)
            is_json = ctx and ctx.obj and ctx.obj.get("json")
            if ctx and ctx.obj and ctx.obj.get("verbose") and not is_json:
                console.print_exception()
            if is_json:
                click.echo(
                    json.dumps(
                        {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                        ensure_ascii=False,
                    )
                )
            else:
                console.print(f"[red]Unexpected error:[/] {type(exc).__name__}: {exc}")
            raise SystemExit(1) from exc

    return wrapper


from recipe_manager.cli import config_cmd, doctor_cmd, import_cmd, keys_cmd  # noqa: E402,F401
