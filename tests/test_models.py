from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def test_recipe_minimal_defaults():
    r = Recipe(title="Bunny Burger")
    assert r.title == "Bunny Burger"
    assert r.ingredients == [] and r.steps == [] and r.categories == []
    assert r.nutrition.per_portion == {}


def test_recipe_full_roundtrip():
    r = Recipe(
        title="Bunny Burger mit Beyond Meat",
        ingredients=[
            Ingredient(name="Karotten Buns", amount="2"),
            Ingredient(name="Olivenöl", pantry=True),
        ],
        steps=[Step(title="Kleine Vorbereitung", text="Backofen auf 220 °C vorheizen.")],
        nutrition=Nutrition(per_portion={"Brennwert": "968 kcal"}),
        tags=["Vegetarisch", "Family"],
    )
    again = Recipe.model_validate(r.model_dump())
    assert again == r
    assert again.ingredients[1].pantry is True
