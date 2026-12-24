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

export function validateSweepBlockInput(normalized) {
  if (!normalized.buildingNo) return '请输入楼栋号'
  if (!normalized.floorCount) return '请输入有效楼层'
  if (!normalized.unitsPerFloor) return '请输入有效单层户数'
  return ''
}

export function createSweepBlock(building, payload, createdBy = '当前用户') {
  const normalized = normalizeSweepBlockInput(payload, building)
  const err = validateSweepBlockInput(normalized)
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

export function blockTitleLine(block) {
  const parts = [block?.buildingNo, block?.unitNo].filter((v) => String(v || '').trim())
  return parts.join(' ') || '楼栋'
}