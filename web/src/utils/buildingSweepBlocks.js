import { formatSweepBlockTime, parseSweepPositiveInt } from '@/utils/buildingSweepGrid'

function sameBuilding(row, building) {
  if (!building) return false
  const id = building.id
  const name = String(building.name || '').trim()
  if (id != null && id !== '' && String(row.buildingId ?? '') === String(id)) return true
  return Boolean(name && String(row.estate || '').trim() === name)
}

export function blocksForBuilding(building, allBlocks) {
  const list = Array.isArray(allBlocks) ? allBlocks : []
  if (!building) return []
  return list.filter((row) => sameBuilding(row, building))
}

export function nextSweepBlockId(rows) {
  const list = Array.isArray(rows) ? rows : []
  let max = 0
  for (const row of list) {
    const raw = String(row.id ?? '')
    const n = Number.parseInt(raw.replace(/\D/g, ''), 10)
    if (Number.isFinite(n)) max = Math.max(max, n)
  }
  return `bsb-${max + 1}`
}

export function normalizeSweepBlockInput(payload, building) {
  const floorCount = parseSweepPositiveInt(payload.floorCount, 0)
  const unitsPerFloor = parseSweepPositiveInt(payload.unitsPerFloor, 0)
  return {
    buildingId: building?.id,
    estate: building?.name || '',
    buildingNo: String(payload.buildingNo || '').trim(),
    unitNo: String(payload.unitNo || '').trim(),
    floorCount,
    unitsPerFloor,
    remark: String(payload.remark || '').trim().slice(0, 200),
    floorCountDisplay: payload.floorCountDisplay || `${floorCount}楼层`,
    unitsPerFloorDisplay: payload.unitsPerFloorDisplay || String(unitsPerFloor)
  }
}

/** 楼栋号 + 单元号比对键（1 / 1栋、2 / 2单元 视为相同） */
export function sweepBlockPairKey(buildingNo, unitNo) {
  const b = String(buildingNo || '')
    .trim()
    .replace(/栋$/u, '')
    .toLowerCase()
  const u = String(unitNo || '')
    .trim()
    .replace(/单元$/u, '')
    .toLowerCase()
  return `${b}\u0000${u}`
}

export function findSweepBlockDuplicate(existingBlocks, buildingNo, unitNo, { excludeId } = {}) {
  const key = sweepBlockPairKey(buildingNo, unitNo)
  const list = Array.isArray(existingBlocks) ? existingBlocks : []
  return (
    list.find((row) => {
      if (excludeId != null && String(row.id) === String(excludeId)) return false
      return sweepBlockPairKey(row.buildingNo, row.unitNo) === key
    }) || null
  )
}

function sweepBlockRevision(row = {}) {
  const raw = row.createdAt || row.filledAt || row.updatedAt || ''
  const s = String(raw).trim()
  if (!s) return 0
  const m = s.match(
    /^(\d{4})[./-]?(\d{1,2})[./-]?(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/
  )
  if (m) {
    const iso = `${m[1]}-${String(m[2]).padStart(2, '0')}-${String(m[3]).padStart(2, '0')}T${String(m[4] ?? '0').padStart(2, '0')}:${m[5] ?? '00'}:${m[6] ?? '00'}`
    const t = Date.parse(iso)
    return Number.isNaN(t) ? 0 : t
  }
  const t = Date.parse(s)
  return Number.isNaN(t) ? 0 : t
}

/** 同一楼盘下按楼栋号+单元号去重（bundle 合并或历史重复数据） */
export function dedupeBuildingSweepBlocks(rows) {
  const list = Array.isArray(rows) ? rows : []
  const best = new Map()
  for (const row of list) {
    if (!row || typeof row !== 'object') continue
    const scope = String(row.buildingId ?? '').trim() || String(row.estate || '').trim()
    if (!scope) continue
    const k = `${scope}\u0001${sweepBlockPairKey(row.buildingNo, row.unitNo)}`
    const prev = best.get(k)
    if (!prev || sweepBlockRevision(row) >= sweepBlockRevision(prev)) best.set(k, row)
  }
  const out = []
  const seen = new Set()
  for (const row of list) {
    if (!row || typeof row !== 'object') continue
    const scope = String(row.buildingId ?? '').trim() || String(row.estate || '').trim()
    if (!scope) {
      out.push(row)
      continue
    }
    const k = `${scope}\u0001${sweepBlockPairKey(row.buildingNo, row.unitNo)}`
    if (seen.has(k)) continue
    seen.add(k)
    out.push(best.get(k) || row)
  }
  return out
}

export function validateSweepBlockInput(normalized, existingBlocks = []) {
  if (!normalized.buildingNo) return '请输入楼栋号'
  if (!normalized.floorCount) return '请输入有效楼层'
  if (!normalized.unitsPerFloor) return '请输入有效单层户数'
  if (findSweepBlockDuplicate(existingBlocks, normalized.buildingNo, normalized.unitNo)) {
    return `已存在相同楼栋与单元：${formatSweepBlockListTitle(normalized)}`
  }
  return ''
}

export function createSweepBlock(building, payload, createdBy = '当前用户') {
  const normalized = normalizeSweepBlockInput(payload, building)
  const existingForBuilding = blocksForBuilding(building, payload.existingRows || [])
  const err = validateSweepBlockInput(normalized, existingForBuilding)
  if (err) return { error: err, row: null }
  const now = formatSweepBlockTime()
  const row = {
    id: payload.id || nextSweepBlockId(payload.existingRows || []),
    ...normalized,
    createdBy: String(createdBy || '').trim() || '当前用户',
    createdAt: now,
    filledAt: now
  }
  return { error: '', row }
}

function displayBuildingNo(raw) {
  const s = String(raw || '').trim()
  if (!s) return ''
  if (/栋$/u.test(s)) return s
  return `${s}栋`
}

function displayUnitNo(raw) {
  const s = String(raw || '').trim()
  if (!s) return ''
  if (/单元$/u.test(s)) return s
  return `${s}单元`
}

/** 列表/网格标题：1栋1单元（与小程序 formatSweepBlockListTitle 一致） */
export function formatSweepBlockListTitle(block = {}) {
  const building = displayBuildingNo(block.buildingNo)
  const unit = displayUnitNo(block.unitNo)
  if (building && unit) return `${building}${unit}`
  if (building) return building
  if (unit) return unit
  return '楼栋'
}

export function blockTitleLine(block) {
  return formatSweepBlockListTitle(block) || '楼栋'
}