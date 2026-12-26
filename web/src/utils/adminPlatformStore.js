import {
  BUILDING_NEWS_SEED,
  BUILDING_SEED,
  BUILDING_SWEEP_SEED,
  BUILDING_SWEEP_BLOCK_SEED,
  BUILDING_UNIT_SEED,
  PRODUCT_PLAN_SEED,
  WIKI_FILE_SEED,
  WIKI_SEED
} from '@/data/adminPlatformSeed'
import { scheduleAdminPlatformBundleSync } from '@/utils/adminPlatformBundleSync'
import { planRowTombstoned } from '@/utils/planFiles'
import { dedupeBuildingSweepBlocks } from '@/utils/buildingSweepBlocks'

const KEYS = {
  buildings: 'cs-admin-platform-buildings-v2',
  wiki: 'cs-admin-platform-wiki-v1',
  plans: 'cs-admin-platform-plans-v1',
  wikiFavorites: 'cs-admin-platform-wiki-fav-v1',
  wikiFiles: 'cs-admin-platform-wiki-files-v1',
  buildingNews: 'cs-admin-platform-building-news-v1',
  buildingNewsMedia: 'cs-admin-platform-building-news-media-v1',
  buildingSweeps: 'cs-admin-platform-building-sweeps-v1',
  buildingSweepBlocks: 'cs-admin-platform-building-sweep-blocks-v1',
  unitGalleries: 'cs-admin-platform-unit-galleries-v1',
  unitGalleryImages: 'cs-admin-platform-unit-gallery-images-v1',
  unitGalleryLinks: 'cs-admin-platform-unit-gallery-links-v1',
  deletedRowIds: 'cs-admin-platform-deleted-row-ids-v1'
}

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return structuredClone(fallback)
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : structuredClone(fallback)
  } catch {
    return structuredClone(fallback)
  }
}

function sameId(left, right) {
  if (left == null || right == null || left === '' || right === '') return false
  return String(left) === String(right)
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    if (Object.values(KEYS).includes(key)) scheduleAdminPlatformBundleSync()
    return true
  } catch (err) {
    console.error('[adminPlatformStore] write failed', key, err)
    return false
  }
}

function readRecord(key, fallback) {
  try {
    const raw = sessionStorage.getItem(key)
    if (!raw) return structuredClone(fallback)
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? parsed
      : structuredClone(fallback)
  } catch {
    return structuredClone(fallback)
  }
}

function normalizeBuildingRow(row) {
  const units = row.unitCount ?? row.designUnits ?? 0
  return {
    ...row,
    designUnits: row.designUnits ?? units,
    buildingUnits: row.buildingUnits ?? units,
    completedUnits: row.completedUnits ?? units,
    developer: row.developer || '长沙润湘置业开发有限公司',
    propertyCompany: row.propertyCompany || '暂无资料',
    pricePerSqm: row.pricePerSqm || '8500',
    province: row.province || '湖南省',
    city: row.city || '长沙市',
    district: row.district || '—'
  }
}

function writeRecord(key, value) {
  try {
    sessionStorage.setItem(key, JSON.stringify(value))
    if (key === KEYS.buildingNewsMedia) scheduleAdminPlatformBundleSync()
    return true
  } catch (err) {
    console.error('[adminPlatformStore] session write failed', key, err)
    return false
  }
}

export const adminPlatformStore = {
  loadBuildings() {
    const rows = readJson(KEYS.buildings, BUILDING_SEED)
    return rows.map((row) => normalizeBuildingRow(row))
  },
  saveBuildings(rows) {
    writeJson(KEYS.buildings, rows)
  },
  loadWiki() {
    return readJson(KEYS.wiki, WIKI_SEED)
  },
  saveWiki(rows) {
    writeJson(KEYS.wiki, rows)
  },
  loadDeletedRowIds() {
    try {
      const raw = localStorage.getItem(KEYS.deletedRowIds)
      const parsed = raw ? JSON.parse(raw) : {}
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
    } catch {
      return {}
    }
  },
  saveDeletedRowIds(value) {
    return writeJson(KEYS.deletedRowIds, value && typeof value === 'object' ? value : {})
  },
  rememberDeletedRow(dataset, id, row = null) {
    if (id == null || id === '') return
    const key = String(dataset || '').trim()
    if (!key) return
    const current = this.loadDeletedRowIds()
    const list = Array.isArray(current[key]) ? current[key].map(String) : []
    let rowId = String(id)
    if (key === 'plans' && row && typeof row === 'object') {
      const scope =
        String(row.buildingId || '').trim() || String(row.estate || '').trim()
      if (scope) rowId = `${scope}::${rowId}`
    }
    if (!list.includes(rowId)) list.push(rowId)
    current[key] = list
    this.saveDeletedRowIds(current)
  },
  replaceDatasets(bundle) {
    if (!bundle || typeof bundle !== 'object') return
    for (const [name, key] of Object.entries(KEYS)) {
      if (!Object.prototype.hasOwnProperty.call(bundle, name)) continue
      const raw = JSON.stringify(bundle[name] ?? null)
      if (name === 'buildingNewsMedia') sessionStorage.setItem(key, raw)
      else localStorage.setItem(key, raw)
    }
  },
  loadPlansRaw() {
    return readJson(KEYS.plans, PRODUCT_PLAN_SEED)
  },
  loadPlans() {
    const rows = this.loadPlansRaw()
    const blocked = new Set(
      (this.loadDeletedRowIds().plans || []).map((value) => String(value))
    )
    if (!blocked.size) return rows
    return rows.filter((row) => row && !planRowTombstoned(row, blocked))
  },
  nextPlanId() {
    const max = this.loadPlansRaw().reduce((acc, row) => {
      const n = Number(row?.id)
      return Number.isFinite(n) && n > acc ? n : acc
    }, 0)
    return max + 1
  },
  plansForBuilding(buildingId, estateName) {
    const name = String(estateName || '').trim()
    return this.loadPlans().filter((row) => {
      if (sameId(row.buildingId, buildingId)) return true
      return Boolean(name) && String(row.estate || '').trim() === name
    })
  },
  savePlans(rows) {
    writeJson(KEYS.plans, rows)
  },
  savePlansForBuilding(buildingId, estateName, rows) {
    const id = String(buildingId ?? '')
    const name = String(estateName || '').trim()
    const others = this.loadPlansRaw().filter((row) => {
      const sameBuilding = Boolean(id) && String(row.buildingId ?? '') === id
      const sameEstate = Boolean(name) && String(row.estate || '').trim() === name
      return !sameBuilding && !sameEstate
    })
    return this.savePlans([...(rows || []), ...others])
  },
  loadWikiFavorites() {
    return new Set(readJson(KEYS.wikiFavorites, []))
  },
  saveWikiFavorites(set) {
    writeJson(KEYS.wikiFavorites, [...set])
  },
  loadWikiFiles() {
    return readJson(KEYS.wikiFiles, WIKI_FILE_SEED)
  },
  saveWikiFiles(rows) {
    writeJson(KEYS.wikiFiles, rows)
  },
  loadBuildingNews() {
    return readJson(KEYS.buildingNews, BUILDING_NEWS_SEED)
  },
  saveBuildingNews(rows) {
    return writeJson(KEYS.buildingNews, rows)
  },
  loadBuildingNewsMedia() {
    return readRecord(KEYS.buildingNewsMedia, {})
  },
  saveBuildingNewsMedia(map) {
    return writeRecord(KEYS.buildingNewsMedia, map)
  },
  attachNewsMedia(items) {
    const mediaMap = this.loadBuildingNewsMedia()
    return items.map((item) => {
      const cached = mediaMap[String(item.id)]
      const mediaPreviews = Array.isArray(cached) && cached.length ? cached : item.mediaPreviews || []
      return {
        ...item,
        mediaPreviews,
        hasMedia: Boolean(mediaPreviews.length) || Boolean(item.hasMedia)
      }
    })
  },
  persistNewsMedia(entryId, previews) {
    const stable = (previews || []).filter((src) => {
      if (!src || typeof src !== 'string') return false
      if (src.startsWith('blob:') || src.startsWith('data:')) return false
      return true
    })
    if (!stable.length) return false
    const map = this.loadBuildingNewsMedia()
    map[String(entryId)] = stable
    return this.saveBuildingNewsMedia(map)
  },
  hiddenSeedFloorPlanIdsFor(buildingId) {
    const id = String(buildingId ?? '')
    const prefix = `${id}::`
    return new Set(
      (this.loadDeletedRowIds().seedFloorPlans || [])
        .map(String)
        .filter((key) => key.startsWith(prefix))
        .map((key) => key.slice(prefix.length))
    )
  },
  rememberHiddenSeedFloorPlan(buildingId, unitId) {
    const bid = String(buildingId ?? '').trim()
    const uid = String(unitId ?? '').trim()
    if (!bid || !uid) return
    this.rememberDeletedRow('seedFloorPlans', `${bid}::${uid}`)
  },
  unitsForBuilding(buildingId) {
    const id = String(buildingId)
    const hidden = this.hiddenSeedFloorPlanIdsFor(id)
    const dropHidden = (rows) =>
      hidden.size ? rows.filter((u) => !hidden.has(String(u.id))) : rows
    const custom = BUILDING_UNIT_SEED.filter((u) => String(u.buildingId) === id)
    if (custom.length) return dropHidden(custom)
    return dropHidden(
      BUILDING_UNIT_SEED.filter((u) => String(u.buildingId) === '0').map((u) => ({ ...u, buildingId: id }))
    )
  },
  newsForBuilding(buildingId) {
    return this.loadBuildingNews().filter((row) => sameId(row.buildingId, buildingId))
  },
  loadBuildingSweeps() {
    return readJson(KEYS.buildingSweeps, BUILDING_SWEEP_SEED)
  },
  saveBuildingSweeps(rows) {
    return writeJson(KEYS.buildingSweeps, rows)
  },
  loadBuildingSweepBlocks() {
    return dedupeBuildingSweepBlocks(readJson(KEYS.buildingSweepBlocks, BUILDING_SWEEP_BLOCK_SEED))
  },
  saveBuildingSweepBlocks(rows) {
    return writeJson(KEYS.buildingSweepBlocks, dedupeBuildingSweepBlocks(rows))
  },
  sweepBlocksForBuilding(buildingId, estateName) {
    const name = String(estateName || '').trim()
    return this.loadBuildingSweepBlocks().filter(
      (row) => sameId(row.buildingId, buildingId) || (Boolean(name) && String(row.estate || '').trim() === name)
    )
  },
  loadUnitGalleries() {
    return readJson(KEYS.unitGalleries, [])
  },
  saveUnitGalleries(rows) {
    return writeJson(KEYS.unitGalleries, rows)
  },
  unitGalleriesForBuilding(buildingId, unitId) {
    const rows = this.loadUnitGalleries().filter((row) => String(row.buildingId) === String(buildingId))
    if (unitId == null || unitId === '') return rows
    return rows.filter((row) => String(row.unitId || '') === String(unitId))
  },
  loadUnitGalleryImages() {
    return readJson(KEYS.unitGalleryImages, [])
  },
  saveUnitGalleryImages(rows) {
    return writeJson(KEYS.unitGalleryImages, rows)
  },
  unitGalleryImagesForFolder(folderId) {
    return this.loadUnitGalleryImages().filter((row) => String(row.folderId) === String(folderId))
  },
  loadUnitGalleryLinks() {
    return readJson(KEYS.unitGalleryLinks, [])
  },
  saveUnitGalleryLinks(rows) {
    return writeJson(KEYS.unitGalleryLinks, rows)
  },
  unitGalleryLinksForFolder(folderId) {
    return this.loadUnitGalleryLinks().filter((row) => String(row.folderId) === String(folderId))
  },
  sweepsForBuilding(buildingId, estateName) {
    const name = String(estateName || '').trim()
    return this.loadBuildingSweeps().filter(
      (row) => sameId(row.buildingId, buildingId) || (Boolean(name) && String(row.estate || '').trim() === name)
    )
  }
}