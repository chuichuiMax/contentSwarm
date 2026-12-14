"""视频积分报价。单价来自已启用的时长、清晰度选项，生成数量相乘，音乐另加固定分。"""


def quote_video_points(
    *,
    duration_points: float,
    clarity_points: float,
    count: int,
    audio_points: float,
    with_audio: bool,
    cover_points: float = 0,
    with_cover: bool = True,
) -> float:
    if count < 1:
        raise ValueError("生成数量至少为 1")
    unit = float(duration_points) + float(clarity_points)
    total = unit * count
    if with_audio:
        total += float(audio_points)
    if with_cover:
        total += float(cover_points)
    return round(total, 2)
