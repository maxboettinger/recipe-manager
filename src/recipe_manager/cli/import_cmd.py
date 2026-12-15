from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import click

from recipe_manager.cli.main import cli, console, handle_errors
from recipe_manager.config import Config, load_config

if TYPE_CHECKING:
    from recipe_manager.models import ImportOutcome, Recipe


@cli.group("import")
def import_group() -> None:
    """Import recipes into Paprika."""


def _finish(
    outcomes: list[ImportOutcome],
    cfg: Config,
    output: Path | None,
    yes: bool,
    no_open: bool,
    as_json: bool = False,
) -> None:
    import httpx

    from recipe_manager import ui
    from recipe_manager.export.paprika import build_archive, download_photo, open_in_paprika

    accepted: list[Recipe] = []
    failed = False
    payload_outcomes: list[dict[str, str | None]] = []
    for outcome in outcomes:
        recipe = outcome.recipe
        if as_json:
            payload_outcomes.append(
                {
                    "source_ref": outcome.source_ref,
                    "status": "error" if outcome.error is not None else "imported",
                    "title": recipe.title if recipe and outcome.error is None else None,
                    "error": outcome.error,
                    "hint": outcome.hint,
                }
            )
        else:
            if outcome.error is not None:
                console.print(f"[red]✗ {outcome.source_ref}: {outcome.error}[/]")
            if outcome.hint:
                console.print(f"[dim]{outcome.hint}[/]")

        if outcome.error is not None:
            failed = True
            continue
        assert recipe is not None
        if as_json:
            accepted.append(recipe)
        elif confirmed := ui.confirm(recipe, assume_yes=yes):
            accepted.append(confirmed)
        else:
            console.print(f"[dim]Übersprungen: {recipe.title}[/]")

    path: Path | None = None
    if accepted:
        out_dir = output or Path(cfg.output_dir)
        if any(r.image_url for r in accepted):
            with httpx.Client(follow_redirects=True, timeout=20) as client:
                items = [
                    (r, download_photo(r.image_url, client) if r.image_url else None)
                    for r in accepted
                ]
        else:
            items = [(r, None) for r in accepted]
        path = build_archive(items, out_dir)
        if not as_json:
            console.print(f"[green]✓[/] {len(accepted)} Rezept(e) → {path}")
        if not no_open:
            open_in_paprika(path)
            if not as_json:
                console.print("[dim]In Paprika geöffnet — Import dort bestätigen.[/]")
    if as_json:
        click.echo(
            json.dumps(
                {"archive": str(path) if path else None, "outcomes": payload_outcomes},
                ensure_ascii=False,
            )
        )
    if failed:
        raise SystemExit(1)


@import_group.command("hellofresh")
@click.argument("images", nargs=-1, type=click.Path(exists=True, path_type=Path))
@click.option("--title", help="Recipe title to search for (skips extraction).")
@click.option("--url", help="Exact hellofresh.de recipe URL (skips QR/search).")
@click.option(
    "--servings",
    type=click.IntRange(2, 4),
    default=None,
    help="Serving count for amounts (2-4).",
)
@click.option("--yes", is_flag=True, help="Import without confirmation prompts.")
@click.option("--offline", is_flag=True, help="No web lookups; card images only.")
@click.option("--output", type=click.Path(path_type=Path), default=None)
@click.option("--no-open", is_flag=True, help="Do not open the file in Paprika.")
@handle_errors
def import_hellofresh(
    images: tuple[Path, ...],
    title: str | None,
    url: str | None,
    servings: int | None,
    yes: bool,
    offline: bool,
    output: Path | None,
    no_open: bool,
) -> None:
    """Import photographed HelloFresh recipe cards (front/back IMAGES)."""
    if not images and not title and not url:
        raise click.UsageError("Provide card IMAGES, --title, or --url.")
    as_json = bool((click.get_current_context().obj or {}).get("json"))
    cfg = load_config()
    from recipe_manager.importers.hellofresh import HelloFreshImporter
    from recipe_manager.ui import pick_candidate

    importer = HelloFreshImporter(cfg, choose=None if as_json else pick_candidate)
    outcomes = importer.run(
        list(images),
        title=title,
        url=url,
        servings=servings or cfg.default_servings,
        offline=offline,
    )
    _finish(outcomes, cfg, output, yes, no_open, as_json=as_json)


@import_group.command("url")
@click.argument("urls", nargs=-1, required=True)
@click.option("--yes", is_flag=True, help="Import without confirmation prompts.")
@click.option("--output", type=click.Path(path_type=Path), default=None)
@click.option("--no-open", is_flag=True, help="Do not open the file in Paprika.")
@handle_errors
def import_url(urls: tuple[str, ...], yes: bool, output: Path | None, no_open: bool) -> None:
    """Import recipes from any supported website URL."""
    as_json = bool((click.get_current_context().obj or {}).get("json"))
    cfg = load_config()
    from recipe_manager.importers.url import UrlImporter

    outcomes = UrlImporter().run(list(urls))
    _finish(outcomes, cfg, output, yes, no_open, as_json=as_json)
