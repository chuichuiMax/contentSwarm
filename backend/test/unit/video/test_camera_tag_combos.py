"""标签组合按现有标签名组装，并覆盖运镜、节奏、光影和氛围。"""

from types import SimpleNamespace

from yuxi.video.service import (
    SEED_TAG_COMBOS,
    combo_covers_visual_groups,
    combo_tag_ids_by_name,
    match_combo_name,
    seed_combo_tag_ids,
)


def test_combo_tag_ids_follow_current_camera_tag_names():
    tags = [
        SimpleNamespace(id="t1", name="固定机位"),
        SimpleNamespace(id="t2", name="镜头缓慢推近"),
        SimpleNamespace(id="t3", name="平稳横移"),
    ]
    assert combo_tag_ids_by_name(tags, ("固定机位", "镜头缓慢推近")) == ["t1", "t2"]
    assert combo_tag_ids_by_name(tags, ("固定机位", "不存在")) == ["t1"]


def test_seed_tag_combos_cover_four_visual_groups():
    tags = [
        SimpleNamespace(id="c1", group_code="camera", name="固定机位"),
        SimpleNamespace(id="c2", group_code="camera", name="镜头缓慢推近"),
        SimpleNamespace(id="c3", group_code="camera", name="平稳横移"),
        SimpleNamespace(id="c4", group_code="camera", name="轻微环绕"),
        SimpleNamespace(id="c5", group_code="camera", name="低角度跟拍"),
        SimpleNamespace(id="c6", group_code="camera", name="手持微晃"),
        SimpleNamespace(id="c7", group_code="camera", name="俯拍缓慢下降"),
        SimpleNamespace(id="r1", group_code="rhythm", name="舒缓斩进"),
        SimpleNamespace(id="r2", group_code="rhythm", name="一镜到底"),
        SimpleNamespace(id="r3", group_code="rhythm", name="节奏轻快"),
        SimpleNamespace(id="r4", group_code="rhythm", name="慢动作定格"),
        SimpleNamespace(id="r5", group_code="rhythm", name="快切卡点"),
        SimpleNamespace(id="r6", group_code="rhythm", name="渐快收尾"),
        SimpleNamespace(id="l1", group_code="light", name="自然窗光"),
        SimpleNamespace(id="l2", group_code="light", name="明暗对比"),
        SimpleNamespace(id="l3", group_code="light", name="清晨柔光"),
        SimpleNamespace(id="l4", group_code="light", name="柔和棚拍光"),
        SimpleNamespace(id="l5", group_code="light", name="暖色夕照"),
        SimpleNamespace(id="l6", group_code="light", name="逆光轮廓"),
        SimpleNamespace(id="m1", group_code="mood", name="治愈安静"),
        SimpleNamespace(id="m2", group_code="mood", name="高级质感"),
        SimpleNamespace(id="m3", group_code="mood", name="生活烟火气"),
        SimpleNamespace(id="m4", group_code="mood", name="温馨居家"),
        SimpleNamespace(id="m5", group_code="mood", name="极简克制"),
        SimpleNamespace(id="m6", group_code="mood", name="电影感"),
    ]
    assert [combo for combo, _spec in SEED_TAG_COMBOS] == [
        "晨光治愈",
        "暖调高级",
        "电影叙事",
        "极简艺术",
        "沉浸纪实",
        "动感卡点",
    ]
    expected = {
        "晨光治愈": {
            "camera": ("镜头缓慢推近",),
            "rhythm": ("渐快收尾",),
            "light": ("清晨柔光",),
            "mood": ("温馨居家",),
        },
        "暖调高级": {
            "camera": ("轻微环绕",),
            "rhythm": ("节奏轻快",),
            "light": ("暖色夕照",),
            "mood": ("高级质感",),
        },
        "电影叙事": {
            "camera": ("平稳横移",),
            "rhythm": ("一镜到底", "渐快收尾"),
            "light": ("逆光轮廓",),
            "mood": ("电影感",),
        },
        "极简艺术": {
            "camera": ("俯拍缓慢下降",),
            "rhythm": ("节奏轻快",),
            "light": ("明暗对比",),
            "mood": ("极简克制",),
        },
        "沉浸纪实": {
            "camera": ("手持微晃",),
            "rhythm": ("节奏轻快",),
            "light": ("暖色夕照",),
            "mood": ("电影感",),
        },
        "动感卡点": {
            "camera": ("低角度跟拍",),
            "rhythm": ("快切卡点",),
            "light": ("明暗对比",),
            "mood": ("高级质感",),
        },
    }
    for name, spec in SEED_TAG_COMBOS:
        assert spec == expected[name]
        tag_ids = seed_combo_tag_ids(tags, spec)
        assert combo_covers_visual_groups(tags, tag_ids)
        groups = {tag.group_code for tag in tags if tag.id in tag_ids}
        assert groups == {"camera", "rhythm", "light", "mood"}


def test_match_combo_name_uses_exact_tag_ids():
    combos = [SimpleNamespace(name="晨光治愈", tag_ids=["c1", "r1", "l1", "m1"])]
    assert match_combo_name(combos, ["m1", "c1", "l1", "r1"]) == "晨光治愈"
    assert match_combo_name(combos, ["c1", "r1"]) == ""
    assert match_combo_name(combos, ["c1"], stored_name="暖调高级") == "暖调高级"
