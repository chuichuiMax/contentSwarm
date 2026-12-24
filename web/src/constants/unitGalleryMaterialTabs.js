/** 户型图库文件夹内 Tab，与小程序 `UNIT_GALLERY_FOLDER_TABS` 同源 */

export const UNIT_GALLERY_MATERIAL_TABS = Object.freeze([
  '毛坯图',
  '效果图',
  '平面图',
  '毛坯漫游',
  '效果漫游'
])

export const UNIT_GALLERY_FOLDER_TABS = UNIT_GALLERY_MATERIAL_TABS

/** 上传素材时不必选空间的类型 */
export function unitGalleryMaterialNeedsSpace(materialType) {
  const tab = String(materialType || '').trim()
  return tab === '毛坯图' || tab === '效果图'
}

export function unitGalleryIsRoamingMaterial(materialType) {
  const tab = String(materialType || '').trim()
  return tab === '毛坯漫游' || tab === '效果漫游'
}