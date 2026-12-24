"""口播提示词占位符和字数。"""

import pytest
from fastapi import HTTPException

from yuxi.video.subtitles import subtitle_windows_from_weights
from yuxi.video.talking import (
    _talking_subtitle,
    ending_hold_text,
    require_own_voice_text_limit,
    script_timing,
    portrait_voice_label,
    shot_weights,
    space_label,
    storyboard_subtitle_cues,
    talking_narration_limit,
    talking_script_limit,
    talking_style_script_rule,
    talking_style_text,
    with_talking_style_prompt,
)
from yuxi.video.talking_prompts import (
    PRESENCE_LIKENESS,
    PRESENCE_VOICEOVER,
    SEED_NARRATION,
    SEED_SCRIPT,
    SEED_VIDEO,
    render_talking_prompt,
    shot_mapping,
    validate_talking_prompt,
)


def test_storyboard_limit_is_1800():
    assert talking_script_limit(15, 1) == 1800
    assert talking_script_limit(15, 2) == 1800
    assert talking_narration_limit(15) == 120


def test_own_voice_narration_limit_fits_cloned_speech():
    assert talking_narration_limit(12) == 96
    assert talking_narration_limit(12, own_voice=True) == 40
    assert talking_narration_limit(15, own_voice=True) == 52
    assert talking_narration_limit(25, own_voice=True) == 92


def test_own_voice_text_over_limit_is_rejected():
    require_own_voice_text_limit("客餐厅光线很好，住起来轻松。", 12)
    long_text = (
        "客餐厅以轻奢法式风格呈现，水晶吊灯与绿植共筑优雅氛围。"
        "过渡区黑金大理石台面成为视觉焦点，精致而不张扬。"
        "开放式布局搭配弧形吊顶与金属元素，通透且高级。"
    )
    with pytest.raises(HTTPException) as exc:
        require_own_voice_text_limit(long_text, 12)
    assert "40" in str(exc.value.detail)
    assert "缩短后再生成" in str(exc.value.detail)


def test_voiceover_prompt_fills_duration_and_storyboard():
    storyboard = "镜1｜约8秒\n画面：奶油风客厅缓推\n台词：弧形沙发最出彩"
    prompt = render_talking_prompt(
        SEED_VIDEO[PRESENCE_VOICEOVER],
        {"时长": "15", "镜头对应": shot_mapping(2, use_likeness=False), "分镜": storyboard},
    )
    assert "15秒" in prompt
    assert "分镜" in prompt
    assert "画外音" in prompt
    assert "不要出现讲解人" in prompt
    assert "镜1对应图1" in prompt
    assert "古琴" in prompt
    assert "青年男性" not in prompt
    assert "{分镜}" not in prompt
    assert storyboard in prompt


def test_likeness_prompt_uses_portrait_voice_and_every_shot():
    storyboard = "镜1｜约3秒\n画面：人物正对镜头\n台词：带你看这套奶油风住宅"
    prompt = render_talking_prompt(
        SEED_VIDEO[PRESENCE_LIKENESS],
        {
            "时长": "15",
            "声线": "中年男性声音",
            "镜头对应": shot_mapping(1, use_likeness=True),
            "分镜": storyboard,
        },
    )
    assert "15秒" in prompt
    assert "25秒" not in prompt
    assert "黑色西装" not in prompt
    assert "全片唯一出镜人物" in prompt
    assert "所有镜头都由这个人亲自出镜讲解" in prompt
    assert "不使用图1原来的背景" in prompt
    assert "镜1用图1的人物在图2的空间里开场，镜2仍是这个人在图2的空间里讲解" in prompt
    assert "中年男性声音" in prompt
    assert "青年男性" not in prompt
    assert "嘴唇动作与中文台词精准同步" in prompt
    assert "画外旁白" in prompt
    assert "纯空间空镜" in prompt
    assert "身体不能穿过家具、墙面或台面" in prompt
    assert "不要从沙发上走过" in prompt
    assert "古琴" not in prompt
    assert storyboard in prompt


def test_likeness_copy_introduces_the_house_and_voiceover_has_no_host():
    assert "亲口介绍房屋" in SEED_NARRATION[PRESENCE_LIKENESS]
    assert "不要写画外音" in SEED_NARRATION[PRESENCE_LIKENESS]
    assert "推开这扇门" in SEED_NARRATION[PRESENCE_LIKENESS]
    assert "推开这扇门" in SEED_NARRATION[PRESENCE_VOICEOVER]
    assert "每一个镜头都由这个人" in SEED_SCRIPT[PRESENCE_LIKENESS]
    assert "不要没有人的空镜" in SEED_SCRIPT[PRESENCE_LIKENESS]
    assert "绕开沙发、茶几、桌椅和柜子" in SEED_SCRIPT[PRESENCE_LIKENESS]
    assert "不要从家具或墙里穿过去" in SEED_SCRIPT[PRESENCE_LIKENESS]
    assert "身体不能穿过家具、墙面或台面" in SEED_VIDEO[PRESENCE_LIKENESS]
    assert "不要从沙发上走过" in SEED_VIDEO[PRESENCE_LIKENESS]
    assert "讲解语速稍快、连贯" in SEED_VIDEO[PRESENCE_LIKENESS]
    assert "绕开沙发" not in SEED_SCRIPT[PRESENCE_VOICEOVER]
    assert "身体不能穿过家具" not in SEED_VIDEO[PRESENCE_VOICEOVER]
    assert "不要写讲解人出镜" in SEED_NARRATION[PRESENCE_VOICEOVER]
    assert "没有出镜人" in SEED_SCRIPT[PRESENCE_VOICEOVER]


def test_narration_and_script_do_not_talk_about_image_order():
    assert "第一张" in SEED_NARRATION[PRESENCE_LIKENESS]
    assert "这张图片" in SEED_SCRIPT[PRESENCE_VOICEOVER]


def test_voice_token_follows_the_portrait_label():
    prompt = render_talking_prompt(
        SEED_VIDEO[PRESENCE_LIKENESS],
        {
            "时长": "10",
            "声线": "青年女性声音",
            "镜头对应": shot_mapping(1, use_likeness=True),
            "分镜": "镜1",
        },
    )
    assert "青年女性声音" in prompt
    assert "青年男性" not in prompt
    plain = render_talking_prompt(
        SEED_VIDEO[PRESENCE_VOICEOVER],
        {"时长": "10", "镜头对应": shot_mapping(1, use_likeness=False), "分镜": "镜1"},
    )
    assert "青年男性" not in plain
    assert portrait_voice_label("看起来是青年女性。") == "青年女性"
    with pytest.raises(ValueError):
        portrait_voice_label("无法判断")


def test_prompt_needs_a_case_image():
    with pytest.raises(ValueError):
        shot_mapping(0, use_likeness=False)


def test_voiceover_video_prompt_rejects_voice_token():
    with pytest.raises(HTTPException) as exc:
        validate_talking_prompt(
            presence=PRESENCE_VOICEOVER,
            narration_prompt=SEED_NARRATION[PRESENCE_VOICEOVER],
            script_prompt=SEED_SCRIPT[PRESENCE_VOICEOVER],
            video_prompt=SEED_VIDEO[PRESENCE_VOICEOVER].replace("{时长}", "{声线}"),
        )
    assert "声线" in exc.value.detail


def test_space_subtitles_replace_storyboard_lines():
    script = "镜1｜约3秒\n台词：带你看这套房子\n镜2｜约6秒\n台词：客厅沙发\n镜3｜约6秒\n台词：主卧采光"
    subtitle = _talking_subtitle(script, ["客厅", "主卧"], use_likeness=True, enabled=True)
    assert subtitle["lines"] == ["客厅", "主卧"]
    assert subtitle["weights"] == [9.0, 6.0]
    assert "带你看" not in subtitle["text"]
    assert subtitle["style"]["layout"] == "dot-center"
    voice = _talking_subtitle(script, ["客厅", "主卧"], use_likeness=False, enabled=True)
    assert voice["lines"] == ["客厅", "主卧"]
    assert voice["weights"] == [3.0, 6.0]
    plain = _talking_subtitle(script, ["客厅", "主卧"], use_likeness=False, enabled=False)
    assert plain["lines"] == []
    skipped = _talking_subtitle(script, ["客厅", ""], use_likeness=False, enabled=True)
    assert skipped["enabled"] is False
    assert skipped["requested"] is True
    assert skipped["skip_reason"] == "有案例图没有识别出空间，未加字幕"
    assert skipped["lines"] == []


def test_same_space_name_stays_one_subtitle():
    same = _talking_subtitle(
        "镜1｜约3秒\n台词：开场\n镜2｜约6秒\n台词：甲\n镜3｜约6秒\n台词：乙",
        ["客厅", "客厅"],
        use_likeness=True,
        enabled=True,
    )
    assert same["lines"] == ["客厅"]
    assert same["weights"] == [15.0]
    split = _talking_subtitle(
        "镜1｜约5秒\n台词：a\n镜2｜约5秒\n台词：b\n镜3｜约5秒\n台词：c",
        ["客厅", "主卧", "客厅"],
        use_likeness=False,
        enabled=True,
    )
    assert split["lines"] == ["客厅", "主卧", "客厅"]
    assert split["weights"] == [5.0, 5.0, 5.0]


def test_ten_second_video_keeps_an_ending_hold():
    note = ending_hold_text(10)
    assert "最后约2秒" in note
    assert "不要在说话或迈步中途切断" in note
    assert "最后约2秒" in ending_hold_text(15)
    assert "最后约2秒" in ending_hold_text(30)
    timing = script_timing(10, 1, use_likeness=True)
    assert "镜1约3秒" in timing
    assert "每镜约5秒" in timing
    assert "最后约2秒" in timing
    longer = script_timing(15, 1, use_likeness=False)
    assert "每镜约13秒" in longer
    assert "最后约2秒" in longer


def test_space_name_comes_from_the_vision_line():
    assert space_label("空间：客厅\n风格：奶油风\n亮点：弧形沙发") == "客厅"
    assert space_label("空间名：主卧\n空间：带飘窗的主卧\n风格：现代") == "主卧"
    assert space_label("这间奶油风客厅，弧形沙发最出彩") == "客厅"
    assert space_label("客餐厅") == "客餐厅"
    assert shot_weights("镜1｜约3秒\n台词：开场\n镜2｜约7秒\n台词：客厅", 3) == [3.0, 7.0, 1.0]


def test_storyboard_lines_share_time_by_shot_length():
    script = "镜1｜约3秒\n画面：人物正对镜头\n台词：带你看这套房子\n镜2｜约7秒\n画面：客厅缓推\n台词：弧形沙发最出彩"
    cues = storyboard_subtitle_cues(script)
    assert cues == [("带你看这套房子", 3.0), ("弧形沙发最出彩", 7.0)]
    assert subtitle_windows_from_weights([3, 7], 10) == [(0.0, 3.0), (3.0, 10.0)]
    assert storyboard_subtitle_cues("只有旁白没有台词") == []


def test_talking_style_text_keeps_tag_prompt_sentences():
    text = talking_style_text(
        [
            {"prompt_text": "镜头缓慢推近主体，保持画面稳定。"},
            {"prompt_text": "节奏舒缓，镜头停留更久。"},
            {"prompt_text": "镜头缓慢推近主体，保持画面稳定。"},
            {"prompt_text": ""},
        ]
    )
    assert text == "镜头缓慢推近主体，保持画面稳定。\n节奏舒缓，镜头停留更久。"


def test_talking_style_goes_into_storyboard_and_video_prompt():
    style = "镜头平稳横向移动，展示空间关系。\n以自然光为主，明暗过渡柔和。"
    rule = talking_style_script_rule(style)
    assert "每一镜的画面按下面风格写" in rule
    assert "台词仍只介绍房屋" in rule
    assert "不要切得太碎" in rule
    assert "人物绕开家具，不要穿模" in rule
    assert style in rule
    prompt = with_talking_style_prompt("生成一条12秒口播。\n{分镜}", style)
    assert prompt.startswith("生成一条12秒口播。")
    assert "全片画面按下面风格拍摄" in prompt
    assert "空间、材质和家具仍以参考图为准" in prompt
    assert "身体不能穿过沙发、茶几或墙" in prompt
    assert style in prompt
    assert with_talking_style_prompt("原提示词", "") == "原提示词"
    assert talking_style_script_rule("") == ""


def test_likeness_video_prompt_requires_voice_token():
    with pytest.raises(HTTPException) as exc:
        validate_talking_prompt(
            presence=PRESENCE_LIKENESS,
            narration_prompt=SEED_NARRATION[PRESENCE_LIKENESS],
            script_prompt=SEED_SCRIPT[PRESENCE_LIKENESS],
            video_prompt=SEED_VIDEO[PRESENCE_LIKENESS].replace("{声线}", "青年男声"),
        )
    assert "声线" in exc.value.detail
