from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

import httpx
import zxingcpp
from PIL import Image, ImageOps


def _attempts(image: Image.Image) -> Iterator[Image.Image]:
    """Yield progressively more aggressive preprocessed variants of `image`.

    Used as a retry ladder for photographed (angled/low-res) QR codes: plain
    grayscale + autocontrast first, then 2x and 3x LANCZOS upscales of that
    grayscale image.
    """
    gray = ImageOps.autocontrast(ImageOps.grayscale(image))
    yield gray
    for factor in (2, 3):
        yield gray.resize((gray.width * factor, gray.height * factor), Image.Resampling.LANCZOS)


def decode_qr(path: Path) -> str | None:
    try:
        with Image.open(path) as image:
            # Force decoding here so a truncated/corrupt image raises OSError at this
            # call site. Without this, zxingcpp probes `image.__array_interface__`
            # internally via the C-level PyObject_HasAttrString(), which swallows the
            # same OSError as an "unraisable exception" instead of letting it propagate.
            image.load()
            results = zxingcpp.read_barcodes(image)
            url = _first_url(results)
            if url is not None:
                return url
            for attempt in _attempts(image):
                url = _first_url(zxingcpp.read_barcodes(attempt))
                if url is not None:
                    return url
    except (OSError, TypeError):
        return None
    return None


def _first_url(results: Iterable[zxingcpp.Barcode]) -> str | None:
    for result in results:
        text = result.text or ""
        if text.startswith(("http://", "https://")):
            return text
    return None


def resolve_recipe_page(url: str, client: httpx.Client) -> httpx.Response | None:
    try:
        resp = client.get(url)
    except httpx.HTTPError:
        return None
    return resp if "/recipes/" in str(resp.url) else None


def resolve_recipe_url(url: str, client: httpx.Client) -> str | None:
    page = resolve_recipe_page(url, client)
    return str(page.url) if page is not None else None
