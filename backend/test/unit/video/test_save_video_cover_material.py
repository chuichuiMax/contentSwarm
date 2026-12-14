"""视频封面成功后写入本人 AI 生图图库。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from yuxi.video.service import _save_video_cover_to_material_library


@pytest.mark.asyncio
async def test_save_video_cover_to_generated_gallery():
    db = AsyncMock()
    user = SimpleNamespace(uid="u1", department_id=None)
    gallery = SimpleNamespace(id="mp-generated-private", owner_uid="u1")
    asset = SimpleNamespace(id="cca_1", metadata_json={})
    job = SimpleNamespace(
        id="vjob_1",
        owner_uid="u1",
        request_json={"cover": {"title": "封面标题"}},
    )
    item = SimpleNamespace(id="mli_1")
    db.scalar = AsyncMock(return_value=user)

    with (
        patch("yuxi.services.personal_gallery_settings.load_personal_gallery_settings", AsyncMock(return_value={})),
        patch("yuxi.services.personal_gallery_settings.require_personal_gallery", MagicMock()),
        patch(
            "yuxi.services.personal_materials.folder_categories",
            AsyncMock(return_value={"generated": [gallery]}),
        ),
        patch(
            "yuxi.services.material_library_service.create_library_item_for_asset",
            AsyncMock(return_value=item),
        ) as create_item,
    ):
        material_id = await _save_video_cover_to_material_library(
            db, job=job, asset=asset, cover_job_id="vqcover_1"
        )

    assert material_id == "mli_1"
    create_item.assert_awaited_once()
    kwargs = create_item.await_args.kwargs
    assert kwargs["category"] == "mp-generated-private"
    assert kwargs["name"] == "封面标题"
    assert kwargs["metadata"]["source"] == "video_production"
    assert kwargs["metadata"]["source_folder"] == "generated"
    assert asset.metadata_json["material_item_id"] == "mli_1"
