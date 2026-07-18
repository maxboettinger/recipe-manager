from recipe_manager.extraction.card_schema import CardExtraction, CardIngredient, CardStep
from recipe_manager.merge import card_to_recipe, merge_recipes
from recipe_manager.models import Nutrition, Recipe


def _card() -> CardExtraction:
    return CardExtraction(
        title="Bunny Burger",
        subtitle="mit Beyond Meat",
        tags=["Vegetarisch", "Family"],
        total_time="30 – 40 Minuten",  # noqa: RUF001  # real HelloFresh card typography
        card_number="24",
        ingredients=[
            CardIngredient(name="Karotten Buns", amount_2p="2", amount_4p="4"),
            CardIngredient(name="Olivenöl", amount_2p="1 EL", pantry=True),
        ],
        steps=[CardStep(title="Vorbereitung", text="Ofen vorheizen.")],
        allergens=["Senf"],
        nutrition_per_portion={"Brennwert": "968 kcal"},
        tips=["Mit Margarine bestreichen."],
    )


def test_card_to_recipe_picks_serving_amount():
    r2 = card_to_recipe(_card(), servings=2)
    assert r2.title == "Bunny Burger mit Beyond Meat"
    assert next(i for i in r2.ingredients if i.name == "Karotten Buns").amount == "2"
    r4 = card_to_recipe(_card(), servings=4)
    assert next(i for i in r4.ingredients if i.name == "Karotten Buns").amount == "4"
    # 4P amount missing for pantry item -> falls back to 2P
    assert next(i for i in r4.ingredients if i.name == "Olivenöl").amount == "1 EL"
    assert r2.categories == ["HelloFresh", "Vegetarisch", "Family"]
    assert r2.card_number == "24"
    assert r2.steps[0].title == "Vorbereitung"


def test_merge_online_wins_card_fills_gaps():
    online = Recipe(
        title="Online Title", description="", tips=[], card_number=None, total_time="40 Min."
    )
    card = card_to_recipe(_card(), servings=2)
    merged = merge_recipes(online, card)
    assert merged.title == "Online Title"  # online wins
    assert merged.total_time == "40 Min."  # online wins
    assert merged.card_number == "24"  # card fills gap
    assert merged.tips == ["Mit Margarine bestreichen."]  # card fills gap


def test_merge_handles_missing_sides():
    card = card_to_recipe(_card(), servings=2)
    assert merge_recipes(None, card) is card
    online = Recipe(title="X")
    assert merge_recipes(online, None) is online
    assert merge_recipes(None, None) is None


def test_card_to_recipe_skips_nameless_ingredients_and_empty_steps():
    card = CardExtraction(
        title="X",
        ingredients=[CardIngredient(name=None, amount_2p="1"), CardIngredient(name="Salz")],
        steps=[CardStep(text=None), CardStep(text="Salzen.")],
    )
    r = card_to_recipe(card, servings=2)
    assert [i.name for i in r.ingredients] == ["Salz"]
    assert [s.text for s in r.steps] == ["Salzen."]


def test_merge_copies_card_containers_instead_of_aliasing():
    online = Recipe(title="Online Title", tags=[], allergens=[])
    card = card_to_recipe(_card(), servings=2)
    merged = merge_recipes(online, card)
    assert merged.tags == ["Vegetarisch", "Family"]
    card.tags.append("Mutated")
    card.allergens.append("Mutated")
    card.ingredients.append(card.ingredients[0])
    assert merged.tags == ["Vegetarisch", "Family"]
    assert merged.allergens == ["Senf"]
    assert len(merged.ingredients) == 2


def test_merge_backfills_per_100g_when_online_has_per_portion():
    online = Recipe(title="X", nutrition=Nutrition(per_portion={"Brennwert": "968 kcal"}))
    card = card_to_recipe(_card(), servings=2)
    card.nutrition.per_100g = {"Fett": "7,8 g"}
    merged = merge_recipes(online, card)
    assert merged.nutrition.per_portion == {"Brennwert": "968 kcal"}
    assert merged.nutrition.per_100g == {"Fett": "7,8 g"}


def test_merge_deep_copies_pydantic_elements_in_lists():
    online = Recipe(title="Online", ingredients=[], steps=[])
    card = card_to_recipe(_card(), servings=2)
    merged = merge_recipes(online, card)
    assert merged.ingredients[0].name == "Karotten Buns"
    card.ingredients[0].name = "MUTATED"
    assert merged.ingredients[0].name == "Karotten Buns"
