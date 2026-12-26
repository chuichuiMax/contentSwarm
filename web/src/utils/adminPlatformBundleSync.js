import { apiGet, apiPut } from '@/apis/base'
import { DATASET_NAMES, exportAdminPlatformBundle } from '@/utils/adminPlatformBundle'
import { mergeListRows } from '@/utils/adminPlatformListMerge'
import { dedupeBuildingSweepBlocks } from '@/utils/buildingSweepBlocks'
import { planRowTombstoned } from '@/utils/planFiles'

const BUNDLE_URL = '/api/estate-buildings/admin-platform/bundle'

let pendingTimer = null
let pendingEnsure = null

function savedBundle(bundle) {
  if (!bundle || typeof bundle !== 'object') return {}
  const saved = {}
  for (const name of DATASET_NAMES) {
    if (Object.prototype.hasOwnProperty.call(bundle, name)) saved[name] = bundle[name]
  }
  return saved
}

const LIST_DATASETS = [
  'plans',
  'buildingNews',
  'buildingSweeps',
  'buildingSweepBlocks',
  'unitGalleries',
  'unitGalleryImages',
  'unitGalleryLinks'
]
const PC_MASTER_DATASETS = []

function rowKey(row) {
  if (!row || typeof row !== 'object') return ''
  if (row.id == null || row.id === '') return JSON.stringify(row)
  return String(row.id)
}

/** 前期产品：同 numeric id 可能出现在不同楼盘，合并须带楼盘维度 */
function planRowKey(row) {
  if (!row || typeof row !== 'object') return ''
  if (row.id == null || row.id === '') return JSON.stringify(row)
  const scope = String(row.buildingId || '').trim() || String(row.estate || '').trim()
  return scope ? `${scope}::${String(row.id)}` : String(row.id)
}

function doorKey(row) {
  return `${row.buildingId}::${String(row.doorNo || '').trim()}`
}

function dropBlankIdDuplicates(rows) {
  const real = new Set(
    rows.filter((row) => row && row.id != null && row.id !== '' && String(row.doorNo || '').trim()).map(doorKey)
  )
  return rows.filter((row) => {
    if (!row || (row.id != null && row.id !== '')) return true
    const door = String(row.doorNo || '').trim()
    return !door || !real.has(doorKey(row))
  })
}

function mergeLists(local, remote, { listKey = '' } = {}) {
  const pickKey = listKey === 'plans' ? planRowKey : rowKey
  return dropBlankIdDuplicates(mergeListRows(local, remote, { rowKey: pickKey }))
}

function unionIds(left, right) {
  const seen = new Set()
  const merged = []
  for (const raw of [...(left || []), ...(right || [])]) {
    const key = raw == null ? '' : String(raw).trim()
    if (!key || seen.has(key)) continue
    seen.add(key)
    merged.push(key)
  }
  return merged
}

function mergeBundles(local, remote) {
  const names = new Set([...Object.keys(local || {}), ...Object.keys(remote || {})])
  const merged = { ...remote }
  for (const name of names) {
    if (!DATASET_NAMES.includes(name) || name === 'deletedRowIds') continue
    const left = local?.[name]
    const right = remote?.[name]
    if (PC_MASTER_DATASETS.includes(name)) {
      if (left != null) merged[name] = left
      continue
    }
    if (LIST_DATASETS.includes(name)) {
      let list = mergeLists(Array.isArray(left) ? left : [], Array.isArray(right) ? right : [], {
        listKey: name
      })
      if (name === 'buildingSweepBlocks') list = dedupeBuildingSweepBlocks(list)
      merged[name] = list
    } else if (right == null && left != null) {
      merged[name] = left
    }
  }
  const leftIds = local?.deletedRowIds && typeof local.deletedRowIds === 'object' ? local.deletedRowIds : {}
  const rightIds = remote?.deletedRowIds && typeof remote.deletedRowIds === 'object' ? remote.deletedRowIds : {}
  const tombstones = {}
  for (const name of new Set([...Object.keys(leftIds), ...Object.keys(rightIds)])) {
    const ids = unionIds(leftIds[name], rightIds[name])
    if (ids.length) tombstones[name] = ids
  }
  if (Object.keys(tombstones).length) merged.deletedRowIds = tombstones
  for (const name of LIST_DATASETS) {
    const blocked = new Set(tombstones[name] || [])
    if (!blocked.size || !Array.isArray(merged[name])) continue
    merged[name] = merged[name].filter((row) => {
      if (!row) return false
      if (name === 'plans') return !planRowTombstoned(row, blocked)
      return !blocked.has(String(row.id))
    })
  }
  return merged
}

function pushBundle(bundle) {
  return apiPut(BUNDLE_URL, { bundle })
}

/** PC 保存 localStorage 后推送 bundle，供小程序详情页拉取 */
export function scheduleAdminPlatformBundleSync() {
  if (pendingTimer) clearTimeout(pendingTimer)
  pendingTimer = setTimeout(() => {
    pendingTimer = null
    pushBundle(exportAdminPlatformBundle())
  }, 600)
}

/** 立即推送 bundle（链接编辑等需要服务端马上读到最新行） */
export async function flushAdminPlatformBundleSync() {
  if (pendingTimer) {
    clearTimeout(pendingTimer)
    pendingTimer = null
  }
  await pushBundle(exportAdminPlatformBundle())
}

/**
 * 打开楼盘页时和服务器对齐。
 * 服务器还没有数据时，把本机已保存的动态、方案、扫楼推上去。
 * 服务器已有数据时，PC 改读这份，避免和小程序各看各的。
 */
export function ensureAdminPlatformBundle() {
  if (!pendingEnsure) {
    pendingEnsure = reconcile().finally(() => {
      pendingEnsure = null
    })
  }
  return pendingEnsure
}

async function reconcile() {
  let remote = {}
  try {
    const data = await apiGet(BUNDLE_URL)
    remote = savedBundle(data?.bundle)
  } catch {
    return
  }
  const { adminPlatformStore } = await import('@/utils/adminPlatformStore')
  const local = exportAdminPlatformBundle()
  const merged = savedBundle(mergeBundles(local, remote))
  adminPlatformStore.replaceDatasets(merged)
  if (JSON.stringify(merged) !== JSON.stringify(remote)) await pushBundle(merged)
}