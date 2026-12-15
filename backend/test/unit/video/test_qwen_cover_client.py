from yuxi.storage.postgres.models_video import VideoSetting
from yuxi.video.qwen_image_client import (
    _connect_error_message,
    _endpoint,
    build_edit_payload,
    extract_image_bytes,
)
from yuxi.video.service import build_qwen_cover_prompt, cover_model_configured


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
    assert "主标题\n第二行" in text
    assert "副标题说明" in text
    assert "不要在画面任何位置新增 Logo" in text
