from yuxi.storage.postgres.models_video import VideoSetting
from yuxi.video.qwen_image_client import (
    _connect_error_message,
    _endpoint,
    build_edit_payload,
    extract_image_bytes,
)
from yuxi.video.service import (
    bind_video_cover_copy,
    build_qwen_cover_prompt,
    cover_model_configured,
    lock_video_cover_copy,
    video_cover_font_limits,
    video_cover_font_sizes,
    video_cover_text_safe_zone,
)


def test_endpoint_uses_workspace_region_host():
    assert (
        _endpoint("llm-demo", "cn-beijing")
        == "https://llm-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/images/generations"
    )


def test_connect_error_message_for_dns_failure():
    message = _connect_error_message(
        OSError("[Errno -5] No address associated with hostname"),
        "https://llm-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/images/generations",
    )
    assert "无法解析阿里云封面服务域名" in message
    assert "llm-demo.cn-beijing.maas.aliyuncs.com" in message


def test_cover_model_configured_requires_all_fields():
    setting = VideoSetting(
        id="default",
        cover_model_name="qwen-image-3.0",
        cover_workspace_id="ws_demo",
        cover_api_key="sk-demo",
        cover_region="cn-beijing",
    )
    assert cover_model_configured(setting) is True
    setting.cover_api_key = ""
    assert cover_model_configured(setting) is False


def test_build_edit_payload_uses_openai_size_separator():
    payload = build_edit_payload(
        model_name="qwen-image-3.0",
        prompt="画封面",
        image_data_url_value="data:image/png;base64,abc",
        size="1080*1920",
    )
    assert payload["model"] == "qwen-image-3.0"
    assert payload["size"] == "1080x1920"
    assert payload["response_format"] == "b64_json"
    assert payload["watermark"] is False
    assert "watermark" in payload["negative_prompt"]
    assert payload["image"].startswith("data:image/png;base64,")


def test_extract_image_bytes_from_b64_json():
    raw = extract_image_bytes({"data": [{"b64_json": "aGVsbG8="}]})
    assert raw == b"hello"


def test_build_qwen_cover_prompt_includes_titles():
    text = build_qwen_cover_prompt(
        prompt_body="竖版封面，保留装修主体",
        title="主标题\n第二行",
        subtitle="副标题说明",
    )
    assert "竖版封面，保留装修主体" in text
    assert text.index("竖版封面，保留装修主体") < text.index("主标题\n第二行")
    assert "主标题\n第二行" in text
    assert "副标题说明" in text
    assert "不要在画面任何位置新增 Logo" in text
    assert "横向 12%–88%" in text
    assert "不得贴边、贴顶、贴底" in text
    assert "【字号】" in text
    assert "最大 140 号" in text
    assert "最大不超过 140px" in text
    assert "不要因此放弃出图" in text


def test_build_qwen_cover_prompt_rewrites_leftover_three_by_four_canvas():
    text = build_qwen_cover_prompt(
        prompt_body="仅输出一张1080×1440像素、3:4比例、完整不透明的小红书装修封面。",
        title="主标题",
        subtitle="副标题",
    )
    assert "1080×1920" in text
    assert "9:16" in text
    assert "1080×1440" not in text
    assert "3:4" not in text
    assert "竖版视频封面" in text


def test_bind_video_cover_copy_replaces_hardcoded_sample_and_placeholders():
    bound = bind_video_cover_copy(
        "字体风格：思源宋体。\n"
        "文案内容为“长沙润府236㎡，现代雅致案例分享”，严格分为两行显示：\n"
        "第一行主标题大字：长沙润府236㎡\n"
        "第二行副标题小字：现代雅致案例分享\n"
        "面积统一写为“236㎡”，不重复添加单位。\n"
        "第一行“长沙润府236㎡”参考字号105px；第二行“现代雅致案例分享”参考字号40px。\n"
        "主标题两行分别为「{标题第一行}」「{标题第二行}」。",
        title="洋湖天序\n120㎡",
        subtitle="预约参观工地",
    )
    assert "长沙润府" not in bound
    assert "236㎡" not in bound
    assert "现代雅致案例分享" not in bound
    assert "洋湖天序\n120㎡" in bound
    assert "预约参观工地" in bound
    assert "「洋湖天序」「120㎡」" in bound
    assert "面积、数字和单位按封面标题、副标题原文绘制" in bound


def test_bind_video_cover_copy_drops_empty_second_title_line():
    bound = bind_video_cover_copy(
        "主标题：白色粗体中文，两行，分别为「{标题第一行}」「{标题第二行}」，左对齐。",
        title="润府180㎡",
        subtitle="侘寂风",
    )
    assert "「润府180㎡」" in bound
    assert "「」" not in bound


def test_lock_video_cover_copy_keeps_user_title_after_video_prompt():
    text = lock_video_cover_copy(
        "第一行主标题大字：长沙润府236㎡\n第二行副标题小字：现代雅致案例分享",
        title="洋湖天序120㎡",
        subtitle="现代雅致实景案例分享",
    )
    assert "长沙润府" not in text
    assert text.endswith("封面副标题：\n现代雅致实景案例分享")
    assert "封面主标题：\n洋湖天序120㎡" in text


def test_video_cover_text_safe_zone_accounts_for_image2_side_crop():
    text = video_cover_text_safe_zone(generated_size="1024x1536", output_size="1080x1920")
    assert "1024×1536" in text
    assert "1080×1920" in text
    assert "左右各裁掉约 8% 宽度" in text
    assert "横向 18%–82%" in text
    assert "纵向 12%–88%" in text
    assert "不得贴边" in text


def _subtitle_font_cap(text: str) -> int:
    import re

    match = re.search(r"副标题按 [\d.]+ 个汉字宽计算，字号按 (\d+)px 绘制", text)
    assert match is not None
    return int(match.group(1))


def _title_font_cap(text: str) -> int:
    import re

    match = re.search(r"主标题单行按 [\d.]+ 个汉字宽计算，字号按 (\d+)px 绘制", text)
    assert match is not None
    return int(match.group(1))


def test_short_cover_title_font_cap_is_140():
    text = video_cover_font_limits(title="雅致", subtitle="案例")
    assert _title_font_cap(text) == 140
    assert "按最大 140 号绘制" in text


def test_long_cover_copy_gets_a_smaller_font_cap_than_short_copy():
    short = video_cover_font_limits(title="雅致", subtitle="案例")
    long = video_cover_font_limits(
        title="半山壹号现代雅致案例分享",
        subtitle="190㎡大平层实景案例分享，把工艺和预算一次讲清楚",
    )
    assert _title_font_cap(short) == 140
    assert _title_font_cap(long) < _title_font_cap(short)
    assert _title_font_cap(long) >= 40
    assert _title_font_cap(long) != 40
    assert _subtitle_font_cap(short) == 48
    assert _subtitle_font_cap(long) < _subtitle_font_cap(short)
    assert "按超出比例缩小字号" in long
    assert "以本段字号为准" in long


def test_cover_font_size_follows_line_width_instead_of_dropping_to_40():
    title_px, subtitle_px = video_cover_font_sizes(
        title="半山壹号现代雅致案例分享",
        subtitle="案例分享",
    )
    assert 40 < title_px < 140
    assert subtitle_px == 48


def test_video_cover_text_safe_zone_keeps_inner_margin_on_same_size():
    text = video_cover_text_safe_zone(generated_size="1080x1920", output_size="1080x1920")
    assert "横向 12%–88%" in text
    assert "纵向 12%–88%" in text
    assert "不得贴边" in text
