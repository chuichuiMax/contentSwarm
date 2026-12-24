/** 楼盘相册子 Tab：总平面 → 总平图 → 标准房天下分类（无数据也展示）→ 其它导入分类；户型图在「户型」Tab 展示 */

/** 总平面旁固定展示；图片来自 categories 中 name=总平图 */
export const BUILDING_PHOTO_ALBUM_SITE_PLAN_TAB = '总平图'

/** 与房天下 loupan_photos 常见文件夹名一致，固定顺序 */
export const BUILDING_PHOTO_ALBUM_CATEGORY_TABS = [
  '航拍',
  '效果图',
  '实景图',
  '交通图',
  '配套图',
  '活动现场',
  '规划图',
  '样板间'
]

export function albumTabsFromPhotoAlbum(photoAlbum) {
  const cats = photoAlbum?.categories
  const imported = Array.isArray(cats) ? cats.map((c) => c?.name).filter(Boolean) : []
  const standard = new Set([BUILDING_PHOTO_ALBUM_SITE_PLAN_TAB, ...BUILDING_PHOTO_ALBUM_CATEGORY_TABS])
  const extra = imported.filter(
    (name) => !standard.has(name) && name !== '总平面' && name !== '户型图'
  )
  return ['总平面', BUILDING_PHOTO_ALBUM_SITE_PLAN_TAB, ...BUILDING_PHOTO_ALBUM_CATEGORY_TABS, ...extra]
}

export function albumCategoryByName(photoAlbum, tabName) {
  if (!tabName || tabName === '总平面') return null
  const cats = photoAlbum?.categories
  const found = Array.isArray(cats) ? cats.find((c) => c?.name === tabName) : null
  if (found) return found
  return { name: tabName, images: [] }
}