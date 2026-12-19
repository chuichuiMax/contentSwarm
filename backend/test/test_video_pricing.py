from yuxi.video.pricing import quote_video_points, resolve_point_rates
from yuxi.video.service import job_wants_cover
from yuxi.video.wan_client import (
    build_image_media,
    build_reference_payload,
    image_data_url,
    video_endpoint,
    wan_can_fetch,
    without_cover_only_reference,
)


def test_quote_uses_platform_rate_per_second_and_adds_music_and_cover_once():
    standard = quote_video_points(
        seconds=5,
        rate_per_second=6.552,
        count=1,
        audio_points=8,
        with_audio=False,
        cover_points=8,
        with_cover=True,
    )
    prime = quote_video_points(
        seconds=5,
        rate_per_second=13.104,
        count=1,
        audio_points=8,
        with_audio=True,
        cover_points=8,
        with_cover=True,
    )
    assert standard == 40.76
    without_cover = quote_video_points(
        seconds=5,
        rate_per_second=6.552,
        count=1,
        audio_points=8,
        with_audio=False,
        cover_points=8,
        with_cover=False,
    )
    assert without_cover == 32.76
    assert job_wants_cover({"cover": {"enabled": True, "title": "标题", "subtitle": "副标题"}})
    assert not job_wants_cover({"cover": {"enabled": False, "title": "标题", "subtitle": "副标题"}})
    assert job_wants_cover({"cover": {"title": "标题", "subtitle": "副标题"}})
    assert prime == 81.52
    assert resolve_point_rates("wan3.0-video", {})["1080P"] == 14.112
    assert resolve_point_rates("wan3.0-video-prime", {})["720P"] == 13.104
    assert resolve_point_rates("wan3.0-video", {"720P": 1})["720P"] == 1
    assert resolve_point_rates("custom-model", {})["480P"] == 3.024


def test_video_endpoint_keeps_aliyun_and_uses_keenlight_base():
    aliyun = video_endpoint(
        provider="wan",
        workspace_id="ws_demo",
        region="cn-beijing",
        base_url="",
        path="/api/v1/tasks/task_1",
    )
    gateway = video_endpoint(
        provider="keenlight",
        workspace_id="",
        region="",
        base_url="http://8.136.134.29:18080/wan/",
        path="/api/v1/services/aigc/video-generation/video-synthesis",
    )
    assert aliyun == "https://ws_demo.cn-beijing.maas.aliyuncs.com/api/v1/tasks/task_1"
    assert gateway == "http://8.136.134.29:18080/wan/api/v1/services/aigc/video-generation/video-synthesis"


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


def test_wan_reference_payload_can_enable_model_audio():
    media = build_image_media([("reference", "https://example.com/a.jpg")])
    payload = build_reference_payload(
        model_name="wan3.0-video",
        prompt="有声",
        media=media,
        duration=5,
        ratio="9:16",
        resolution="720P",
        audio=True,
    )
    assert payload["parameters"]["audio"] is True


def test_first_and_last_frame_cannot_mix_with_reference_images():
    frames = build_image_media([("last", "https://example.com/end.jpg"), ("first", "https://example.com/start.jpg")])
    assert [item["type"] for item in frames] == ["first_frame", "last_frame"]
    try:
        build_image_media([("first", "https://example.com/a.jpg"), ("reference", "https://example.com/b.jpg")])
    except ValueError as exc:
        assert "不能和参考图" in str(exc)
    else:
        raise AssertionError("mixed frame and reference images should be rejected")


def test_cover_only_image_is_left_out_of_frame_request():
    items = [
        ("reference", "https://example.com/cover.jpg"),
        ("first", "https://example.com/start.jpg"),
        ("last", "https://example.com/end.jpg"),
    ]
    media = build_image_media(without_cover_only_reference(items, cover_index=0))
    assert [item["type"] for item in media] == ["first_frame", "last_frame"]
    kept = without_cover_only_reference(
        [("first", "https://example.com/start.jpg"), ("reference", "https://example.com/b.jpg")],
        cover_index=0,
    )
    assert [role for role, _url in kept] == ["first", "reference"]


def test_private_minio_url_is_not_sent_to_wan():
    assert wan_can_fetch("http://minio:9000/image/a.webp?X-Amz-Algorithm=AWS4") is False
    assert wan_can_fetch("https://bucket.oss-cn-beijing.aliyuncs.com/a.webp") is True
    url = image_data_url(b"webp", "image.webp")
    assert url.startswith("data:image/webp;base64,")
