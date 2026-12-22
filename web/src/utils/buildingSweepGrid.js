/** 房源动态楼栋网格：单元格与扫楼记录联动 */

export const SWEEP_DECOR_STATUS_RED = ['√ (已选鸿扬)', 'X (已装修)']
export const SWEEP_DECOR_SIMPLE_DECORATED = '已装修'
export const SWEEP_DECOR_SIMPLE_UNDECORATED = '未装修'

export function parseSweepPositiveInt(value, fallback = 0) {
  if (value == null || value === '') return fallback
  const n = Number.parseInt(String(value).replace(/[^\d]/g, ''), 10)
  return Number.isFinite(n) && n > 0 ? n : fallback
}

export function sweepGridCellIsRed(decorStatus) {
  const d = String(decorStatus || '').trim()
  if (d === SWEEP_DECOR_SIMPLE_UNDECORATED) return false
  if (d === SWEEP_DECOR_SIMPLE_DECORATED) return true
  return SWEEP_DECOR_STATUS_RED.includes(d)
}

export function sweepGridCellKey(blockId, floor, slot) {
  return `${blockId}::${floor}::${slot}`
}

export function findSweepForGridCell(rows, blockId, floor, slot) {
  const bid = String(blockId)
  const f = Number(floor)
  const s = Number(slot)
  return (Array.isArray(rows) ? rows : []).find(
    (row) =>
      String(row.blockId ?? '') === bid &&
      Number(row.floor) === f &&
      Number(row.slot) === s
  )
}

export function gridCellDoorLabel(sweep) {
  return String(sweep?.doorNo ?? '').trim()
}

/** 默认门牌：1 层 1 户 → 101，2 层 3 户 → 203 */
export function defaultDoorNoForGridCell(floor, slot) {
  const f = Number(floor)
  const s = Number(slot)
  if (!Number.isFinite(f) || f < 1 || !Number.isFinite(s) || s < 0) return ''
  return `${f}${String(s + 1).padStart(2, '0')}`
}

export function gridCellDisplayDoor(sweep, floor, slot) {
  const saved = gridCellDoorLabel(sweep)
  if (saved) return saved
  return defaultDoorNoForGridCell(floor, slot)
}

export function buildFloorIndices(block) {
  const count = parseSweepPositiveInt(block?.floorCount, 1)
  return Array.from({ length: count }, (_, i) => i + 1)
}

export function buildSlotIndices(block) {
  const count = parseSweepPositiveInt(block?.unitsPerFloor, 1)
  return Array.from({ length: count }, (_, i) => i)
}

export function formatSweepBlockTime(date = new Date()) {
  const d = date instanceof Date ? date : new Date(date)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}.${pad(d.getMonth() + 1)}.${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}