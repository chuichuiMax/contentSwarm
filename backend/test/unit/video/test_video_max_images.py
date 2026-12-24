"""视频生产参考图上限。"""

from yuxi.video.service import max_images_for_durations
from yuxi.video.talking import talking_max_cases_for_durations


def test_free_creation_image_limit_follows_three_seconds_per_image():
    assert max_images_for_durations([5, 15, 25], model_name="happywan") == 8
    assert max_images_for_durations([5, 15, 25, 35], model_name="happywan") == 11
    assert max_images_for_durations([45], model_name="happywan") == 15
    assert max_images_for_durations([45], model_name="wan3.0-video-prime") == 10


def test_talking_case_limit_follows_four_seconds_per_image():
    assert talking_max_cases_for_durations([5, 15, 25], model_name="happywan") == 6
    assert talking_max_cases_for_durations([5, 15, 25, 35], model_name="happywan") == 8
    assert talking_max_cases_for_durations([45], model_name="happywan") == 11
    assert talking_max_cases_for_durations([45], model_name="wan3.0-video-prime") == 10
