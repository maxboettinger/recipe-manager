from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import httpx
from PIL import Image
from pydantic import ValidationError

from recipe_manager.errors import ExtractionError
from recipe_manager.extraction.card_schema import CardExtraction

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_UPLOAD_PX = 2000

PROMPT = (
    "These photos show the front and back of a HelloFresh Germany printed recipe card. "
    "Extract the complete recipe into the given JSON schema. Keep all text in German "
    "exactly as printed (including units like 'EL', 'TL', 'g'). For ingredients, read the "
    "2-4 person table into amount_2p/amount_3p/amount_4p including units. Mark "
    "'Basiszutaten aus Deiner Küche' items with pantry=true. Include every numbered "
    "cooking step; put the step heading into title. Use null for anything not readable."
)


def _encode_image(path: Path) -> str:
    try:
        img = Image.open(path).convert("RGB")
    except OSError as exc:
        raise ExtractionError(f"Cannot read image {path}: {exc}") from exc
    img.thumbnail((MAX_UPLOAD_PX, MAX_UPLOAD_PX))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def extract_card(
    image_paths: list[Path],
    api_key: str,
    model: str,
    client: httpx.Client | None = None,
) -> CardExtraction:
    owns_client = client is None
    client = client or httpx.Client(timeout=90)
    try:
        content: list[dict[str, Any]] = [{"type": "text", "text": PROMPT}]
        for path in image_paths:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{_encode_image(path)}"},
                }
            )
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "card_extraction",
                    "strict": True,
                    "schema": CardExtraction.model_json_schema(),
                },
            },
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                resp = client.post(OPENROUTER_URL, headers=headers, json=body)
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise ExtractionError(f"OpenRouter request failed: {exc}") from exc
            try:
                raw = resp.json()["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise ExtractionError(f"Unexpected OpenRouter response shape: {exc}") from exc
            try:
                return CardExtraction.model_validate_json(raw)
            except ValidationError as exc:
                last_error = exc
                body["messages"] = body["messages"] + [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": f"That was not valid for the schema: {exc}. "
                        "Return only corrected JSON.",
                    },
                ]
        raise ExtractionError(f"Model returned invalid JSON twice: {last_error}")
    finally:
        if owns_client:
            client.close()
