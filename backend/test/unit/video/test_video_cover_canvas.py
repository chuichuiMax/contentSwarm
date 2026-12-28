"""视频封面 9:16 提示词校正，以及出图后的文字越界检查。"""

from yuxi.video.cover_overflow import overflowing_cover_texts, scaled_cover_font_sizes
from yuxi.video.service import normalize_video_cover_prompt, video_cover_font_sizes


def test_normalize_video_cover_prompt_rewrites_three_by_four_canvas():
    text = normalize_video_cover_prompt(
        "以1080×1440px画布为基准，文字组可见范围参考位于y=625—815px附近。\n"
        "文字组整体在画布正中央显示，其可见边界的中心对齐x=540px、y=720px。\n"
        "左右安全边距不少于60px，文字连同投影的总宽不超过960px。"
        "超宽时适当缩小对应行字号，确保全部文字完整显示，不删字、不裁切、不换行。\n"
        "仅合理裁切适配3:4。\n"
        "仅输出一张1080×1440像素、3:4比例、完整不透明的小红书装修封面。\n"
        "第一行参考字号105—130px。"
    )
    assert "1080×1920" in text
    assert "9:16" in text
    assert "y=960px" in text
    assert "y=833—1087px" in text
    assert "130px" in text
    assert "820px" in text
    assert "再换行" in text
    assert "竖版视频封面" in text
    assert "72—96px" in text
    assert "1080×1440" not in text
    assert "3:4" not in text
    assert "不换行" not in text


def test_normalize_video_cover_prompt_caps_font_sizes_above_140():
    text = normalize_video_cover_prompt("主标题参考字号180px，副标题字号 48px。")
    assert "字号140px" in text
    assert "180px" not in text
    assert "48px" in text


def test_normalize_video_cover_prompt_leaves_unrelated_copy_alone():
    text = normalize_video_cover_prompt("竖版封面，保留装修主体，标题左右居中。")
    assert text == "竖版封面，保留装修主体，标题左右居中。"


def test_normalize_video_cover_prompt_keeps_left_align_inside_safe_zone():
    text = normalize_video_cover_prompt(
        "仅在画面左侧中上部叠加以下封面文字，样式严格统一：\n"
        "1. 主标题：白色粗体中文，两行，分别为「{标题第一行}」「{标题第二行}」，字号大、左对齐、笔画清晰锐利；\n"
        "4. 文字总宽度不超过画面左侧45%，不遮挡背景主体（人物/家具）。\n"
        "封面只允许出现两行文字，第一行字内容必须来自本次提供的封面标题。"
    )
    assert "文字安全区以内" in text
    assert "不要贴画布左边" in text
    assert "左边缘距画布左边不少于 18%" in text
    assert "没有换行时只画一行" in text
    assert "画面左侧45%" not in text
    assert "{标题第二行}" not in text
    assert "字号大、左对齐" not in text


def test_overflowing_cover_texts_flags_boxes_outside_safe_zone():
    blocks = [
        {
            "text": "贴边标题",
            "confidence": 0.99,
            "box": [[10, 400], [200, 400], [200, 480], [10, 480]],
        },
        {
            "text": "居中标题",
            "confidence": 0.99,
            "box": [[300, 860], [780, 860], [780, 960], [300, 960]],
        },
        {
            "text": "Hirun 鸿扬家装",
            "confidence": 0.99,
            "box": [[360, 1800], [720, 1800], [720, 1880], [360, 1880]],
        },
    ]
    overflows = overflowing_cover_texts(blocks, width=1080, height=1920)
    assert overflows == ["贴边标题"]


def test_overflow_scales_font_by_how_far_text_sticks_out():
    blocks = [
        {
            "text": "桂语林峰",
            "confidence": 0.99,
            "box": [[80, 400], [980, 400], [980, 540], [80, 540]],
        }
    ]
    next_title, next_subtitle = scaled_cover_font_sizes(
        blocks,
        width=1080,
        height=1920,
        title="桂语林峰\n优雅缤纷",
        subtitle="190㎡实景案例分享",
        title_px=140,
        subtitle_px=48,
    )
    assert next_title >= 40
    assert next_title < 140
    assert next_subtitle == 48


def test_short_title_outside_safe_zone_keeps_font_when_the_line_fits():
    blocks = [
        {
            "text": "桂语林峰",
            "confidence": 0.99,
            "box": [[20, 80], [420, 80], [420, 220], [20, 220]],
        }
    ]
    next_title, next_subtitle = scaled_cover_font_sizes(
        blocks,
        width=1080,
        height=1920,
        title="桂语林峰\n优雅缤纷",
        subtitle="190㎡实景案例分享",
        title_px=140,
        subtitle_px=48,
    )
    assert next_title == 140
    assert next_subtitle == 48


def test_overflow_below_40_is_not_kept_as_a_usable_size():
    blocks = [
        {
            "text": "桂语林峰",
            "confidence": 0.99,
            "box": [[0, 400], [1080, 400], [1080, 540], [0, 540]],
        }
    ]
    next_title, _next_subtitle = scaled_cover_font_sizes(
        blocks,
        width=1080,
        height=1920,
        title="桂语林峰",
        subtitle="案例分享",
        title_px=48,
        subtitle_px=40,
    )
    assert next_title < 40


def test_too_long_cover_line_calculates_below_40():
    title_px, _subtitle_px = video_cover_font_sizes(
        title="这是一行明显放不进安全区的超长封面主标题文字内容",
        subtitle="案例分享",
    )
    assert title_px < 40


def test_overflowing_cover_texts_ignores_low_confidence_noise():
    blocks = [
        {
            "text": "噪点",
            "confidence": 0.2,
            "box": [[0, 0], [40, 0], [40, 20], [0, 20]],
        }
    ]
    assert overflowing_cover_texts(blocks, width=1080, height=1920) == []
