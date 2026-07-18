from __future__ import annotations

from pathlib import Path

import httpx
import zxingcpp
from PIL import Image


def decode_qr(path: Path) -> str | None:
    try:
        with Image.open(path) as image:
            # Force decoding here so a truncated/corrupt image raises OSError at this
            # call site. Without this, zxingcpp probes `image.__array_interface__`
            # internally via the C-level PyObject_HasAttrString(), which swallows the
            # same OSError as an "unraisable exception" instead of letting it propagate.
            image.load()
            results = zxingcpp.read_barcodes(image)
    except (OSError, TypeError):
        return None
    for result in results:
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
