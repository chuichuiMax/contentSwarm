"""未提交到视频模型的失败要退回冻结积分，并留下退回记录。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from yuxi.video import worker
from yuxi.video.service import COMPANY_OWNER, release_job_points


def _job(*, status="running", provider_task_id=None, kind="production", points=55):
    return SimpleNamespace(
        status=status,
        provider_task_id=provider_task_id,
        request_json={"kind": kind} if kind else {},
        error_message=None,
        progress=10,
        points=points,
        updated_at=None,
    )


def _session(job):
    class Session:
        async def get(self, model, key):
            del model, key
            return job

    @asynccontextmanager
    async def session_ctx():
        yield Session()

    return session_ctx


@pytest.mark.asyncio
async def test_fail_before_provider_submit_refunds_points(monkeypatch):
    job = _job()
    calls: list[tuple[str, str]] = []

    async def release(db, current, *, summary):
        del db
        calls.append(("release", summary))
        assert current is job

    async def charge(db, current, *, summary):
        del db, current, summary
        calls.append(("charge", "unexpected"))

    monkeypatch.setattr(worker.pg_manager, "get_async_session_context", _session(job))
    monkeypatch.setattr(worker, "release_job_points", release)
    monkeypatch.setattr(worker, "charge_job_points", charge)

    await worker._fail("vjob_1", "模型密钥或业务空间未配置")

    assert job.status == "failed"
    assert job.error_message == "模型密钥或业务空间未配置"
    assert calls == [("release", "视频生产失败，未提交模型，积分退回（55 分）")]


@pytest.mark.asyncio
async def test_fail_after_provider_submit_keeps_charge(monkeypatch):
    job = _job(provider_task_id="task-1", kind="talking")
    calls: list[tuple[str, str]] = []

    async def release(db, current, *, summary):
        del db, current, summary
        calls.append(("release", "unexpected"))

    async def charge(db, current, *, summary):
        del db
        calls.append(("charge", summary))
        assert current is job

    monkeypatch.setattr(worker.pg_manager, "get_async_session_context", _session(job))
    monkeypatch.setattr(worker, "release_job_points", release)
    monkeypatch.setattr(worker, "charge_job_points", charge)

    await worker._fail("vjob_1", "万相任务结束：FAILED")

    assert job.status == "failed"
    assert calls == [("charge", "口播视频失败，积分不退回（55 分）")]


@pytest.mark.asyncio
async def test_fail_prepare_still_refunds_points(monkeypatch):
    job = _job(status="preparing", kind="talking")
    calls: list[str] = []

    async def release(db, current, *, summary):
        del db
        calls.append(summary)
        assert current is job

    monkeypatch.setattr(worker.pg_manager, "get_async_session_context", _session(job))
    monkeypatch.setattr(worker, "release_job_points", release)

    await worker._fail_prepare("vjob_1", "有案例图没有识别出空间")

    assert job.status == "failed"
    assert job.request_json["prepare_stage"] == "failed"
    assert calls == ["口播准备失败，积分退回（55 分）"]


@pytest.mark.asyncio
async def test_release_job_points_writes_refund_record(monkeypatch):
    ledger = SimpleNamespace(status="frozen", summary="视频生产冻结 55 分", points=55.0, detail_json={})
    company = SimpleNamespace(frozen=55.0, balance=100.0)
    personal = SimpleNamespace(frozen=55.0, balance=20.0)
    job = SimpleNamespace(id="vjob_1", owner_uid="admin", points=55.0)

    class Result:
        def scalars(self):
            return self

        def all(self):
            return [ledger]

    class Session:
        async def execute(self, stmt):
            del stmt
            return Result()

        async def get(self, model, key):
            del model
            return personal if key == "admin" else None

        async def flush(self):
            return None

    async def account(db, owner_uid, *, create=True):
        del db, create
        assert owner_uid == COMPANY_OWNER
        return company

    monkeypatch.setattr("yuxi.video.service._account", account)

    await release_job_points(Session(), job, summary="视频生产失败，未提交模型，积分退回（55.0 分）")

    assert ledger.status == "released"
    assert ledger.summary == "视频生产失败，未提交模型，积分退回（55.0 分）"
    assert company.balance == 155.0
    assert company.frozen == 0.0
    assert personal.balance == 75.0
    assert personal.frozen == 0.0
