import gzip
import io
import json
import zipfile
from pathlib import Path

from PIL import Image

from recipe_manager.export.paprika import build_archive, prepare_photo, to_paprika_dict
from recipe_manager.models import Ingredient, Nutrition, Recipe, Step


def _recipe() -> Recipe:
    return Recipe(
        title="Bunny Burger mit Beyond Meat",
        description="Ein Burger.",
        ingredients=[
            Ingredient(name="Karotten Buns", amount="2"),
            Ingredient(name="Olivenöl", amount="1 EL", pantry=True),
        ],
        steps=[Step(title="Vorbereitung", text="Ofen vorheizen."), Step(text="Braten.")],
        nutrition=Nutrition(per_portion={"Brennwert": "968 kcal"}, per_100g={"Fett": "7,8 g"}),
        servings="2",
        prep_time="30 Min.",
        total_time="40 Min.",
        categories=["HelloFresh", "Vegetarisch"],
        allergens=["Senf", "Soja"],
        tips=["Brötchen mit Margarine bestreichen."],
        source="HelloFresh",
        source_url="https://www.hellofresh.de/recipes/x-1",
        image_url="https://img.hellofresh.com/x.jpg",
        card_number="24",
    )


def test_to_paprika_dict_fields():
    d = to_paprika_dict(_recipe())
    assert d["name"] == "Bunny Burger mit Beyond Meat"
    assert d["uid"] == d["uid"].upper() and len(d["uid"]) == 36
    assert len(d["hash"]) == 64
    assert d["categories"] == ["HelloFresh", "Vegetarisch"]
    assert "Zutaten:" in d["ingredients"] and "Basiszutaten" in d["ingredients"]
    assert "2 Karotten Buns" in d["ingredients"]
    assert d["directions"].startswith("1. **Vorbereitung:** Ofen vorheizen.")
    assert "2. Braten." in d["directions"]
    assert "Pro Portion:" in d["nutritional_info"] and "Pro 100 g:" in d["nutritional_info"]
    assert "Allergene: Senf, Soja" in d["notes"]
    assert "HelloFresh Rezeptkarte Nr. 24" in d["notes"]
    assert d["rating"] == 0 and d["photo_data"] is None
    assert d["source_url"] == "https://www.hellofresh.de/recipes/x-1"


def test_to_paprika_dict_embeds_photo():
    img = Image.new("RGB", (100, 80), "red")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    d = to_paprika_dict(_recipe(), photo_bytes=buf.getvalue())
    assert d["photo_data"] and d["photo"] and len(d["photo_hash"]) == 64


def test_prepare_photo_resizes_to_2048():
    big = Image.new("RGB", (3000, 1500), "blue")
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    out = Image.open(io.BytesIO(prepare_photo(buf.getvalue())))
    assert out.format == "JPEG"
    assert max(out.size) <= 2048


def test_build_archive_roundtrip(tmp_path: Path):
    path = build_archive([(_recipe(), None)], tmp_path)
    assert path.suffix == ".paprikarecipes" and path.exists()
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        assert names[0].endswith(".paprikarecipe")
        payload = json.loads(gzip.decompress(zf.read(names[0])))
    assert payload["name"] == "Bunny Burger mit Beyond Meat"


def test_build_archive_unique_entries_for_same_title(tmp_path: Path):
    path = build_archive([(_recipe(), None), (_recipe(), None)], tmp_path)
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
    assert len(names) == 2 and len(set(names)) == 2


def test_build_archive_never_overwrites_existing_file(tmp_path: Path):
    first = build_archive([(_recipe(), None)], tmp_path)
    second = build_archive([(_recipe(), None)], tmp_path)
    assert first != second
    assert first.exists() and second.exists()
    assert second.name.endswith(" (2).paprikarecipes")
    third = build_archive([(_recipe(), None)], tmp_path)
    assert third.name.endswith(" (3).paprikarecipes")


def test_nutrition_per_portion_key_value_rendered_correctly():
    recipe = _recipe().model_copy(
        update={"nutrition": Nutrition(per_portion={"Energie": "650 kcal"}, per_100g={})}
    )
    d = to_paprika_dict(recipe)
    assert "Energie: 650 kcal" in d["nutritional_info"]
