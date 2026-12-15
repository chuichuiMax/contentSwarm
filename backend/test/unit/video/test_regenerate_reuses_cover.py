from yuxi.video.service import _reusable_cover_result


def test_reusable_cover_requires_succeeded_asset():
    assert _reusable_cover_result({"status": "queued"}) is None
    assert _reusable_cover_result({"status": "succeeded", "asset_id": "a"}) is None
    cover = _reusable_cover_result(
        {
            "status": "succeeded",
            "asset_id": "cca_1",
            "bucket_name": "content-covers",
            "object_name": "a.png",
            "playback_url": "http://x/a.png",
            "provider": "qwen-image",
        }
    )
    assert cover is not None
    assert cover["status"] == "succeeded"
    assert cover["reused"] is True
    assert cover["asset_id"] == "cca_1"
