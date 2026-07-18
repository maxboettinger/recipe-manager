from __future__ import annotations

from pathlib import Path

import pytest

from recipe_manager.config import get_key

EXAMPLES = sorted(Path("examples").glob("*.jpg")) + sorted(Path("examples").glob("*.jpeg"))

pytestmark = pytest.mark.live


@pytest.mark.skipif(not get_key("openrouter"), reason="no OpenRouter key configured")
@pytest.mark.skipif(len(EXAMPLES) < 2, reason="example card images not present")
def test_vision_extracts_sample_card():
    from recipe_manager.config import load_config
    from recipe_manager.extraction.vision import extract_card

    card = extract_card(
        EXAMPLES[:2], api_key=get_key("openrouter"), model=load_config().vision_model
    )
    assert card.title  # non-empty title proves the end-to-end vision leg
