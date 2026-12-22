/** 与小程序 `admin-platform-pc-bundle.mjs` 数据集名一致 */
const KEYS = {
  buildings: 'cs-admin-platform-buildings-v2',
  wiki: 'cs-admin-platform-wiki-v1',
  wikiFavorites: 'cs-admin-platform-wiki-fav-v1',
  wikiFiles: 'cs-admin-platform-wiki-files-v1',
  plans: 'cs-admin-platform-plans-v1',
  buildingNews: 'cs-admin-platform-building-news-v1',
  buildingNewsMedia: 'cs-admin-platform-building-news-media-v1',
  buildingSweeps: 'cs-admin-platform-building-sweeps-v1',
  buildingSweepBlocks: 'cs-admin-platform-building-sweep-blocks-v1',
  unitGalleries: 'cs-admin-platform-unit-galleries-v1',
  unitGalleryImages: 'cs-admin-platform-unit-gallery-images-v1',
  unitGalleryLinks: 'cs-admin-platform-unit-gallery-links-v1',
  deletedRowIds: 'cs-admin-platform-deleted-row-ids-v1'
}

export const DATASET_NAMES = Object.keys(KEYS)

function readStored(key) {
  try {
    if (key === KEYS.buildingNewsMedia) {
      const raw = sessionStorage.getItem(key)
      if (!raw) return null
      return JSON.parse(raw)
    }
    const raw = localStorage.getItem(key)
    if (!raw) return null
    return JSON.parse(raw)
  } catch {
    return null
  }
}

export function exportAdminPlatformBundle() {
  const bundle = {}
  for (const name of DATASET_NAMES) {
    const key = KEYS[name]
    const data = readStored(key)
    if (data != null) bundle[name] = data
  }
  return bundle
}