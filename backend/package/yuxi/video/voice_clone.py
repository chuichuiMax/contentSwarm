"""阿里云 CosyVoice 声纹复刻与合成。密钥和业务空间复用当前万相视频模型。"""

from __future__ import annotations

import asyncio
import base64

import httpx

TARGET_MODEL = "cosyvoice-v3-flash"
CLONE_SPEECH_RATE = 1.15


class VoiceCloneError(RuntimeError):
    pass


def _endpoint(workspace_id: str, region: str, path: str) -> str:
    host = f"{workspace_id.strip()}.{region.strip() or 'cn-beijing'}.maas.aliyuncs.com"
    return f"https://{host}{path}"


def audio_data_uri(data: bytes, filename: str) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".wav"):
        mime = "audio/wav"
    elif lower.endswith(".m4a"):
        mime = "audio/mp4"
    else:
        mime = "audio/mpeg"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


async def _post(*, api_key: str, workspace_id: str, region: str, path: str, payload: dict) -> dict:
    url = _endpoint(workspace_id, region, path)
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
    data = response.json() if response.content else {}
    if response.status_code >= 400:
        message = data.get("message") or data.get("code") or response.text
        raise VoiceCloneError(str(message) or "声音服务请求失败")
    return data if isinstance(data, dict) else {}


async def create_cloned_voice(
    *,
    api_key: str,
    workspace_id: str,
    region: str,
    prefix: str,
    audio: bytes,
    filename: str,
) -> str:
    data = await _post(
        api_key=api_key,
        workspace_id=workspace_id,
        region=region,
        path="/api/v1/services/audio/tts/customization",
        payload={
            "model": "voice-enrollment",
            "input": {
                "action": "create_voice",
                "target_model": TARGET_MODEL,
                "prefix": prefix,
                "audio": audio_data_uri(audio, filename),
                "language_hints": ["zh"],
            },
        },
    )
    voice_id = str(((data.get("output") or {}).get("voice_id")) or "").strip()
    if not voice_id:
        raise VoiceCloneError("声音复刻没有返回声纹编号")
    return voice_id


async def wait_cloned_voice_ready(
    *,
    api_key: str,
    workspace_id: str,
    region: str,
    voice_id: str,
) -> None:
    for _ in range(30):
        data = await _post(
            api_key=api_key,
            workspace_id=workspace_id,
            region=region,
            path="/api/v1/services/audio/tts/customization",
            payload={"model": "voice-enrollment", "input": {"action": "query_voice", "voice_id": voice_id}},
        )
        status = str(((data.get("output") or {}).get("status")) or "").strip().upper()
        if status == "OK":
            return
        if status == "UNDEPLOYED":
            raise VoiceCloneError("这段录音没有通过声音复刻，请换一段更清晰的本人说话")
        await asyncio.sleep(1)
    raise VoiceCloneError("声音复刻还在处理，请稍后重试")


async def synthesize_cloned_speech(
    *,
    api_key: str,
    workspace_id: str,
    region: str,
    voice_id: str,
    text: str,
) -> bytes:
    data = await _post(
        api_key=api_key,
        workspace_id=workspace_id,
        region=region,
        path="/api/v1/services/audio/tts/SpeechSynthesizer",
        payload={
            "model": TARGET_MODEL,
            "input": {
                "text": text,
                "voice": voice_id,
                "format": "wav",
                "sample_rate": 24000,
                "rate": CLONE_SPEECH_RATE,
            },
        },
    )
    audio_url = str((((data.get("output") or {}).get("audio") or {}).get("url")) or "").strip()
    if not audio_url:
        raise VoiceCloneError("本人声音合成没有返回音频")
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        response = await client.get(audio_url)
        response.raise_for_status()
        if not response.content:
            raise VoiceCloneError("本人声音合成结果是空的")
        return response.content
