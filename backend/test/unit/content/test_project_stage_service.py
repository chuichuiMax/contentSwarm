from pydantic import ValidationError

import pytest

from yuxi.services.project_stage_service import (
    DEFAULT_PROJECT_STAGES,
    MAX_PROJECT_STAGES,
    ProjectStageCreate,
    ProjectStageUpdate,
)


def test_project_stage_create_requires_name():
    with pytest.raises(ValidationError):
        ProjectStageCreate(name="")


def test_project_stage_update_requires_name():
    with pytest.raises(ValidationError):
        ProjectStageUpdate(name="")


def test_default_project_stages_match_catalog():
    assert DEFAULT_PROJECT_STAGES == ("拆改阶段", "水电阶段", "泥木阶段", "油漆阶段", "竣工交付")
    assert MAX_PROJECT_STAGES == 8


@pytest.mark.asyncio
async def test_ensure_default_project_stages_skips_when_any_exist(monkeypatch):
    from yuxi.services import project_stage_service as service

    created: list[dict] = []

    class FakeRepo:
        async def has_any(self):
            return True

        async def create(self, data):
            created.append(data)
            return data

    monkeypatch.setattr(service, "ProjectStageRepository", lambda _db: FakeRepo())

    await service.ensure_default_project_stages(object())
    assert created == []


@pytest.mark.asyncio
async def test_ensure_default_project_stages_seeds_when_empty(monkeypatch):
    from yuxi.services import project_stage_service as service

    created: list[dict] = []

    class FakeRepo:
        async def has_any(self):
            return False

        async def create(self, data):
            created.append(data)
            return data

    monkeypatch.setattr(service, "ProjectStageRepository", lambda _db: FakeRepo())

    await service.ensure_default_project_stages(object())
    assert [item["name"] for item in created] == list(service.DEFAULT_PROJECT_STAGES)
    assert created[0]["sort_order"] == 1
    assert created[-1]["sort_order"] == 5
    assert created[0]["created_by"] == "system"


@pytest.mark.asyncio
async def test_create_project_stage_rejects_when_limit_reached(monkeypatch):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from yuxi.services import project_stage_service as service

    class FakeRepo:
        async def count(self):
            return service.MAX_PROJECT_STAGES

        async def get_by_name(self, name):
            return None

        async def create(self, data):
            raise AssertionError("should not create beyond limit")

    async def fake_ensure(_db):
        return None

    monkeypatch.setattr(service, "ensure_default_project_stages", fake_ensure)
    monkeypatch.setattr(service, "ProjectStageRepository", lambda _db: FakeRepo())

    with pytest.raises(HTTPException) as exc_info:
        await service.create_project_stage(object(), SimpleNamespace(uid="u1"), ProjectStageCreate(name="验收阶段"))
    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_update_project_stage_renames_bound_rows(monkeypatch):
    from types import SimpleNamespace

    from yuxi.services import project_stage_service as service

    renamed: list[tuple[str, str]] = []
    item = SimpleNamespace(id="s1", name="水电阶段", to_dict=lambda: {"id": "s1", "name": "安装阶段"})

    class FakeStageRepo:
        async def get(self, item_id):
            return item if item_id == "s1" else None

        async def get_by_name(self, name):
            return None

        async def update(self, current, data):
            current.name = data["name"]
            return current

    class FakeProcessRepo:
        async def replace_project_stage(self, previous_name, next_name):
            renamed.append((previous_name, next_name))

    monkeypatch.setattr(service, "ProjectStageRepository", lambda _db: FakeStageRepo())
    monkeypatch.setattr(service, "ProcessStandardRepository", lambda _db: FakeProcessRepo())

    result = await service.update_project_stage(object(), "s1", ProjectStageUpdate(name="安装阶段"))
    assert result["project_stage"]["name"] == "安装阶段"
    assert renamed == [("水电阶段", "安装阶段")]


@pytest.mark.asyncio
async def test_delete_project_stage_removes_bound_rows(monkeypatch):
    from types import SimpleNamespace

    from yuxi.services import project_stage_service as service

    removed: list[str] = []
    deleted: list[str] = []
    item = SimpleNamespace(id="s1", name="水电阶段")

    class FakeStageRepo:
        async def get(self, item_id):
            return item if item_id == "s1" else None

        async def delete(self, current):
            deleted.append(current.id)

    class FakeProcessRepo:
        async def remove_project_stage(self, stage_name):
            removed.append(stage_name)

    monkeypatch.setattr(service, "ProjectStageRepository", lambda _db: FakeStageRepo())
    monkeypatch.setattr(service, "ProcessStandardRepository", lambda _db: FakeProcessRepo())

    result = await service.delete_project_stage(object(), "s1")
    assert result == {"success": True, "id": "s1"}
    assert deleted == ["s1"]
    assert removed == ["水电阶段"]
