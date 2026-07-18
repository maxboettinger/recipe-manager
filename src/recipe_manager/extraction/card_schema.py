from __future__ import annotations

from pydantic import BaseModel, Field


class CardIngredient(BaseModel):
    name: str | None = None
    amount_2p: str | None = None
    amount_3p: str | None = None
    amount_4p: str | None = None
    pantry: bool = False


class CardStep(BaseModel):
    title: str | None = None
    text: str | None = None


class CardExtraction(BaseModel):
    """Everything readable from a photographed HelloFresh card. All fields optional."""

    title: str | None = None
    subtitle: str | None = None
    tags: list[str] = Field(default_factory=list)
    total_time: str | None = None
    kcal_per_portion: str | None = None
    card_number: str | None = None
    ingredients: list[CardIngredient] = Field(default_factory=list)
    nutrition_per_portion: dict[str, str] = Field(default_factory=dict)
    nutrition_per_100g: dict[str, str] = Field(default_factory=dict)
    allergens: list[str] = Field(default_factory=list)
    steps: list[CardStep] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
