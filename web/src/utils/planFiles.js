import { assetUrl } from '@/utils/assetUrl'

export const PLAN_FILE_ACCEPT =
  '.doc,.docx,.xls,.xlsx,.pdf,.dwg,.dxf,.jpg,.jpeg,.png,.webp,.gif,image/*'

/** 单次上传允许附带的方案文件数上限 */
export const MAX_PLAN_UPLOAD_FILES = 20

const PLAN_FILE_KINDS = {
  doc: 'word',
  docx: 'word',
  xls: 'excel',
  xlsx: 'excel',
  pdf: 'pdf',
  dwg: 'cad',
  dxf: 'cad',
  jpg: 'image',
  jpeg: 'image',
  png: 'image',
  webp: 'image',
  gif: 'image'
}

export const PLAN_KIND_LABELS = {
  word: 'Word',
  excel: 'Excel',
  pdf: 'PDF',
  cad: 'CAD',
  image: '图片'
}

export function takePlanFile(file) {
  const name = String(file?.name || '')
  const ext = name.includes('.') ? name.split('.').pop().toLowerCase() : ''
  let kind = PLAN_FILE_KINDS[ext]
  if (!kind) {
    const type = String(file?.type || '').toLowerCase()
    if (type.startsWith('image/')) kind = 'image'
    else if (type.includes('dwg') || type === 'application/acad' || type === 'application/x-dwg') kind = 'cad'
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

export function planEstateScope(row) {
  return String(row?.buildingId || '').trim() || String(row?.estate || '').trim()
}

/** 与 bundle 合并、墓碑去重一致：优先楼盘作用域，兼容仅 id 的旧墓碑 */
export function planTombstoneKeys(row) {
  const rawId = row?.id
  if (rawId == null || rawId === '') return []
  const id = String(rawId)
  const scope = planEstateScope(row)
  return scope ? [`${scope}::${id}`, id] : [id]
}

export function planRowTombstoned(row, blocked) {
  if (!blocked || !blocked.size) return false
  return planTombstoneKeys(row).some((key) => blocked.has(key))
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
    productType = '',
    remark = '',
    uploader,
    uploaderUid = '',
    uploaderEmployeeId = '',
    uploadedAt
  } = context
  const type = String(productType || '').trim()
  const note = String(remark || '').trim()
  const estateName = String(estate || '').trim()
  const normalizedBuildingId =
    buildingId != null && buildingId !== '' ? String(buildingId) : ''
  return uploaded.map((file, index) => ({
    id: startId + index,
    estate: estateName,
    buildingId: normalizedBuildingId,
    province,
    city,
    district,
    layout: '—',
    productType: type,
    remark: note,
    fileName: file.name,
    files: [{ name: file.name, url: file.url, kind: file.kind }],
    fileUrl: file.url,
    fileKinds: [file.kind],
    state: '上传成功',
    uploader,
    uploaderUid: String(uploaderUid || '').trim(),
    uploaderEmployeeId: String(uploaderEmployeeId || '').trim(),
    uploadedAt
  }))
}

export function planRecordPrimaryKind(record) {
  const kinds = record?.fileKinds
  if (Array.isArray(kinds) && kinds[0]) return String(kinds[0])
  const files = record?.files
  if (Array.isArray(files) && files[0]?.kind) return String(files[0].kind)
  return ''
}

export function planRecordIsImage(record) {
  return planRecordPrimaryKind(record) === 'image'
}

export function planRecordPreviewUrl(record) {
  const raw = record?.fileUrl || (Array.isArray(record?.files) ? record.files[0]?.url : '')
  return raw ? assetUrl(raw) : ''
}

export function openPlanFiles(record) {
  const listed = Array.isArray(record?.files) ? record.files.filter((item) => item?.url) : []
  if (!listed.length && record?.fileUrl) listed.push({ url: record.fileUrl })
  const urls = listed.map((item) => assetUrl(item.url))
  for (const url of urls) window.open(url, '_blank')
  return urls.length > 0
}
