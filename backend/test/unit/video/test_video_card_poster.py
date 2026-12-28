"""视频列表卡片封面优先，没有封面时用第一张参考图。"""

from yuxi.video.service import card_poster_url


def test_card_poster_prefers_ready_cover():
    assert (
        card_poster_url(
            {
                "result": {"cover": {"status": "succeeded", "playback_url": "https://example/cover"}},
                "images": [{"playback_url": "https://example/img"}],
            }
        )
        == "https://example/cover"
    )


def test_card_poster_falls_back_to_first_reference_image():
    assert (
        card_poster_url(
            {
                "result": {"cover": {"status": "failed"}},
                "images": [{"playback_url": "https://example/img1"}, {"playback_url": "https://example/img2"}],
            }
        )
        == "https://example/img1"
    )
