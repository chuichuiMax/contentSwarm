"""万相 3.0 参考生视频。密钥和业务空间由视频模型配置提供。"""

from __future__ import annotations

import base64
import ipaddress
from urllib.parse import urlparse

import httpx


class WanError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def _endpoint(workspace_id: str, region: str, path: str) -> str:
    host = f"{workspace_id.strip()}.{region.strip() or 'cn-beijing'}.maas.aliyuncs.com"
    return f"https://{host}{path}"


def wan_can_fetch(url: str) -> bool:
    """万相服务器只能下载公网地址。容器内的 minio、本机和内网 IP 都不行。"""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        return False
    if host in {"minio", "localhost", "127.0.0.1", "0.0.0.0"}:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." in host
    return not (address.is_private or address.is_loopback or address.is_link_local)


def image_data_url(data: bytes, object_name: str) -> str:
    if len(data) > 20 * 1024 * 1024:
        raise WanError("参考图片超过 20MB，万相无法接收")
    lower = object_name.lower()
    if lower.endswith(".png"):
        mime = "image/png"
    elif lower.endswith(".jpg") or lower.endswith(".jpeg"):
        mime = "image/jpeg"
    elif lower.endswith(".bmp"):
        mime = "image/bmp"
    else:
        mime = "image/webp"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def build_image_media(items: list[tuple[str, str]]) -> list[dict]:
    """按用户顺序生成万相素材。首帧、尾帧不能和参考图出现在同一次请求里。"""
    roles = [role if role in {"reference", "first", "last"} else "reference" for role, _url in items]
    if roles.count("first") > 1 or roles.count("last") > 1:
        raise ValueError("首帧和尾帧都只能指定一张")
    framed = any(role in {"first", "last"} for role in roles)
    referenced = any(role == "reference" for role in roles)
    if framed and referenced:
        raise ValueError("首帧、尾帧不能和参考图同时使用")
    media = []
    for role, url in zip(roles, [url for _role, url in items], strict=True):
        kind = {"first": "first_frame", "last": "last_frame"}.get(role, "reference_image")
        media.append({"type": kind, "url": url})
    if framed:
        media.sort(key=lambda item: 0 if item["type"] == "first_frame" else 1)
    return media


def build_reference_payload(*, model_name: str, prompt: str, media: list[dict], duration: int, ratio: str, resolution: str) -> dict:
    return {
        "model": model_name,
        "input": {
            "prompt": prompt,
            "media": media,
        },
        "parameters": {
            "resolution": resolution,
            "ratio": ratio,
            "duration": duration,
            "audio": False,
        },
    }


async def submit_reference_video(
    *,
    api_key: str,
    workspace_id: str,
    region: str,
    model_name: str,
    prompt: str,
    media: list[dict],
    duration: int,
    ratio: str,
    resolution: str,
) -> str:
    url = _endpoint(workspace_id, region, "/api/v1/services/aigc/video-generation/video-synthesis")
    payload = build_reference_payload(
        model_name=model_name,
        prompt=prompt,
        media=media,
        duration=duration,
        ratio=ratio,
        resolution=resolution,
    )
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-DashScope-Async": "enable",
            },
            json=payload,
        )
    data = response.json() if response.content else {}
    if response.status_code >= 400:
        message = data.get("message") or data.get("code") or response.text
        raise WanError(str(message), retryable=response.status_code in {429, 500, 503})
    task_id = ((data.get("output") or {}).get("task_id")) or data.get("task_id")
    if not task_id:
        raise WanError("万相没有返回任务号")
    return str(task_id)


async def query_task(*, api_key: str, workspace_id: str, region: str, task_id: str) -> dict:
    url = _endpoint(workspace_id, region, f"/api/v1/tasks/{task_id}")
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
    data = response.json() if response.content else {}
    if response.status_code >= 400:
        message = data.get("message") or response.text
        raise WanError(str(message), retryable=response.status_code in {429, 500, 503})
    return data.get("output") or data
