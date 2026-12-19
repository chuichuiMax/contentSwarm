import { assetUrl } from '@/utils/assetUrl'

export const PLAN_FILE_ACCEPT = '.doc,.docx,.xls,.xlsx,.pdf,.dwg,.dxf'

/** 单次上传允许附带的方案文件数上限 */
export const MAX_PLAN_UPLOAD_FILES = 20

const PLAN_FILE_KINDS = {
  doc: 'word',
  docx: 'word',
  xls: 'excel',
  xlsx: 'excel',
  pdf: 'pdf',
  dwg: 'cad',
  dxf: 'cad'
}

export const PLAN_KIND_LABELS = {
  word: 'Word',
  excel: 'Excel',
  pdf: 'PDF',
  cad: 'CAD'
}

export function takePlanFile(file) {
  const name = String(file?.name || '')
  const ext = name.includes('.') ? name.split('.').pop().toLowerCase() : ''
  let kind = PLAN_FILE_KINDS[ext]
  if (!kind) {
    const type = String(file?.type || '').toLowerCase()
    if (type.includes('dwg') || type === 'application/acad' || type === 'application/x-dwg') kind = 'cad'
    else if (type.includes('dxf') || type === 'application/dxf') kind = 'cad'
  }
  if (!kind) return null
  return { name, kind, file }
}

export function planFileLabel(files) {
  if (!files.length) return ''
  if (files.length === 1) return files[0].name
  return files.map((item) => item.name).join('、')
}

/** 一次上传多个文件时，每个文件对应列表中的一条方案记录 */
export function planRecordsFromUploads(uploaded, context) {
  const {
    startId,
    estate,
    buildingId = '',
    province = '湖南省',
    city = '长沙市',
    district = '—',
    uploader,
    uploadedAt
  } = context
  return uploaded.map((file, index) => ({
    id: startId + index,
    estate,
    buildingId,
    province,
    city,
    district,
    layout: '—',
    fileName: file.name,
    files: [{ name: file.name, url: file.url, kind: file.kind }],
    fileUrl: file.url,
    fileKinds: [file.kind],
    state: '上传成功',
    uploader,
    uploadedAt
  }))
}

export function openPlanFiles(record) {
  const listed = Array.isArray(record?.files) ? record.files.filter((item) => item?.url) : []
  if (!listed.length && record?.fileUrl) listed.push({ url: record.fileUrl })
  const urls = listed.map((item) => assetUrl(item.url))
  for (const url of urls) window.open(url, '_blank')
  return urls.length > 0
}
