from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from yuxi.services import content_service


class FakeTask:
    id = "ct_list_1"
    brief_json = {"form_values": {"mp_service_entry": "好评笔记"}}

    def to_dict(self):
        return {
            "id": self.id,
            "name": "列表任务",
            "status": "review_required",
            "current_stage": "review",
            "updated_at": "2026-12-22T03:00:00Z",
            "selected_title": {"text": "已选标题"},
            "runtime_config_snapshot": {
                "creation_mode": "viral_rewrite",
                "workflow_version_id": "wf_1",
            },
            "brief": {"form_values": {"mp_service_entry": "好评笔记"}},
            "strategy": {"direction_code": "CT01"},
            "evidence_bundle": {"items": [{"id": "e1"}]},
            "review": {"status": "passed"},
            "title_candidates": [{"text": "候选标题"}],
        }


@pytest.mark.asyncio
async def test_list_content_tasks_returns_summary_fields(monkeypatch):
    captured: dict = {}

    class FakeRepo:
        def __init__(self, db):
            self.db = db

        async def list_tasks(self, **kwargs):
            captured.update(kwargs)
            return [FakeTask()], 1

    db = SimpleNamespace(execute=AsyncMock(return_value=[("ct_list_1", "产物标题", "cover_1")]))
    monkeypatch.setattr(content_service, "ContentRepository", FakeRepo)

    result = await content_service.list_content_tasks(
        db,
        SimpleNamespace(role="superadmin", uid="u1", department_id=1),
        page=1,
        page_size=10,
        status=None,
        current_stage="review",
        statuses="review_required, reviewed,completed",
    )

    item = result["items"][0]
    assert captured["current_stage"] == "review"
    assert captured["statuses"] == ["review_required", "reviewed", "completed"]
    assert item == {
        "id": "ct_list_1",
        "name": "列表任务",
        "status": "review_required",
        "current_stage": "review",
        "updated_at": "2026-12-22T03:00:00Z",
        "selected_title": {"text": "已选标题"},
        "runtime_config_snapshot": {"creation_mode": "viral_rewrite"},
        "artifact_title": "产物标题",
        "cover_asset_id": "cover_1",
        "service_entry": "好评笔记",
    }
    assert result["total"] == 1
    assert result["page"] == 1
    assert result["page_size"] == 10
