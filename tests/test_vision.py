import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from recipe_manager.errors import ExtractionError
from recipe_manager.extraction.vision import extract_card

GOOD = json.dumps(
    {
        "title": "Bunny Burger",
        "subtitle": "mit Beyond Meat",
        "tags": ["Vegetarisch"],
        "total_time": "30 – 40 Minuten",  # noqa: RUF001  # real HelloFresh card typography
        "kcal_per_portion": "968 kcal",
        "card_number": "24",
        "ingredients": [
            {"name": "Karotten Buns", "amount_2p": "2", "amount_4p": "4", "pantry": False}
        ],
        "steps": [{"title": "Kleine Vorbereitung", "text": "Ofen vorheizen."}],
        "allergens": ["Senf"],
        "tips": [],
        "nutrition_per_portion": {"Brennwert": "968 kcal"},
        "nutrition_per_100g": {},
    }
)


def _image(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    Image.new("RGB", (2500, 1800), "white").save(path, format="JPEG")
    return path


def _completion(content: str) -> dict[str, object]:
    return {"choices": [{"message": {"content": content}}]}


def test_extract_card_happy_path(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_completion(GOOD))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    card = extract_card(
        [_image(tmp_path, "front.jpg"), _image(tmp_path, "back.jpg")],
        api_key="sk-or-test",
        model="google/gemini-3-flash-preview",
        client=client,
    )
    assert card.title == "Bunny Burger" and card.card_number == "24"
    body = json.loads(requests[0].content)
    assert body["model"] == "google/gemini-3-flash-preview"
    assert requests[0].headers["authorization"] == "Bearer sk-or-test"
    images = [p for p in body["messages"][0]["content"] if p["type"] == "image_url"]
    assert len(images) == 2
    assert images[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert body["response_format"]["type"] == "json_schema"


def test_extract_card_retries_once_on_invalid_json(tmp_path):
    responses = [_completion("not json at all"), _completion(GOOD)]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=responses.pop(0))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    card = extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)
    assert card.title == "Bunny Burger"
    assert responses == []


def test_extract_card_fails_after_retry(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion("nope")))
    )
    with pytest.raises(ExtractionError):
        extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)


def test_images_are_downscaled(tmp_path):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion(GOOD))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    extract_card([_image(tmp_path, "big.jpg")], "k", "m", client=client)
    import base64

    part = next(p for p in captured["body"]["messages"][0]["content"] if p["type"] == "image_url")
    raw = base64.b64decode(part["image_url"]["url"].split(",", 1)[1])
    img = Image.open(io.BytesIO(raw))
    assert max(img.size) <= 2000


def test_encode_image_wraps_unreadable_image(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not actually an image")
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion(GOOD)))
    )
    with pytest.raises(ExtractionError):
        extract_card([bad], "k", "m", client=client)


def test_missing_choices_key_raises_extraction_error(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"no_choices": True}))
    )
    with pytest.raises(ExtractionError):
        extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)


def test_extract_card_closes_client_it_owns(tmp_path, monkeypatch):
    owned_client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion(GOOD)))
    )
    closed = {"called": False}
    orig_close = owned_client.close

    def tracking_close():
        closed["called"] = True
        return orig_close()

    owned_client.close = tracking_close
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: owned_client)

    extract_card([_image(tmp_path, "f.jpg")], "k", "m")

    assert closed["called"] is True


def test_extract_card_does_not_close_client_it_was_given(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion(GOOD)))
    )
    closed = {"called": False}
    orig_close = client.close

    def tracking_close():
        closed["called"] = True
        return orig_close()

    client.close = tracking_close

    extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)

    assert closed["called"] is False


def test_extract_card_tolerates_null_ingredient_name(tmp_path):
    partial = json.dumps(
        {
            "title": "Bunny Burger",
            "ingredients": [{"name": None, "amount_2p": "2"}],
            "steps": [{"title": None, "text": None}],
        }
    )
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_completion(partial)))
    )
    card = extract_card([_image(tmp_path, "f.jpg")], "k", "m", client=client)
    assert card.title == "Bunny Burger"
    assert card.ingredients[0].name is None
