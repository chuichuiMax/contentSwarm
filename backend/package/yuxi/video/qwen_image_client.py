"""视频备用封面：DashScope OpenAI-compatible Qwen-Image 图生图。"""

from __future__ import annotations

import asyncio
import base64
import re

import httpx

from yuxi.video.wan_client import WanError, image_data_url

_CONNECT_ATTEMPTS = 3
_CONNECT_RETRY_SECONDS = (0.4, 1.0, 2.0)


class QwenImageError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def _endpoint(workspace_id: str, region: str) -> str:
    host = f"{workspace_id.strip()}.{region.strip() or 'cn-beijing'}.maas.aliyuncs.com"
    return f"https://{host}/compatible-mode/v1/images/generations"


def _connect_error_message(exc: Exception, url: str) -> str:
    text = str(exc) or exc.__class__.__name__
    host = ""
    if "://" in url:
        host = url.split("://", 1)[1].split("/", 1)[0]
    if "No address associated with hostname" in text or "Name or service not known" in text:
        return (
            f"无法解析阿里云封面服务域名{f'（{host}）' if host else ''}，"
            "请检查容器 DNS/网络后重试"
        )
    if "ConnectError" in exc.__class__.__name__ or "ConnectTimeout" in exc.__class__.__name__:
        return f"连接阿里云封面服务失败{f'（{host}）' if host else ''}：{text[:200]}"
    return f"请求阿里云封面服务失败：{text[:200]}"


def build_edit_payload(
    *,
    model_name: str,
    prompt: str,
    image_data_url_value: str,
    size: str = "1080x1920",
) -> dict:
    return {
        "model": model_name.strip(),
        "prompt": prompt.strip(),
        "image": image_data_url_value,
        "size": size.replace("*", "x"),
        "n": 1,
        "response_format": "b64_json",
        # 阿里云扩展字段：默认虽多为 false，仍显式关闭，避免右下角 Qwen 水印/模糊字迹
        "watermark": False,
        "negative_prompt": "watermark, logo, brand mark, qwen-image, blurry corner text, fuzzy text",
    }


def _decode_image_payload(value: str) -> bytes:
    text = (value or "").strip()
    if not text:
        raise QwenImageError("Qwen-Image 没有返回图片数据")
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False)
    except Exception as exc:
        raise QwenImageError("Qwen-Image 返回的图片数据无法解码") from exc


def extract_image_bytes(body: dict) -> bytes:
    data = body.get("data")
    if isinstance(data, list) and data:
        first = data[0] if isinstance(data[0], dict) else {}
        for key in ("b64_json", "b64Json", "image"):
            raw = first.get(key)
            if isinstance(raw, str) and raw.strip():
                return _decode_image_payload(raw)
        url = first.get("url")
        if isinstance(url, str) and url.startswith("data:"):
            return _decode_image_payload(url)
    output = body.get("output") if isinstance(body.get("output"), dict) else {}
    choices = output.get("choices") if isinstance(output, dict) else None
    if isinstance(choices, list) and choices:
        message = (choices[0] or {}).get("message") if isinstance(choices[0], dict) else {}
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("image"):
                    return _decode_image_payload(str(item["image"]))
    raise QwenImageError("Qwen-Image 响应里没有可用图片")


async def edit_image(
    *,
    api_key: str,
    workspace_id: str,
    region: str,
    model_name: str,
    prompt: str,
    image_bytes: bytes,
    object_name: str = "cover.png",
    size: str = "1080x1920",
    timeout_seconds: float = 180,
) -> bytes:
    if not api_key.strip() or not workspace_id.strip() or not model_name.strip():
        raise QwenImageError("Qwen-Image 封面模型尚未配置完整")
    if not prompt.strip():
        raise QwenImageError("封面提示词不能为空")
    if not image_bytes:
        raise QwenImageError("封面底图不能为空")
    try:
        data_url = image_data_url(image_bytes, object_name)
    except WanError as exc:
        raise QwenImageError(str(exc)) from exc
    payload = build_edit_payload(
        model_name=model_name,
        prompt=prompt,
        image_data_url_value=data_url,
        size=size,
    )
    url = _endpoint(workspace_id, region)
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    last_connect_error: Exception | None = None
    response: httpx.Response | None = None
    for attempt in range(_CONNECT_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                response = await client.post(url, headers=headers, json=payload)
            break
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError) as exc:
            last_connect_error = exc
            if attempt + 1 >= _CONNECT_ATTEMPTS:
                break
            await asyncio.sleep(_CONNECT_RETRY_SECONDS[min(attempt, len(_CONNECT_RETRY_SECONDS) - 1)])
    if response is None:
        raise QwenImageError(
            _connect_error_message(last_connect_error or RuntimeError("连接失败"), url),
            retryable=True,
        ) from last_connect_error
    data = response.json() if response.content else {}
    if response.status_code >= 400:
        message = ""
        if isinstance(data, dict):
            error = data.get("error") if isinstance(data.get("error"), dict) else {}
            message = str(error.get("message") or data.get("message") or data.get("code") or "")
        message = message or response.text or "请求失败"
        message = re.sub(r"sk-[A-Za-z0-9]+", "***", message)[:500]
        raise QwenImageError(
            f"Qwen-Image 返回 {response.status_code}：{message}",
            retryable=response.status_code in {429, 500, 502, 503},
        )
    if not isinstance(data, dict):
        raise QwenImageError("Qwen-Image 返回了无效 JSON")
    return extract_image_bytes(data)
