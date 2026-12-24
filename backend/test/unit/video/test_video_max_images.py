"""视频生产参考图上限。"""

from yuxi.video.service import MAX_IMAGES
from yuxi.video.talking import MAX_TALKING_CASES


def test_video_production_allows_eight_reference_images():
    assert MAX_IMAGES == 8
    assert 1 <= 8 <= MAX_IMAGES
    assert not 1 <= 9 <= MAX_IMAGES


def test_talking_case_images_allow_six():
    assert MAX_TALKING_CASES == 6
    assert 1 <= 6 <= MAX_TALKING_CASES
    assert not 1 <= 7 <= MAX_TALKING_CASES
