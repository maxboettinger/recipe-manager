from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field


class Ingredient(BaseModel):
    name: str
    amount: str | None = None  # "350 g", "2", "nach Geschmack"
    pantry: bool = False  # Basiszutat aus der eigenen Küche


class Step(BaseModel):
    title: str | None = None
    text: str


class Nutrition(BaseModel):
    per_portion: dict[str, str] = Field(default_factory=dict)
    per_100g: dict[str, str] = Field(default_factory=dict)


class Recipe(BaseModel):
    title: str
    description: str = ""
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    nutrition: Nutrition = Field(default_factory=Nutrition)
    servings: str = ""
    prep_time: str = ""
    total_time: str = ""
    difficulty: str = ""
    categories: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    utensils: list[str] = Field(default_factory=list)
    tips: list[str] = Field(default_factory=list)
    source: str = ""
    source_url: str = ""
    image_url: str = ""
    card_number: str | None = None
    notes: str = ""


@dataclass
class ImportOutcome:
    source_ref: str
    recipe: Recipe | None = None
    error: str | None = None
    hint: str | None = None
