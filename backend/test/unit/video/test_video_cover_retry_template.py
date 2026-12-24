"""视频封面重试应换一个封面模板。"""

import pytest

from yuxi.services import ai_cover_template_service as service


@pytest.mark.asyncio
async def test_retry_picks_a_different_cover_template(monkeypatch):
    async def fake_prompts(_db):
        return [
            {"variant": "left", "selectable": True, "prompt_body": "left prompt"},
            {"variant": "dot", "selectable": True, "prompt_body": "dot prompt"},
        ]

    monkeypatch.setattr(service, "list_video_cover_prompts", fake_prompts)
    picked = [await service.pick_random_video_cover_prompt(None, exclude_variant="left") for _ in range(12)]
    assert {item["variant"] for item in picked} == {"dot"}


@pytest.mark.asyncio
async def test_retry_keeps_the_only_cover_template(monkeypatch):
    async def fake_prompts(_db):
        return [{"variant": "left", "selectable": True, "prompt_body": "left prompt"}]

    monkeypatch.setattr(service, "list_video_cover_prompts", fake_prompts)
    picked = await service.pick_random_video_cover_prompt(None, exclude_variant="left")
    assert picked["variant"] == "left"
