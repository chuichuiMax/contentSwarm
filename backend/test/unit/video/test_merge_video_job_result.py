"""result_json 顶层合并：视频提交与封面任务不可互相覆盖。"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from yuxi.video.service import merge_video_job_result


@pytest.mark.asyncio
async def test_merge_video_job_result_uses_jsonb_concat():
    db = AsyncMock()
    job = MagicMock()
    db.get = AsyncMock(return_value=job)
    db.refresh = AsyncMock()
    db.execute = AsyncMock()

    await merge_video_job_result(db, "vjob_1", {"outbound": {"provider_task_id": "t1"}})

    assert db.execute.await_count == 1
    _stmt, params = db.execute.await_args.args[0], db.execute.await_args.args[1]
    sql = str(_stmt)
    assert "||" in sql
    assert "jsonb" in sql.lower()
    assert params["id"] == "vjob_1"
    assert json.loads(params["patch"]) == {"outbound": {"provider_task_id": "t1"}}
    db.refresh.assert_awaited_once_with(job, attribute_names=["result_json", "updated_at"])
