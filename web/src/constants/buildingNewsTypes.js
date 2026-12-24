/** 楼盘动态「动态类型」，PC 与小程序 bundle 字段 `newsType` 同源 */

export const BUILDING_NEWS_TYPES = Object.freeze([
  '建筑进度',
  '小区绿化',
  '小区周边配套设施',
  '楼栋内配套进度'
])

export const BUILDING_NEWS_TYPE_OPTIONS = BUILDING_NEWS_TYPES.map((value) => ({
  label: value,
  value
}))

export function buildingNewsTypeLabel(record) {
  return String(record?.newsType || '').trim()
}