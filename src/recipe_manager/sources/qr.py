from __future__ import annotations

from pathlib import Path

import httpx
import zxingcpp
from PIL import Image


def decode_qr(path: Path) -> str | None:
    try:
        image = Image.open(path)
    except OSError:
        return None
    for result in zxingcpp.read_barcodes(image):
        text = result.text or ""
        if text.startswith(("http://", "https://")):
            return text
    return None


def resolve_recipe_url(url: str, client: httpx.Client) -> str | None:
    try:
        resp = client.get(url)
    except httpx.HTTPError:
        return None
    final = str(resp.url)
    return final if "/recipes/" in final else None
