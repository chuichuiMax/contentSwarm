"""字幕样式单独启用停用。"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from yuxi.video import service


def test_missing_style_enabled_map_keeps_every_style_on():
    enabled = service.subtitle_style_enabled_map(None)
    assert enabled == {
        "white-black": True,
        "yellow-black": True,
        "black-white": True,
        "dot-center": True,
    }


def test_disabled_current_style_falls_back_to_the_first_enabled_style():
    setting = SimpleNamespace(
        subtitle_style="yellow-black",
        subtitle_style_enabled={"yellow-black": False},
    )
    assert service.active_subtitle_style_id(setting) == "white-black"
    catalog = service.subtitle_styles_for_catalog(setting, include_disabled=False)
    assert [item["id"] for item in catalog] == ["white-black", "black-white", "dot-center"]


def test_require_subtitle_style_enabled_rejects_a_disabled_style():
    setting = SimpleNamespace(subtitle_style_enabled={"dot-center": False})
    with pytest.raises(HTTPException) as caught:
        service.require_subtitle_style_enabled(setting, "dot-center")
    assert caught.value.status_code == 400
    assert caught.value.detail == "字幕样式已停用"


@pytest.mark.asyncio
async def test_update_settings_can_disable_one_subtitle_style(monkeypatch):
    setting = SimpleNamespace(
        default_prompt="",
        subtitle_prompt="",
        subtitle_style="white-black",
        subtitle_style_enabled={},
        audio_points=0,
        cover_points=8,
        own_voice_enabled=True,
        token_per_point=1458,
        cover_model_name="qwen-image-3.0",
        cover_workspace_id="",
        cover_api_key="",
        cover_region="cn-beijing",
        updated_at=None,
    )

    async def _setting(_db):
        return setting

    async def _catalog(_db, include_disabled=False):
        del include_disabled
        return {
            "subtitle_style": setting.subtitle_style,
            "subtitle_styles": service.subtitle_styles_for_catalog(setting, include_disabled=True),
        }

    class _Db:
        async def flush(self):
            return None

    monkeypatch.setattr(service, "_setting", _setting)
    monkeypatch.setattr(service, "get_catalog", _catalog)
    saved = await service.update_settings(
        _Db(),
        {
            "subtitle_style": "white-black",
            "subtitle_style_enabled": {"yellow-black": False},
        },
    )
    assert setting.subtitle_style_enabled["yellow-black"] is False
    assert setting.subtitle_style_enabled["white-black"] is True
    yellow = next(item for item in saved["subtitle_styles"] if item["id"] == "yellow-black")
    assert yellow["enabled"] is False


@pytest.mark.asyncio
async def test_update_settings_can_toggle_own_voice(monkeypatch):
    setting = SimpleNamespace(own_voice_enabled=True, updated_at=None)

    async def _setting(_db):
        return setting

    async def _catalog(_db, include_disabled=False):
        del include_disabled
        return {"own_voice_enabled": setting.own_voice_enabled}

    class _Db:
        async def flush(self):
            return None

    monkeypatch.setattr(service, "_setting", _setting)
    monkeypatch.setattr(service, "get_catalog", _catalog)
    saved = await service.update_settings(_Db(), {"own_voice_enabled": False})
    assert setting.own_voice_enabled is False
    assert saved["own_voice_enabled"] is False


def test_settings_update_schema_keeps_own_voice_enabled():
    from server.routers.video_router import VideoSettingsUpdate

    payload = VideoSettingsUpdate(own_voice_enabled=False).model_dump(exclude_unset=True)
    assert payload == {"own_voice_enabled": False}


@pytest.mark.asyncio
async def test_update_settings_can_toggle_subtitle_switch(monkeypatch):
    setting = SimpleNamespace(subtitle_switch_enabled=False, updated_at=None)

    async def _setting(_db):
        return setting

    async def _catalog(_db, include_disabled=False):
        del include_disabled
        return {"subtitle_switch_enabled": setting.subtitle_switch_enabled}

    class _Db:
        async def flush(self):
            return None

    monkeypatch.setattr(service, "_setting", _setting)
    monkeypatch.setattr(service, "get_catalog", _catalog)
    saved = await service.update_settings(_Db(), {"subtitle_switch_enabled": True})
    assert setting.subtitle_switch_enabled is True
    assert saved["subtitle_switch_enabled"] is True


def test_settings_update_schema_keeps_subtitle_switch_enabled():
    from server.routers.video_router import VideoSettingsUpdate

    payload = VideoSettingsUpdate(subtitle_switch_enabled=True).model_dump(exclude_unset=True)
    assert payload == {"subtitle_switch_enabled": True}


def test_require_subtitle_switch_rejects_when_config_is_off():
    setting = SimpleNamespace(subtitle_switch_enabled=False)
    with pytest.raises(HTTPException) as caught:
        service.require_subtitle_switch(setting, {"subtitle_enabled": True})
    assert caught.value.status_code == 400
    assert caught.value.detail == "视频字幕未开启"
    service.require_subtitle_switch(setting, {"subtitle_enabled": False})
    service.require_subtitle_switch(
        SimpleNamespace(subtitle_switch_enabled=True),
        {"subtitle_enabled": True},
    )


@pytest.mark.asyncio
async def test_update_settings_rejects_disabling_every_subtitle_style(monkeypatch):
    setting = SimpleNamespace(subtitle_style="white-black", subtitle_style_enabled={})

    async def _setting(_db):
        return setting

    monkeypatch.setattr(service, "_setting", _setting)
    with pytest.raises(HTTPException) as caught:
        await service.update_settings(
            SimpleNamespace(),
            {
                "subtitle_style_enabled": {
                    "white-black": False,
                    "yellow-black": False,
                    "black-white": False,
                    "dot-center": False,
                }
            },
        )
    assert caught.value.detail == "至少保留一套启用的字幕样式"
