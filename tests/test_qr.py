from pathlib import Path

import httpx
import qrcode

from recipe_manager.sources.qr import decode_qr, resolve_recipe_url


def _qr_image(tmp_path: Path, payload: str) -> Path:
    path = tmp_path / "qr.png"
    qrcode.make(payload).save(path)
    return path


def test_decode_qr_reads_url(tmp_path):
    path = _qr_image(tmp_path, "https://hf.li/abc123")
    assert decode_qr(path) == "https://hf.li/abc123"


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


def test_resolve_recipe_url_follows_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hf.li":
            return httpx.Response(
                302, headers={"location": "https://www.hellofresh.de/recipes/bunny-burger-1"}
            )
        return httpx.Response(200, text="ok")

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    assert (
        resolve_recipe_url("https://hf.li/abc", client)
        == "https://www.hellofresh.de/recipes/bunny-burger-1"
    )


def test_resolve_recipe_url_rejects_non_recipe():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="home")),
        follow_redirects=True,
    )
    assert resolve_recipe_url("https://www.hellofresh.de/", client) is None
