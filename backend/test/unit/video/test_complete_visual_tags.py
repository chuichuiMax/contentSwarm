"""未选画面标签时按组随机补齐。"""

from __future__ import annotations

import random
from types import SimpleNamespace

from yuxi.video.service import append_auto_tag_prompts, complete_visual_tags


def _tag(tag_id: str, group: str, name: str, prompt: str = "") -> SimpleNamespace:
    return SimpleNamespace(id=tag_id, group_code=group, name=name, prompt_text=prompt)


def test_complete_visual_tags_fills_missing_groups_only():
    enabled = [
        _tag("c1", "camera", "推近", "镜头缓慢推近。"),
        _tag("c2", "camera", "横移", "镜头平稳横移。"),
        _tag("r1", "rhythm", "舒缓", "节奏舒缓。"),
        _tag("l1", "light", "暖光", "暖色灯光。"),
        _tag("m1", "mood", "安静", "氛围安静。"),
        _tag("a1", "audio", "钢琴", ""),
    ]
    selected = [{"id": "c1", "group_code": "camera", "name": "推近", "prompt_text": "镜头缓慢推近。"}]
    final, filled = complete_visual_tags(enabled, selected, rng=random.Random(7))
    assert [item["id"] for item in final if item["group_code"] == "camera"] == ["c1"]
    assert {item["group_code"] for item in filled} == {"rhythm", "light", "mood"}
    assert all(item["group_code"] != "audio" for item in final)
    assert len(final) == 4


def test_complete_visual_tags_fills_all_when_empty():
    enabled = [
        _tag("c1", "camera", "推近", "镜头缓慢推近。"),
        _tag("r1", "rhythm", "舒缓", "节奏舒缓。"),
        _tag("l1", "light", "暖光", "暖色灯光。"),
        _tag("m1", "mood", "安静", "氛围安静。"),
    ]
    final, filled = complete_visual_tags(enabled, [], rng=random.Random(1))
    assert len(final) == 4
    assert len(filled) == 4
    assert {item["group_code"] for item in final} == {"camera", "rhythm", "light", "mood"}


def test_append_auto_tag_prompts_skips_existing_sentences():
    prompt = "使用参考图片。\n节奏舒缓。"
    auto = [
        {"prompt_text": "节奏舒缓。"},
        {"prompt_text": "暖色灯光。"},
        {"prompt_text": ""},
    ]
    assert append_auto_tag_prompts(prompt, auto) == "使用参考图片。\n节奏舒缓。\n暖色灯光。"
