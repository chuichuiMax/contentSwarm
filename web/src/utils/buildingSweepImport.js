import {
  SWEEP_COMPETITOR_OPTIONS,
  SWEEP_DECOR_OPTIONS,
  SWEEP_DEFAULT_SITUATION,
  SWEEP_LAYOUT_OPTIONS
} from '../data/adminPlatformSeed.js'

const INSTRUCTION_MARKERS = ['填写说明', '家装顾问需每月']

const COMPETITOR_ALIASES = {
  鸿扬: '其他',
  自装: '其他',
  MJ: '名匠',
  DS: '点石',
  MD: '名匠',
  ZZ: '其他',
  点石: '点石',
  名匠: '名匠',
  千思: '千思',
  创意: '创意',
  丽尔曼顿: '丽尔曼顿'
}

function cellText(value) {
  if (value == null || value === '') return ''
  if (typeof value === 'number' && Number.isFinite(value)) {
    return Number.isInteger(value) ? String(value) : String(value).replace(/\.0+$/, '')
  }
  return String(value).replace(/\s+/g, ' ').trim()
}

function isInstructionRow(row) {
  const head = cellText(row?.[0])
  return INSTRUCTION_MARKERS.some((mark) => head.includes(mark))
}

function isLegacyHeaderRow(row) {
  return cellText(row?.[0]) === '户型' && cellText(row?.[1]) === '门牌号'
}

function isSimpleHeaderRow(row) {
  return cellText(row?.[0]) === '门牌号'
}

function normalizeLayout(raw) {
  const text = cellText(raw)
  if (!text) return ''
  const normalized = text.replace(/2厅/g, '两厅').replace(/1厅/g, '一厅')
  if (SWEEP_LAYOUT_OPTIONS.includes(normalized)) return normalized
  if (normalized === '3房两厅' || normalized === '3房2厅') return '3房两厅'
  if (SWEEP_LAYOUT_OPTIONS.includes(text)) return text
  return SWEEP_LAYOUT_OPTIONS.includes('其他') ? '其他' : normalized
}

function mapDecorStatus(raw) {
  const s = cellText(raw).toUpperCase()
  if (!s) return ''
  if (s === 'V' || s === '√' || s.includes('鸿扬')) return '√ (已选鸿扬)'
  if (s === 'X') return 'X (已装修)'
  if (s.includes('跟进')) return '跟进中（有资源）'
  return ''
}

function mapCompetitor(tag, decorStatus) {
  const key = cellText(tag)
  if (key && COMPETITOR_ALIASES[key]) return COMPETITOR_ALIASES[key]
  if (key && SWEEP_COMPETITOR_OPTIONS.includes(key)) return key
  if (decorStatus === '√ (已选鸿扬)') return '其他'
  if (decorStatus === 'X (已装修)') return '其他'
  if (decorStatus?.includes('跟进')) return '点石'
  return '其他'
}

function mapSituation(tag, decorStatus) {
  const key = cellText(tag)
  if (key) return key
  return SWEEP_DEFAULT_SITUATION[decorStatus] || ''
}

/** 新模板单侧：门牌、装修方式、现状/竞品缩写 */
function parseSweepSimpleSide(row, startCol) {
  const doorNo = cellText(row[startCol])
  const decorRaw = row[startCol + 1]
  const tag = row[startCol + 2]
  if (!doorNo) return null
  const decorStatus = mapDecorStatus(decorRaw)
  if (!decorStatus || !SWEEP_DECOR_OPTIONS.includes(decorStatus)) return null
  const situation = mapSituation(tag, decorStatus)
  const competitor = mapCompetitor(tag, decorStatus)
  return { doorNo, decorStatus, situation, competitor }
}

/** 旧模板单侧 6 列（仅解析门牌与装修，忽略户型/姓名/面积） */
export function parseSweepLegacySide(row, startCol) {
  const doorNo = cellText(row[startCol + 1])
  const decorRaw = row[startCol + 4]
  const tag = row[startCol + 5]
  if (!doorNo) return null
  const decorStatus = mapDecorStatus(decorRaw)
  if (!decorStatus || !SWEEP_DECOR_OPTIONS.includes(decorStatus)) return null
  const situation = mapSituation(tag, decorStatus)
  const competitor = mapCompetitor(tag, decorStatus)
  return { doorNo, decorStatus, situation, competitor }
}

/** @deprecated 保留别名供测试引用 */
export function parseSweepTemplateSide(row, startCol) {
  return parseSweepLegacySide(row, startCol)
}

/** 从 xlsx 读出的二维数组解析扫楼表（支持左右双栏）。 */
export function parseSweepTemplateMatrix(matrix) {
  const rows = Array.isArray(matrix) ? matrix : []
  const header = rows[1]
  const simple = isSimpleHeaderRow(header)
  const startCols = simple ? [0, 4] : [0, 7]
  const parseSide = simple ? parseSweepSimpleSide : parseSweepLegacySide
  const parsed = []
  for (let index = 0; index < rows.length; index += 1) {
    const row = rows[index]
    if (!Array.isArray(row) || isInstructionRow(row)) break
    if (index <= 1 || isSimpleHeaderRow(row) || isLegacyHeaderRow(row)) continue
    for (const startCol of startCols) {
      const entry = parseSide(row, startCol)
      if (entry) parsed.push(entry)
    }
  }
  return parsed
}

export async function readSweepWorkbook(arrayBuffer) {
  const XLSX = await import('xlsx')
  const workbook = XLSX.read(arrayBuffer, { type: 'array' })
  const sheetName = workbook.SheetNames[0]
  const sheet = workbook.Sheets[sheetName]
  const matrix = XLSX.utils.sheet_to_json(sheet, { header: 1, defval: '' })
  return parseSweepTemplateMatrix(matrix)
}

function nextNumericSweepId(existingRows) {
  const nums = (Array.isArray(existingRows) ? existingRows : []).map((row) => {
    const n = Number(String(row?.id ?? '').replace(/\D/g, ''))
    return Number.isFinite(n) ? n : 0
  })
  return (nums.length ? Math.max(...nums) : 0) + 1
}

function layoutToTemplate(layout) {
  return String(layout || '')
    .replace(/两厅/g, '2厅')
    .replace(/一厅/g, '1厅')
    .trim()
}

function decorToTemplateCode(decorStatus) {
  const s = String(decorStatus || '').trim()
  if (s === '√ (已选鸿扬)') return 'V'
  if (s === 'X (已装修)') return 'X'
  if (s.includes('跟进')) return '跟进中'
  return s
}

function situationTag(row) {
  const situation = cellText(row?.situation)
  if (situation) return situation
  const competitor = cellText(row?.competitor)
  return competitor
}

function safeFileBaseName(name) {
  const base = String(name || '楼盘')
    .trim()
    .replace(/[\\/:*?"<>|]/g, '_')
    .slice(0, 40)
  return base || '楼盘'
}

/** 生成与导入模板兼容的二维表（左右双栏）。 */
export function buildSweepExportMatrix(rows, { buildingName = '' } = {}) {
  const list = (Array.isArray(rows) ? rows : []).filter((row) => row && cellText(row.doorNo))
  const estate = String(buildingName || list[0]?.estate || 'xx楼盘').trim() || 'xx楼盘'
  const matrix = [
    [`${estate}扫楼表`],
    ['门牌号', '选择的\n装修方式', '', '', '门牌号', '选择的\n装修方式', '']
  ]
  for (let i = 0; i < list.length; i += 2) {
    const line = new Array(7).fill('')
    const fillSide = (row, startCol) => {
      if (!row) return
      line[startCol] = cellText(row.doorNo)
      line[startCol + 1] = decorToTemplateCode(row.decorStatus)
      line[startCol + 2] = situationTag(row)
    }
    fillSide(list[i], 0)
    fillSide(list[i + 1], 4)
    matrix.push(line)
  }
  return matrix
}

export async function downloadSweepWorkbook(rows, { buildingName = '' } = {}) {
  const matrix = buildSweepExportMatrix(rows, { buildingName })
  if (matrix.length <= 2) {
    throw new Error('没有可导出的扫楼记录')
  }
  const XLSX = await import('xlsx')
  const sheet = XLSX.utils.aoa_to_sheet(matrix)
  const book = XLSX.utils.book_new()
  XLSX.utils.book_append_sheet(book, sheet, '扫楼表')
  const fileName = `${safeFileBaseName(buildingName || rows?.[0]?.estate)}扫楼表.xlsx`
  XLSX.writeFile(book, fileName)
  return fileName
}

export const SWEEP_SEARCH_KEYS = [
  'doorNo',
  'estate',
  'filler',
  'situation',
  'decorStatus',
  'competitor',
  'filledAt'
]

export function filterSweepRows(rows, { decor, keyword } = {}) {
  let list = Array.isArray(rows) ? [...rows] : []
  if (decor) list = list.filter((row) => row.decorStatus === decor)
  const q = String(keyword || '').trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      SWEEP_SEARCH_KEYS.some((key) => String(row[key] ?? '').toLowerCase().includes(q))
    )
  }
  return list
}

export function buildSweepEntries(parsedRows, { building, filler, existingRows = [] }) {
  const estate = String(building?.name || '').trim()
  const buildingId = building?.id
  const author = String(filler || '当前用户').trim() || '当前用户'
  const filledAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
  let nextId = nextNumericSweepId(existingRows)
  return parsedRows.map((row) => ({
    id: nextId++,
    buildingId,
    estate,
    doorNo: row.doorNo,
    decorStatus: row.decorStatus,
    situation: row.situation,
    competitor: row.competitor,
    filler: author,
    filledAt
  }))
}