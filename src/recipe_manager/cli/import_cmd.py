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
            if outcome.hint:
                console.print(f"[dim]{outcome.hint}[/]")
            continue
        if outcome.hint:
            console.print(f"[dim]{outcome.hint}[/]")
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
