from __future__ import annotations

import sys

import httpx
from rich.table import Table

from recipe_manager import config
from recipe_manager.cli.main import cli, console, handle_errors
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
@handle_errors
def doctor() -> None:
    """Check that recipe-manager is ready to use."""
    checks = [
        ("Python >= 3.13", sys.version_info >= (3, 13), sys.version.split()[0]),
        ("QR decoder (zxing-cpp)", _check_zxing(), ""),
        ("OpenRouter key", bool(config.get_key("openrouter")),
         "recipes keys set openrouter"),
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
