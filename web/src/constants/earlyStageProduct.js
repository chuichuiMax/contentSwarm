/** 楼盘「前期产品」模块（原整体/产品整体方案） */

export const EARLY_STAGE_PRODUCT_TAB = '前期产品'

export const EARLY_STAGE_PRODUCT_TYPES = Object.freeze([
  '整体产品方案',
  '客户画像描摹',
  '竞品分析'
])

export const EARLY_STAGE_PRODUCT_TYPE_OPTIONS = EARLY_STAGE_PRODUCT_TYPES.map((value) => ({
  label: value,
  value
}))

/** 历史数据无 productType 时列表展示默认值 */
export const LEGACY_EARLY_PRODUCT_TYPE = '整体产品方案'

export function earlyProductTypeLabel(record) {
  const text = String(record?.productType || '').trim()
  return text || LEGACY_EARLY_PRODUCT_TYPE
}