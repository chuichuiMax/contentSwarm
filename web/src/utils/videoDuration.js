const SECONDS_PER_IMAGE = 3

export function maxImagesForDurationOptions(options, secondsPerImage = SECONDS_PER_IMAGE) {
  const longest = Math.max(
    0,
    ...(options || [])
      .map((item) => Number(item.value))
      .filter((seconds) => Number.isFinite(seconds) && seconds > 0)
  )
  if (!longest) return secondsPerImage >= 4 ? 6 : 8
  return Math.max(1, Math.floor(longest / secondsPerImage))
}

export function durationForImageCount(options, imageCount, secondsPerImage = SECONDS_PER_IMAGE) {
  const list = (options || [])
    .map((item) => ({ item, seconds: Number(item.value) }))
    .filter((row) => Number.isFinite(row.seconds) && row.seconds > 0)
    .sort((a, b) => a.seconds - b.seconds)
  if (!list.length) return ''
  const count = Number(imageCount) || 0
  if (count <= 0) {
    const fallback = (options || []).find((item) => item.is_default) || options[0]
    return fallback?.value || ''
  }
  const perImage = Number(secondsPerImage) > 0 ? Number(secondsPerImage) : SECONDS_PER_IMAGE
  const need = count * perImage
  const matched = list.find((row) => row.seconds >= need)
  return (matched || list[list.length - 1]).item.value
}
