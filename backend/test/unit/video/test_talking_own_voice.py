"""口播本人声纹：旁白抽取、模型分流和选用校验。"""

import pytest
from fastapi import HTTPException

from yuxi.video.own_voice import (
    MAX_VOICE_SECONDS,
    MIN_VOICE_SECONDS,
    MODE_CLONE_DRIVE,
    MODE_CLONE_MUX,
    MODE_REFERENCE_TIMBRE,
    delete_user_voice,
    own_voice_mode,
    resolve_own_voice,
    save_user_voice,
    spoken_text,
    with_own_voice_prompt,
)


def test_own_voice_upload_limit_is_8_to_30_seconds():
    assert MIN_VOICE_SECONDS == 8
    assert MAX_VOICE_SECONDS == 30


def test_spoken_text_reads_storyboard_lines():
    script = "镜1｜约5秒\n画面：客厅缓推\n台词：弧形沙发最出彩\n镜2｜约5秒\n画面：餐厅\n台词：灯光把桌面照得很暖"
    assert spoken_text(script, "整段旁白") == "弧形沙发最出彩。灯光把桌面照得很暖"


def test_spoken_text_falls_back_to_narration():
    assert spoken_text("没有分镜台词", "这套房子很安静") == "这套房子很安静"


def test_spoken_text_skips_silent_ending_and_duplicate_periods():
    script = (
        "镜1｜约5秒\n画面：客厅\n台词：推开这扇门，就是轻奢法式的客餐厅一体空间。\n"
        "镜2｜约5秒\n画面：餐厅\n台词：水晶吊灯洒下光影，绿植间透着优雅。\n"
        "镜3｜约2秒\n画面：收尾\n台词：（无，静默收尾）"
    )
    spoken = spoken_text(script, "整段旁白")
    assert spoken == "推开这扇门，就是轻奢法式的客餐厅一体空间。水晶吊灯洒下光影，绿植间透着优雅"


def test_voiceover_own_voice_always_clones_then_muxes():
    assert own_voice_mode(model_name="wan3.0-video", duration_seconds=25, use_likeness=False) == MODE_CLONE_MUX
    assert own_voice_mode(model_name="happywan", duration_seconds=20, use_likeness=False) == MODE_CLONE_MUX


def test_wan_likeness_uses_clone_within_15_seconds():
    assert own_voice_mode(model_name="wan3.0-video", duration_seconds=15, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="wan3.0-video-prime", duration_seconds=10, use_likeness=True) == MODE_CLONE_DRIVE


def test_wan_likeness_uses_timbre_after_15_seconds():
    assert own_voice_mode(model_name="wan3.0-video", duration_seconds=20, use_likeness=True) == MODE_REFERENCE_TIMBRE
    assert own_voice_mode(model_name="wan3.0-video", duration_seconds=25, use_likeness=True) == MODE_REFERENCE_TIMBRE


def test_happywan_likeness_clones_up_to_45_seconds():
    assert own_voice_mode(model_name="happywan", duration_seconds=10, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="happywan", duration_seconds=12, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="happywan", duration_seconds=25, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="happywan", duration_seconds=35, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="HappyWan-prime", duration_seconds=45, use_likeness=True) == MODE_CLONE_DRIVE
    assert own_voice_mode(model_name="happywan", duration_seconds=46, use_likeness=True) == MODE_REFERENCE_TIMBRE


def test_own_voice_prompt_marks_clone_and_timbre():
    clone = with_own_voice_prompt("人物讲解", mode=MODE_CLONE_DRIVE, model_name="wan3.0-video")
    happy_clone = with_own_voice_prompt("人物讲解", mode=MODE_CLONE_DRIVE, model_name="happywan")
    timbre = with_own_voice_prompt("人物讲解", mode=MODE_REFERENCE_TIMBRE, model_name="wan3.0-video")
    happy = with_own_voice_prompt("人物讲解", mode=MODE_REFERENCE_TIMBRE, model_name="happywan")
    mux = with_own_voice_prompt("画外音", mode=MODE_CLONE_MUX, model_name="wan3.0-video")
    assert "音频1是出镜人要亲口说出的完整台词" in clone
    assert "直接使用@音频1的音轨" in happy_clone
    assert "音色参考音频1" in timbre
    assert "音色参考@音频1" in happy
    assert "语速稍快、连贯" in timbre
    assert "语速稍快、连贯" in happy
    assert mux == "画外音"


async def _allow_own_voice(_db, payload):
    return bool(payload.get("use_own_voice"))


@pytest.mark.asyncio
async def test_resolve_own_voice_allows_likeness_and_requires_saved_id(monkeypatch):
    monkeypatch.setattr("yuxi.video.talking.own_voice_requested", _allow_own_voice)
    with pytest.raises(HTTPException) as exc:
        await resolve_own_voice(None, owner_uid="u1", payload={"use_own_voice": True, "use_likeness": True})
    assert "请选择一条本人声纹" in str(exc.value.detail)


@pytest.mark.asyncio
async def test_resolve_own_voice_requires_saved_id(monkeypatch):
    monkeypatch.setattr("yuxi.video.talking.own_voice_requested", _allow_own_voice)
    with pytest.raises(HTTPException) as exc:
        await resolve_own_voice(None, owner_uid="u1", payload={"use_own_voice": True, "use_likeness": False})
    assert "请选择一条本人声纹" in str(exc.value.detail)


@pytest.mark.asyncio
async def test_own_voice_requested_rejects_when_config_is_off(monkeypatch):
    from types import SimpleNamespace

    from yuxi.video.talking import own_voice_requested

    async def _setting(_db):
        return SimpleNamespace(own_voice_enabled=False)

    monkeypatch.setattr("yuxi.video.talking._setting", _setting)
    with pytest.raises(HTTPException) as exc:
        await own_voice_requested(None, {"use_own_voice": True})
    assert exc.value.detail == "本人声音未开启"
    assert await own_voice_requested(None, {"use_own_voice": False}) is False


class _FakeVoice:
    def __init__(self, *, voice_id="vvoice_1", owner_uid="u1"):
        self.id = voice_id
        self.owner_uid = owner_uid
        self.bucket_name = "video-audio"
        self.object_name = "video-own-voice/u1/sample.mp3"


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def first(self):
        return self._row


class _FakeDB:
    def __init__(self, voice, busy=None):
        self.voice = voice
        self.busy = busy
        self.deleted = []

    async def get(self, _model, pk):
        if self.voice and self.voice.id == pk:
            return self.voice
        return None

    async def execute(self, _query):
        return _FakeResult(self.busy)

    async def delete(self, row):
        self.deleted.append(row)

    async def flush(self):
        return None


class _FakeStorage:
    def __init__(self):
        self.deleted = []

    async def adelete_file(self, bucket_name, object_name):
        self.deleted.append((bucket_name, object_name))
        return True


@pytest.mark.asyncio
async def test_delete_user_voice_removes_owned_recording(monkeypatch):
    voice = _FakeVoice()
    db = _FakeDB(voice)
    storage = _FakeStorage()
    monkeypatch.setattr("yuxi.video.own_voice.get_minio_client", lambda: storage)

    await delete_user_voice(db, owner_uid="u1", voice_pk="vvoice_1")

    assert db.deleted == [voice]
    assert storage.deleted == [("video-audio", "video-own-voice/u1/sample.mp3")]


@pytest.mark.asyncio
async def test_delete_user_voice_rejects_other_users_recording():
    db = _FakeDB(_FakeVoice(owner_uid="u2"))
    with pytest.raises(HTTPException) as exc:
        await delete_user_voice(db, owner_uid="u1", voice_pk="vvoice_1")
    assert exc.value.status_code == 404
    assert db.deleted == []


@pytest.mark.asyncio
async def test_delete_user_voice_blocks_when_job_is_running():
    db = _FakeDB(_FakeVoice(), busy=("vjob_1",))
    with pytest.raises(HTTPException) as exc:
        await delete_user_voice(db, owner_uid="u1", voice_pk="vvoice_1")
    assert "正在用于生成中的视频" in str(exc.value.detail)
    assert db.deleted == []


class _SaveDB:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        return None


class _UploadStorage:
    def __init__(self):
        self.uploads = []

    async def aupload_file(self, bucket_name, object_name, data, mime):
        self.uploads.append((bucket_name, object_name, data, mime))
        return True


async def _stub_voice_save(monkeypatch, *, seconds, clipped=None):
    storage = _UploadStorage()
    calls = {"clip": 0, "clone_filename": None, "clone_audio": None}

    async def _seconds(_data, _suffix):
        if clipped is not None and calls["clip"]:
            return clipped
        return seconds

    async def _clip(_data, _suffix, max_seconds):
        calls["clip"] += 1
        assert max_seconds == 30
        return b"clipped-wav"

    async def _creds(_db):
        return ("key", "workspace", "cn-beijing")

    async def _clone(**kwargs):
        calls["clone_filename"] = kwargs["filename"]
        calls["clone_audio"] = kwargs["audio"]
        return "voice_cloned"

    async def _ready(**_kwargs):
        return None

    monkeypatch.setattr("yuxi.video.own_voice._audio_seconds", _seconds)
    monkeypatch.setattr("yuxi.video.own_voice._reference_wav", _clip)
    monkeypatch.setattr("yuxi.video.own_voice._wan_credentials", _creds)
    monkeypatch.setattr("yuxi.video.own_voice.create_cloned_voice", _clone)
    monkeypatch.setattr("yuxi.video.own_voice.wait_cloned_voice_ready", _ready)
    monkeypatch.setattr("yuxi.video.own_voice.get_minio_client", lambda: storage)
    monkeypatch.setattr("yuxi.video.own_voice.browser_playback_url", lambda *_args: "/preview")
    return storage, calls


@pytest.mark.asyncio
async def test_save_user_voice_rejects_recording_shorter_than_8_seconds(monkeypatch):
    await _stub_voice_save(monkeypatch, seconds=7.9)
    db = _SaveDB()
    with pytest.raises(HTTPException) as exc:
        await save_user_voice(db, owner_uid="u1", data=b"short", filename="talk.mp3")
    assert exc.value.detail == "请上传 8 到 30 秒的本人说话录音"
    assert db.added == []


@pytest.mark.asyncio
async def test_save_user_voice_keeps_recording_within_30_seconds(monkeypatch):
    storage, calls = await _stub_voice_save(monkeypatch, seconds=20)
    db = _SaveDB()
    item = await save_user_voice(db, owner_uid="u1", data=b"ok-mp3", filename="talk.mp3")
    assert calls["clip"] == 0
    assert calls["clone_filename"] == "talk.mp3"
    assert calls["clone_audio"] == b"ok-mp3"
    assert item["duration_seconds"] == 20
    assert storage.uploads[0][3] == "audio/mpeg"


@pytest.mark.asyncio
async def test_save_user_voice_clips_recording_longer_than_30_seconds(monkeypatch):
    storage, calls = await _stub_voice_save(monkeypatch, seconds=45, clipped=30)
    db = _SaveDB()
    item = await save_user_voice(db, owner_uid="u1", data=b"long-m4a", filename="talk.m4a")
    assert calls["clip"] == 1
    assert calls["clone_filename"] == "talk.wav"
    assert calls["clone_audio"] == b"clipped-wav"
    assert item["duration_seconds"] == 30
    assert item["name"] == "talk"
    assert storage.uploads[0][2] == b"clipped-wav"
    assert storage.uploads[0][3] == "audio/wav"
