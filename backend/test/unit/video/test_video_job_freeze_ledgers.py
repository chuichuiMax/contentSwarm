"""视频任务结算时跳过封面重试冻结记录。"""

from types import SimpleNamespace

from yuxi.video.service import video_job_freeze_ledgers


def test_video_job_freeze_ledgers_skips_cover_retry():
    talking = SimpleNamespace(detail_json={"kind": "talking"}, points=44.29)
    retry = SimpleNamespace(detail_json={"kind": "cover_retry"}, points=8)
    plain = SimpleNamespace(detail_json={}, points=20)

    assert video_job_freeze_ledgers([talking, retry, plain]) == [talking, plain]
