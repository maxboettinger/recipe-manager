from __future__ import annotations

import json
import sys

import click
from rich.table import Table

from recipe_manager import config
from recipe_manager.cli.main import cli, console, handle_errors


def _check_network() -> bool:
    import httpx

    from recipe_manager.sources.hellofresh_web import BASE, HEADERS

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


def _symbol(passed: bool, required: bool) -> str:
    if passed:
        return "[green]✓[/]"
    return "[red]✗[/]" if required else "[yellow]○[/]"


def _check_config_dir() -> tuple[bool, str]:
    directory = config.config_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".doctor-probe"
        probe.write_text("")
        probe.unlink()
        return True, str(directory)
    except OSError as exc:
        return False, f"{directory}: {exc}"


@cli.command("doctor")
@handle_errors
def doctor() -> None:
    """Check that recipe-manager is ready to use."""
    as_json = bool((click.get_current_context().obj or {}).get("json"))
    config_dir_ok, config_dir_detail = _check_config_dir()
    checks = [
        ("Python >= 3.13", sys.version_info >= (3, 13), sys.version.split()[0], True),
        ("QR decoder (zxing-cpp)", _check_zxing(), "", True),
        ("OpenRouter key", bool(config.get_key("openrouter")), "recipes keys set openrouter", True),
        (
            "Brave Search key (optional)",
            bool(config.get_key("brave")),
            "recipes keys set brave — aktiviert die Online-Titelsuche",
            False,
        ),
        ("Config dir", config_dir_ok, config_dir_detail, True),
        ("hellofresh.de reachable", _check_network(), "", True),
    ]
    ok = True
    for _name, passed, _detail, required in checks:
        ok = ok and (passed or not required)
    if as_json:
        payload = {
            "ok": ok,
            "checks": [
                {"name": name, "passed": passed, "required": required, "detail": detail}
                for name, passed, detail, required in checks
            ],
        }
        click.echo(json.dumps(payload, ensure_ascii=False))
    else:
        table = Table(title="recipes doctor")
        table.add_column("Check")
        table.add_column("Status")
        table.add_column("Detail", style="dim")
        for name, passed, detail, required in checks:
            table.add_row(name, _symbol(passed, required), detail)
        console.print(table)
    if not ok:
        raise SystemExit(1)
