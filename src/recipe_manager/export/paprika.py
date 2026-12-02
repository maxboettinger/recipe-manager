from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from recipe_manager.errors import ExportError
from recipe_manager.models import Ingredient, Recipe

MAX_PHOTO_PX = 2048


def _ingredient_line(ing: Ingredient) -> str:
    return f"{ing.amount} {ing.name}".strip() if ing.amount else ing.name


def _ingredients_text(recipe: Recipe) -> str:
    main = [i for i in recipe.ingredients if not i.pantry]
    pantry = [i for i in recipe.ingredients if i.pantry]
    lines: list[str] = []
    if pantry:
        lines.append("Zutaten:")
    lines += [_ingredient_line(i) for i in main]
    if pantry:
        lines += ["", "Basiszutaten (aus Deiner Küche):"]
        lines += [_ingredient_line(i) for i in pantry]
    return "\n".join(lines)


def _directions_text(recipe: Recipe) -> str:
    parts = []
    for idx, step in enumerate(recipe.steps, 1):
        if step.title:
            parts.append(f"{idx}. **{step.title}:** {step.text}")
        else:
            parts.append(f"{idx}. {step.text}")
    return "\n\n".join(parts)


def _nutrition_text(recipe: Recipe) -> str:
    blocks = []
    if recipe.nutrition.per_portion:
        rows = "\n".join(f"{k}: {v}" for k, v in recipe.nutrition.per_portion.items())
        blocks.append(f"Pro Portion:\n{rows}")
    if recipe.nutrition.per_100g:
        rows = "\n".join(f"{k}: {v}" for k, v in recipe.nutrition.per_100g.items())
        blocks.append(f"Pro 100 g:\n{rows}")
    return "\n\n".join(blocks)


def _notes_text(recipe: Recipe) -> str:
    blocks = []
    if recipe.allergens:
        blocks.append("Allergene: " + ", ".join(recipe.allergens))
    if recipe.utensils:
        blocks.append("Utensilien: " + ", ".join(recipe.utensils))
    if recipe.tips:
        blocks.append("Tipps:\n" + "\n".join(f"- {t}" for t in recipe.tips))
    if recipe.card_number:
        label = f"{recipe.source} Rezeptkarte" if recipe.source else "Rezeptkarte"
        blocks.append(f"{label} Nr. {recipe.card_number}")
    if recipe.notes:
        blocks.append(recipe.notes)
    blocks.append(f"Importiert mit recipe-manager am {datetime.now():%Y-%m-%d}.")
    return "\n\n".join(blocks)


def to_paprika_dict(recipe: Recipe, photo_bytes: bytes | None = None) -> dict[str, Any]:
    uid = str(uuid.uuid4()).upper()
    data = {
        "uid": uid,
        "name": recipe.title,
        "description": recipe.description,
        "ingredients": _ingredients_text(recipe),
        "directions": _directions_text(recipe),
        "notes": _notes_text(recipe),
        "nutritional_info": _nutrition_text(recipe),
        "servings": recipe.servings,
        "prep_time": recipe.prep_time,
        "cook_time": "",
        "total_time": recipe.total_time,
        "difficulty": recipe.difficulty,
        "categories": list(recipe.categories),
        "rating": 0,
        "source": recipe.source,
        "source_url": recipe.source_url,
        "image_url": recipe.image_url or None,
        "photo": None,
        "photo_data": None,
        "photo_hash": None,
        "photo_large": None,
        "photos": [],
        "created": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
    }
    if photo_bytes:
        data["photo"] = f"{uid}.jpg"
        data["photo_data"] = base64.b64encode(photo_bytes).decode("ascii")
        data["photo_hash"] = hashlib.sha256(photo_bytes).hexdigest()
    payload = {k: v for k, v in data.items() if k != "hash"}
    data["hash"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return data


def prepare_photo(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((MAX_PHOTO_PX, MAX_PHOTO_PX))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()


def download_photo(url: str, client: httpx.Client) -> bytes | None:
    try:
        resp = client.get(url)
        resp.raise_for_status()
        return prepare_photo(resp.content)
    except (httpx.HTTPError, OSError):
        return None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[/\\:*?"<>|]+', "-", name).strip() or "recipe"
    return cleaned[:120]


def build_archive(items: list[tuple[Recipe, bytes | None]], out_dir: Path) -> Path:
    if not items:
        raise ExportError("No recipes to export.")
    out_dir.mkdir(parents=True, exist_ok=True)
    if len(items) == 1:
        stem = _safe_filename(items[0][0].title)
    else:
        stem = f"recipes-{datetime.now():%Y%m%d-%H%M%S}"
    path = out_dir / f"{stem}.paprikarecipes"
    counter = 2
    while path.exists():
        path = out_dir / f"{stem} ({counter}).paprikarecipes"
        counter += 1
    seen: set[str] = set()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
        for idx, (recipe, photo) in enumerate(items):
            blob = gzip.compress(
                json.dumps(to_paprika_dict(recipe, photo), ensure_ascii=False).encode()
            )
            stem_name = _safe_filename(recipe.title) or f"recipe-{idx}"
            entry = f"{stem_name}.paprikarecipe"
            if entry in seen:
                entry = f"{stem_name}-{idx}.paprikarecipe"
            seen.add(entry)
            zf.writestr(entry, blob)
    return path


def open_in_paprika(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
