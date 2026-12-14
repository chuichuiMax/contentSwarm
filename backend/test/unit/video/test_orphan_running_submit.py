from types import SimpleNamespace

from yuxi.video.worker import _is_orphan_running


def test_orphan_running_detects_interrupted_submit():
    assert _is_orphan_running(SimpleNamespace(status="running", provider_task_id=None, progress=10))
    assert _is_orphan_running(SimpleNamespace(status="running", provider_task_id="", progress=0))
    assert not _is_orphan_running(
        SimpleNamespace(status="running", provider_task_id="task-1", progress=10)
    )
    assert not _is_orphan_running(SimpleNamespace(status="queued", provider_task_id=None, progress=0))
    assert not _is_orphan_running(SimpleNamespace(status="running", provider_task_id=None, progress=40))
