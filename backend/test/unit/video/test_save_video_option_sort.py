"""视频选项保存时排序 0 也要生效。"""

from types import SimpleNamespace

import pytest

from yuxi.video import service


class _FakeDb:
    def __init__(self, row):
        self.row = row

    async def get(self, _model, option_id):
        if self.row is not None and self.row.id == option_id:
            return self.row
        return None

    def add(self, row):
        self.row = row

    async def flush(self):
        return None


@pytest.mark.asyncio
async def test_save_option_keeps_zero_sort_order(monkeypatch):
    row = SimpleNamespace(
        id="vopt_480",
        group_code="clarity",
        value="480P",
        label="480P",
        points=0,
        enabled=True,
        is_default=True,
        sort_order=99,
        to_dict=lambda: {
            "id": "vopt_480",
            "group_code": "clarity",
            "value": "480P",
            "label": "480P",
            "points": 0,
            "enabled": True,
            "is_default": True,
            "sort_order": row.sort_order,
        },
    )
    db = _FakeDb(row)

    async def _noop(_db):
        return None

    monkeypatch.setattr(service, "ensure_video_defaults", _noop)
    saved = await service.save_option(
        db,
        {
            "group_code": "clarity",
            "value": "480P",
            "label": "480P",
            "points": 0,
            "enabled": True,
            "is_default": True,
            "sort_order": 0,
        },
        "vopt_480",
    )
    assert row.sort_order == 0
    assert saved["sort_order"] == 0


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None


class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


class _OptionDb:
    def __init__(self, rows):
        self.rows = list(rows)

    async def execute(self, _statement):
        return _Result(self.rows)

    async def flush(self):
        return None

    async def delete(self, row):
        self.rows.remove(row)

    def add(self, row):
        self.rows.append(row)

    def begin_nested(self):
        return _Nested()


@pytest.mark.asyncio
async def test_duration_ensure_keeps_a_disabled_three_second_option():
    disabled = SimpleNamespace(
        id="vopt_3",
        group_code="duration",
        value="3",
        label="3秒",
        points=12,
        enabled=False,
        is_default=False,
        sort_order=1,
    )
    db = _OptionDb([disabled])
    await service._ensure_duration_options(db)
    assert disabled.enabled is False
