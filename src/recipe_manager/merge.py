from __future__ import annotations

from pydantic import BaseModel

from recipe_manager.extraction.card_schema import CardExtraction, CardIngredient
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def _amount_for(ing: CardIngredient, servings: int) -> str | None:
    by_servings = {2: ing.amount_2p, 3: ing.amount_3p, 4: ing.amount_4p}
    return by_servings.get(servings) or ing.amount_2p


def card_to_recipe(card: CardExtraction, servings: int) -> Recipe:
    title = " ".join(part for part in [card.title, card.subtitle] if part).strip()
    return Recipe(
        title=title or "Unbenanntes Rezept",
        ingredients=[
            Ingredient(name=i.name, amount=_amount_for(i, servings), pantry=i.pantry)
            for i in card.ingredients
            if i.name
        ],
        steps=[Step(title=s.title, text=s.text) for s in card.steps if s.text],
        nutrition=Nutrition(
            per_portion=card.nutrition_per_portion, per_100g=card.nutrition_per_100g
        ),
        servings=str(servings),
        total_time=card.total_time or "",
        categories=["HelloFresh", *card.tags],
        tags=card.tags,
        allergens=card.allergens,
        tips=card.tips,
        source="HelloFresh",
        card_number=card.card_number,
    )


def _empty(value: object) -> bool:
    if isinstance(value, Nutrition):
        return not value.per_portion and not value.per_100g
    return value in (None, "", [], {})


def _copy_container(value: object) -> object:
    """Copy a container value so the merged recipe doesn't alias the source's."""
    if isinstance(value, list):
        return [v.model_copy(deep=True) if isinstance(v, BaseModel) else v for v in value]
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, BaseModel):
        return value.model_copy(deep=True)
    return value


def merge_recipes(online: Recipe | None, card: Recipe | None) -> Recipe | None:
    if online is None:
        return card
    if card is None:
        return online
    merged = online.model_copy(deep=True)
    for field in Recipe.model_fields:
        if _empty(getattr(merged, field)) and not _empty(getattr(card, field)):
            setattr(merged, field, _copy_container(getattr(card, field)))
    if _empty(online.nutrition.per_100g) and not _empty(card.nutrition.per_100g):
        merged.nutrition.per_100g = dict(card.nutrition.per_100g)
    return merged
