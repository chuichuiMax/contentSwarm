"""封面任务先读配置再改任务行，出图不占着数据库事务。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from yuxi.storage.postgres.models_content import ContentCoverAsset
from yuxi.storage.postgres.models_video import VideoJob, VideoSetting
from yuxi.video import worker


@pytest.mark.asyncio
async def test_qwen_cover_reads_settings_before_job_update_and_edits_after_commit(monkeypatch):
    order: list[str] = []
    session_open = {"value": False}
    job = SimpleNamespace(
        owner_uid="admin",
        request_json={"cover": {"prompt_body": "画面", "title": "标题", "subtitle": "副标题"}},
        result_json={"cover": {"status": "queued", "job_id": "vqcover_1", "source_asset_id": "cca_1"}},
    )
    setting = SimpleNamespace(
        cover_api_key="key",
        cover_workspace_id="ws",
        cover_region="cn-beijing",
        cover_model_name="qwen-image-3.0",
    )
    source = SimpleNamespace(bucket_name="image", object_name="a.webp")

    class Session:
        async def get(self, model, key):
            del key
            order.append(model.__name__)
            if model is VideoJob:
                return job
            if model is VideoSetting:
                return setting
            if model is ContentCoverAsset:
                return source
            return None

    @asynccontextmanager
    async def session_ctx():
        session_open["value"] = True
        order.append("begin")
        try:
            yield Session()
            order.append("commit")
        finally:
            session_open["value"] = False

    async def merge(db, video_job_id, patch):
        del db, video_job_id, patch
        order.append("merge")

    async def apply(db, **kwargs):
        del db
        order.append(f"apply:{kwargs['status']}")

    class Storage:
        async def adownload_file(self, bucket, name):
            del bucket, name
            order.append(f"download:{session_open['value']}")
            return b"img"

        async def aupload_file(self, **kwargs):
            order.append(f"upload:{session_open['value']}")
            return SimpleNamespace(bucket_name="content-covers", object_name=kwargs["object_name"])

    class Repo:
        def __init__(self, db):
            del db

        async def create_asset(self, **values):
            order.append("asset")
            return SimpleNamespace(id=values["id"])

    async def edit_image(**kwargs):
        del kwargs
        order.append(f"edit:{session_open['value']}")
        return b"raw"

    monkeypatch.setattr(worker.pg_manager, "get_async_session_context", session_ctx)
    monkeypatch.setattr(worker, "merge_video_job_result", merge)
    monkeypatch.setattr(worker, "apply_cover_job_result", apply)
    monkeypatch.setattr(worker, "edit_image", edit_image)
    monkeypatch.setattr(worker, "get_minio_client", lambda: Storage())
    monkeypatch.setattr(worker, "ContentCoverRepository", Repo)
    monkeypatch.setattr(worker, "build_qwen_cover_prompt", lambda **kwargs: "prompt")
    monkeypatch.setattr(worker, "_fit_cover_png", lambda raw: (b"png", 1080, 1920))
    monkeypatch.setattr(worker, "next_video_cover_fonts_after_overflow", lambda *args, **kwargs: None)

    await worker.process_video_qwen_cover({}, "vjob_1")

    assert order.index("VideoSetting") < order.index("merge")
    assert order.index("ContentCoverAsset") < order.index("merge")
    assert "download:False" in order
    assert "edit:False" in order
    assert "upload:False" in order
    assert order[-2:] == ["apply:succeeded", "commit"]


@pytest.mark.asyncio
async def test_qwen_cover_fails_when_text_leaves_safe_zone(monkeypatch):
    from yuxi.video.cover_overflow import VideoCoverOverflowError

    job = SimpleNamespace(
        owner_uid="admin",
        request_json={"cover": {"prompt_body": "画面", "title": "标题", "subtitle": "副标题"}},
        result_json={"cover": {"status": "queued", "job_id": "vqcover_1", "source_asset_id": "cca_1"}},
    )
    setting = SimpleNamespace(
        cover_api_key="key",
        cover_workspace_id="ws",
        cover_region="cn-beijing",
        cover_model_name="qwen-image-3.0",
    )
    source = SimpleNamespace(bucket_name="image", object_name="a.webp")
    failed: dict[str, str] = {}

    class Session:
        async def get(self, model, key):
            del key
            if model is VideoJob:
                return job
            if model is VideoSetting:
                return setting
            if model is ContentCoverAsset:
                return source
            return None

    @asynccontextmanager
    async def session_ctx():
        yield Session()

    async def merge(db, video_job_id, patch):
        del db, video_job_id, patch

    async def apply(db, **kwargs):
        del db
        failed["status"] = kwargs["status"]
        failed["error"] = kwargs.get("error_message") or ""

    class Storage:
        async def adownload_file(self, bucket, name):
            del bucket, name
            return b"img"

        async def aupload_file(self, **kwargs):
            raise AssertionError("overflow cover should not be stored")

    async def edit_image(**kwargs):
        del kwargs
        return b"raw"

    def overflow(*args, **kwargs):
        del args, kwargs
        raise VideoCoverOverflowError("封面文字超出安全区：贴边标题")

    monkeypatch.setattr(worker.pg_manager, "get_async_session_context", session_ctx)
    monkeypatch.setattr(worker, "merge_video_job_result", merge)
    monkeypatch.setattr(worker, "apply_cover_job_result", apply)
    monkeypatch.setattr(worker, "edit_image", edit_image)
    monkeypatch.setattr(worker, "get_minio_client", lambda: Storage())
    monkeypatch.setattr(worker, "build_qwen_cover_prompt", lambda **kwargs: "prompt")
    monkeypatch.setattr(worker, "_fit_cover_png", lambda raw: (b"png", 1080, 1920))
    monkeypatch.setattr(worker, "next_video_cover_fonts_after_overflow", overflow)

    await worker.process_video_qwen_cover({}, "vjob_1")

    assert failed["status"] == "failed"
    assert "封面文字超出安全区" in failed["error"]
