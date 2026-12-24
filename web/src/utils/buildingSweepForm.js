/** 楼栋网格填报：装修方式 / 现状（与历史 SWEEP_DECOR_OPTIONS 导入数据并存） */

export const SWEEP_DECOR_SIMPLE_UNDECORATED = '未装修'
export const SWEEP_DECOR_SIMPLE_DECORATED = '已装修'

export const SWEEP_DECOR_SIMPLE_OPTIONS = [
  SWEEP_DECOR_SIMPLE_UNDECORATED,
  SWEEP_DECOR_SIMPLE_DECORATED
]

export const SWEEP_SITUATION_OPTIONS = [
  '自装',
  '鸿扬',
  '点石',
  '名匠',
  '千思',
  '丽尔曼顿',
  '老船匠',
  '金煌',
  '美迪',
  '其他'
]

export function sweepFormShowsSituation(decorStatus) {
  return String(decorStatus || '').trim() === SWEEP_DECOR_SIMPLE_DECORATED
}

export function decorStatusFromRow(row = {}) {
  const d = String(row.decorStatus || '').trim()
  if (d === SWEEP_DECOR_SIMPLE_UNDECORATED || d === SWEEP_DECOR_SIMPLE_DECORATED) return d
  if (d.includes('跟进') || d === '未装修') return SWEEP_DECOR_SIMPLE_UNDECORATED
  return SWEEP_DECOR_SIMPLE_DECORATED
}

export function situationLabelFromRow(row = {}) {
  if (decorStatusFromRow(row) === SWEEP_DECOR_SIMPLE_UNDECORATED) return ''
  const situation = String(row.situation || '').trim()
  if (situation && situation !== '未装修' && situation !== '竞品名称') {
    if (SWEEP_SITUATION_OPTIONS.includes(situation)) return situation
    return '其他'
  }
  const decor = String(row.decorStatus || '')
  if (decor.includes('鸿扬') || situation === '鸿扬') return '鸿扬'
  const competitor = String(row.competitor || '').trim()
  if (competitor && SWEEP_SITUATION_OPTIONS.includes(competitor)) return competitor
  return ''
}

export function situationOtherFromRow(row = {}) {
  const label = situationLabelFromRow(row)
  if (label !== '其他') return ''
  const situation = String(row.situation || '').trim()
  if (situation && !SWEEP_SITUATION_OPTIONS.includes(situation)) return situation
  return ''
}

export function rowToSweepForm(row = {}) {
  const decorStatus = decorStatusFromRow(row)
  const situation = situationLabelFromRow(row)
  return {
    customerName: row.customerName || '',
    layout: row.layout,
    doorNo: row.doorNo || '',
    area: row.area || '',
    decorStatus,
    situation,
    situationOther: situationOtherFromRow(row),
    competitor: undefined
  }
}

export function validateSweepFormFields(form = {}) {
  if (!String(form.customerName || '').trim()) return '请输入客户姓名'
  if (!form.layout || !String(form.doorNo || '').trim() || !String(form.area || '').trim()) {
    return '请完整填写户型、门牌号、面积'
  }
  if (!form.decorStatus) return '请选择装修方式'
  if (sweepFormShowsSituation(form.decorStatus)) {
    if (!form.situation) return '请选择现状'
    if (form.situation === '其他' && !String(form.situationOther || '').trim()) {
      return '请输入名称'
    }
  }
  return ''
}

export function sweepSituationForSave(form = {}) {
  const decorStatus = String(form.decorStatus || '').trim()
  if (decorStatus === SWEEP_DECOR_SIMPLE_UNDECORATED) return '未装修'
  if (form.situation === '其他') return String(form.situationOther || '').trim()
  return String(form.situation || '').trim()
}