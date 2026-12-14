from yuxi.video.pricing import quote_video_points
from yuxi.video.wan_client import build_image_media, build_reference_payload, image_data_url, wan_can_fetch


def test_quote_multiplies_duration_and_clarity_then_adds_music_once():
    silent = quote_video_points(duration_points=20, clarity_points=12, count=2, audio_points=8, with_audio=False)
    with_music = quote_video_points(duration_points=20, clarity_points=12, count=2, audio_points=8, with_audio=True)
    assert silent == 64
    assert with_music == 72


def test_wan_reference_payload_is_silent_and_image_only():
    media = build_image_media([("reference", "https://example.com/a.jpg"), ("reference", "https://example.com/b.jpg")])
    payload = build_reference_payload(
        model_name="wan3.0-video",
        prompt="图1保持原空间",
        media=media,
        duration=5,
        ratio="9:16",
        resolution="720P",
    )
    assert payload["parameters"]["audio"] is False
    assert [item["type"] for item in payload["input"]["media"]] == ["reference_image", "reference_image"]
    assert [item["url"] for item in payload["input"]["media"]] == ["https://example.com/a.jpg", "https://example.com/b.jpg"]


def test_first_and_last_frame_cannot_mix_with_reference_images():
    frames = build_image_media([("last", "https://example.com/end.jpg"), ("first", "https://example.com/start.jpg")])
    assert [item["type"] for item in frames] == ["first_frame", "last_frame"]
    try:
        build_image_media([("first", "https://example.com/a.jpg"), ("reference", "https://example.com/b.jpg")])
    except ValueError as exc:
        assert "不能和参考图" in str(exc)
    else:
        raise AssertionError("mixed frame and reference images should be rejected")


def test_private_minio_url_is_not_sent_to_wan():
    assert wan_can_fetch("http://minio:9000/image/a.webp?X-Amz-Algorithm=AWS4") is False
    assert wan_can_fetch("https://bucket.oss-cn-beijing.aliyuncs.com/a.webp") is True
    url = image_data_url(b"webp", "image.webp")
    assert url.startswith("data:image/webp;base64,")
