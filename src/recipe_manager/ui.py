from __future__ import annotations

import click
from rich.panel import Panel
from rich.table import Table

from recipe_manager.console import console
from recipe_manager.models import Recipe
from recipe_manager.sources.hellofresh_web import Candidate

EDITABLE_FIELDS = [
    "title",
    "description",
    "servings",
    "prep_time",
    "total_time",
    "difficulty",
    "source",
    "source_url",
    "notes",
]


def preview(recipe: Recipe) -> None:
    meta = " · ".join(
        part
        for part in [
            f"{recipe.servings} Portionen" if recipe.servings else "",
            recipe.total_time,
            recipe.difficulty,
            ", ".join(recipe.tags),
        ]
        if part
    )
    console.print(Panel(f"[bold]{recipe.title}[/]\n[dim]{meta}[/]", expand=False))
    if recipe.description:
        console.print(recipe.description, style="italic")
    table = Table(title="Zutaten", show_header=False, box=None, padding=(0, 1))
    for ing in recipe.ingredients:
        label = f"[dim](Basis)[/] {ing.name}" if ing.pantry else ing.name
        table.add_row(ing.amount or "", label)
    console.print(table)
    for idx, step in enumerate(recipe.steps, 1):
        title = f"[bold]{step.title}:[/] " if step.title else ""
        console.print(f"  {idx}. {title}{step.text}")
    footer = " · ".join(
        part
        for part in [
            recipe.source_url,
            "Foto ✓" if recipe.image_url else "kein Foto",
            f"Karte #{recipe.card_number}" if recipe.card_number else "",
        ]
        if part
    )
    console.print(f"[dim]{footer}[/]")


def _edit(recipe: Recipe) -> Recipe:
    console.print("Editierbare Felder: " + ", ".join(EDITABLE_FIELDS))
    field = click.prompt("Feld", type=click.Choice(EDITABLE_FIELDS))
    current = getattr(recipe, field)
    value = click.prompt(f"Neuer Wert für {field}", default=current or "")
    return recipe.model_copy(update={field: value})


def confirm(recipe: Recipe, assume_yes: bool = False) -> Recipe | None:
    preview(recipe)
    if assume_yes:
        return recipe
    while True:
        choice = click.prompt("Importieren? [y]es / [e]dit / [s]kip", default="y")
        choice = str(choice).strip().lower()
        if choice in ("y", "yes", ""):
            return recipe
        if choice in ("s", "skip", "n", "no"):
            return None
        if choice in ("e", "edit"):
            recipe = _edit(recipe)
            preview(recipe)


def pick_candidate(candidates: list[Candidate]) -> Candidate | None:
    table = Table(title="Mehrere Treffer auf hellofresh.de")
    table.add_column("#", justify="right")
    table.add_column("Rezept")
    table.add_column("URL", style="dim")
    for idx, cand in enumerate(candidates, 1):
        table.add_row(str(idx), cand.title, cand.url)
    console.print(table)
    choice: int = click.prompt("Nummer wählen (0 = abbrechen)", type=int, default=1)
    if choice < 1 or choice > len(candidates):
        return None
    return candidates[choice - 1]
