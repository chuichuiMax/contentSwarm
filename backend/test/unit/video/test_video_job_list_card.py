"""视频列表卡片不带回详情字段。"""

from yuxi.video.service import job_card_payload


def test_job_card_payload_keeps_list_fields_and_drops_detail():
    card = job_card_payload(
        {
            "id": "vjob_1",
            "status": "succeeded",
            "progress": 100,
            "points": 15,
            "kind": "talking",
            "creation_mode": "口播视频",
            "prompt": "",
            "narration": "旁白",
            "script": "分镜",
            "images": [{"id": "img_1", "playback_url": "https://example/img"}],
            "case_images": [{"id": "img_1"}],
            "portrait": {"id": "img_2"},
            "subtitle": {"enabled": True, "lines": ["客厅"]},
            "options": {"duration": "10", "clarity": "480P"},
            "use_likeness": True,
            "use_own_voice": True,
            "with_audio": True,
            "result": {
                "bucket_name": "content-covers",
                "object_name": "video-results/vjob_1.mp4",
                "playback_url": "https://example/video",
                "cover": {
                    "status": "succeeded",
                    "bucket_name": "content-covers",
                    "object_name": "cover.png",
                    "playback_url": "https://example/cover",
                    "asset_id": "cca_1",
                },
            },
            "created_at": "2026-12-22T00:00:00",
            "updated_at": "2026-12-22T00:01:00",
            "creator_name": "管理员",
            "poster_url": "https://example/cover",
            "combo_name": "治愈慢推",
        }
    )

    assert card["script"] == "分镜"
    assert card["subtitle"] == {"enabled": True}
    assert card["result"]["playback_url"] == "https://example/video"
    assert card["result"]["cover"]["playback_url"] == "https://example/cover"
    assert card["poster_url"] == "https://example/cover"
    assert card["combo_name"] == "治愈慢推"
    assert card["use_own_voice"] is True
    assert "images" not in card
    assert "case_images" not in card
    assert "portrait" not in card
    assert "lines" not in card["subtitle"]
    assert "asset_id" not in card["result"]["cover"]
