"""视频积分报价。视频部分按模型分辨率的每秒售价乘以秒数，音乐和封面另加固定分。"""

POINT_RATES = {
    "wan3.0-video": {"480P": 3.024, "720P": 6.552, "1080P": 14.112},
    "wan3.0-video-prime": {"480P": 5.8752, "720P": 13.104, "1080P": 28.224},
}
RATE_LEVELS = ("480P", "720P", "1080P")


def preset_point_rates(model_name: str) -> dict[str, float]:
    found = POINT_RATES.get((model_name or "").strip())
    if found:
        return dict(found)
    return dict(POINT_RATES["wan3.0-video"])


def resolve_point_rates(model_name: str, stored: dict | None) -> dict[str, float]:
    rates = preset_point_rates(model_name)
    if isinstance(stored, dict):
        for key in RATE_LEVELS:
            value = stored.get(key)
            if value not in (None, ""):
                rates[key] = float(value)
    return rates


def quote_video_points(
    *,
    seconds: float,
    rate_per_second: float,
    count: int,
    audio_points: float,
    with_audio: bool,
    cover_points: float = 0,
    with_cover: bool = True,
) -> float:
    if count < 1:
        raise ValueError("生成数量至少为 1")
    if float(seconds) <= 0:
        raise ValueError("时长至少为 1 秒")
    total = round(float(rate_per_second) * float(seconds) * count, 2)
    if with_audio:
        total += float(audio_points)
    if with_cover:
        total += float(cover_points)
    return round(total, 2)
