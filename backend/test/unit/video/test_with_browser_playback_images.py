from unittest.mock import patch

from yuxi.storage.postgres.models_video import VideoJob
from yuxi.video.service import with_browser_playback


def test_video_job_to_dict_includes_images():
    job = VideoJob(
        id="vjob_test",
        batch_id="vbatch_test",
        owner_uid="u1",
        status="queued",
        points=1,
        model_id="vm_1",
        request_json={
            "prompt": "p",
            "image_ids": ["img_1"],
            "images": [
                {
                    "id": "img_1",
                    "asset_id": "cca_1",
                    "role": "reference",
                    "bucket_name": "image",
                    "object_name": "a.webp",
                }
            ],
        },
        result_json={},
        progress=0,
    )
    payload = job.to_dict()
    assert payload["image_ids"] == ["img_1"]
    assert payload["images"][0]["id"] == "img_1"
    assert payload["images"][0]["bucket_name"] == "image"


def test_with_browser_playback_adds_image_urls():
    job = {
        "id": "vjob_test",
        "images": [
            {
                "id": "img_1",
                "role": "first",
                "bucket_name": "image",
                "object_name": "a.webp",
            },
            {
                "id": "img_2",
                "role": "reference",
                "bucket_name": "image",
                "object_name": "b.webp",
            },
        ],
        "result": {},
    }
    with patch(
        "yuxi.video.service.browser_playback_url",
        side_effect=lambda bucket, obj, days=7: f"https://cdn/{bucket}/{obj}",
    ):
        payload = with_browser_playback(job)
    assert payload["images"][0]["playback_url"] == "https://cdn/image/a.webp"
    assert payload["images"][1]["playback_url"] == "https://cdn/image/b.webp"


def test_with_browser_playback_skips_failed_image_url():
    job = {
        "id": "vjob_test",
        "images": [
            {
                "id": "img_bad",
                "role": "reference",
                "bucket_name": "image",
                "object_name": "bad.webp",
            },
            {
                "id": "img_ok",
                "role": "reference",
                "bucket_name": "image",
                "object_name": "ok.webp",
            },
        ],
        "result": {},
    }

    def _url(bucket, obj, days=7):
        del days
        if obj == "bad.webp":
            raise RuntimeError("sign failed")
        return f"https://cdn/{bucket}/{obj}"

    with patch("yuxi.video.service.browser_playback_url", side_effect=_url):
        payload = with_browser_playback(job)
    assert "playback_url" not in payload["images"][0]
    assert payload["images"][1]["playback_url"] == "https://cdn/image/ok.webp"


def test_with_browser_playback_adds_talking_case_image_urls():
    job = {
        "id": "vjob_talking",
        "case_images": [
            {
                "id": "img_case",
                "bucket_name": "image",
                "object_name": "case.webp",
            }
        ],
        "portrait": {
            "id": "img_face",
            "bucket_name": "image",
            "object_name": "face.webp",
        },
        "result": {},
    }
    with patch(
        "yuxi.video.service.browser_playback_url",
        side_effect=lambda bucket, obj, days=7: f"https://cdn/{bucket}/{obj}",
    ):
        payload = with_browser_playback(job)
    assert payload["case_images"][0]["playback_url"] == "https://cdn/image/case.webp"
    assert payload["portrait"]["playback_url"] == "https://cdn/image/face.webp"
