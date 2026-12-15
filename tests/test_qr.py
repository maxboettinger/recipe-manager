from pathlib import Path

import httpx
import pytest
import qrcode
import zxingcpp
from PIL import Image

from recipe_manager.sources.qr import decode_qr, resolve_recipe_page


def _qr_image(tmp_path: Path, payload: str) -> Path:
    path = tmp_path / "qr.png"
    qrcode.make(payload).save(path)
    return path


def test_decode_qr_reads_url(tmp_path):
    path = _qr_image(tmp_path, "https://hf.li/abc123")
    assert decode_qr(path) == "https://hf.li/abc123"


def _degraded_qr_image(tmp_path: Path, payload: str) -> Path:
    # Render at a large box size, then downscale to a size small enough that a
    # direct zxing read fails but a 3x LANCZOS upscale (of the grayscaled,
    # autocontrasted image) recovers it -- mimicking a photographed card at a
    # distance/angle. Empirically tuned: 660px source down to 37x37.
    path = tmp_path / "degraded.png"
    image = qrcode.make(payload, box_size=20, border=4).convert("RGB")
    small = image.resize((37, 37), Image.Resampling.LANCZOS)
    small.save(path)
    return path


def test_decode_qr_recovers_degraded_qr_via_retry_ladder(tmp_path):
    path = _degraded_qr_image(tmp_path, "https://hf.li/x")

    with Image.open(path) as direct_image:
        direct_image.load()
        direct_results = zxingcpp.read_barcodes(direct_image)
    if any(r.text for r in direct_results):
        pytest.skip("degraded fixture unexpectedly decoded directly; ladder not exercised")

    assert decode_qr(path) == "https://hf.li/x"


def test_decode_qr_none_for_plain_image(tmp_path):
    from PIL import Image

    path = tmp_path / "plain.jpg"
    Image.new("RGB", (200, 200), "white").save(path)
    assert decode_qr(path) is None


def test_decode_qr_none_for_truncated_image(tmp_path):
    from PIL import Image

    src = tmp_path / "ok.jpg"
    Image.new("RGB", (400, 400), "white").save(src)
    data = src.read_bytes()
    bad = tmp_path / "truncated.jpg"
    bad.write_bytes(data[: len(data) // 4])
    assert decode_qr(bad) is None


def test_resolve_recipe_page_follows_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hf.li":
            return httpx.Response(
                302, headers={"location": "https://www.hellofresh.de/recipes/bunny-burger-1"}
            )
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    page = resolve_recipe_page("https://hf.li/abc", client)
    assert page is not None
    assert str(page.url) == "https://www.hellofresh.de/recipes/bunny-burger-1"
    assert page.text == "ok"


def test_resolve_recipe_page_rejects_non_recipe():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="home")),
        follow_redirects=True,
    )
    assert resolve_recipe_page("https://www.hellofresh.de/", client) is None
