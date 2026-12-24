"""内容生产选择开工时，任务保存应接受 CT08。"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import yuxi.services.content_service as content_service
from yuxi.content.schemas import ContentTaskUpdate


def _task(**overrides):
    data = {
        "id": "ct_start_work",
        "rule_version_id": "rules-v3",
        "industry_template_version_id": "industry-decoration-v3",
        "content_goal": "traffic",
        "content_type_code": "CT01",
        "persona_profile_version_id": None,
        "channel_profile_version_id": None,
        "runtime_config_snapshot_json": {
            "schema_version": 3,
            "creation_mode": "viral_rewrite",
            "strategy_mode": "direction_scoped",
        },
        "updated_by": None,
        "updated_at": None,
        "strategy_json": {},
        "current_stage": "brief",
    }
    data.update(overrides)
    task = SimpleNamespace(**data)
    task.to_dict = lambda: {"id": task.id, "content_type_code": task.content_type_code}
    return task


@pytest.mark.unit
@pytest.mark.asyncio
async def test_update_content_task_accepts_start_work_ct08(monkeypatch):
    task = _task()

    class FakeRepo:
        def __init__(self, db):
            del db

        async def get_task_for_user(self, task_id, user, for_update=False):
            del user, for_update
            return task if task_id == task.id else None

        async def get_content_type(self, version_id, code):
            del version_id
            raise AssertionError(f"CT08 不应再查 V3 规则目录: {code}")

    async def commit():
        return None

    monkeypatch.setattr(content_service, "ContentRepository", FakeRepo)
    result = await content_service.update_content_task(
        SimpleNamespace(commit=commit),
        SimpleNamespace(uid="user-1"),
        task.id,
        ContentTaskUpdate(content_type_code="CT08"),
    )

    assert task.content_type_code == "CT08"
    assert result["task"]["content_type_code"] == "CT08"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_update_content_task_rejects_unpublished_unknown_type(monkeypatch):
    task = _task()

    class FakeRepo:
        def __init__(self, db):
            del db

        async def get_task_for_user(self, task_id, user, for_update=False):
            del user, for_update
            return task if task_id == task.id else None

        async def get_content_type(self, version_id, code):
            del version_id, code
            return None

    monkeypatch.setattr(content_service, "ContentRepository", FakeRepo)
    with pytest.raises(HTTPException) as exc_info:
        await content_service.update_content_task(
            SimpleNamespace(),
            SimpleNamespace(uid="user-1"),
            task.id,
            ContentTaskUpdate(content_type_code="CT09"),
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["error"]["code"] == "CONTENT_TYPE_INVALID"
    assert task.content_type_code == "CT01"
