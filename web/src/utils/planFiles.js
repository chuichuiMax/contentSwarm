import { assetUrl } from '@/utils/assetUrl'

export const PLAN_FILE_ACCEPT = '.doc,.docx,.xls,.xlsx,.pdf'

const PLAN_FILE_KINDS = {
  doc: 'word',
  docx: 'word',
  xls: 'excel',
  xlsx: 'excel',
  pdf: 'pdf'
}

export function takePlanFile(file) {
  const name = String(file?.name || '')
  const ext = name.includes('.') ? name.split('.').pop().toLowerCase() : ''
  const kind = PLAN_FILE_KINDS[ext]
  if (!kind) return null
  return { name, kind, file }
}

export function planFileLabel(files) {
  if (!files.length) return ''
  if (files.length === 1) return files[0].name
  return files.map((item) => item.name).join('、')
}

export function openPlanFiles(record) {
  const listed = Array.isArray(record?.files) ? record.files.filter((item) => item?.url) : []
  if (!listed.length && record?.fileUrl) listed.push({ url: record.fileUrl })
  const urls = listed.map((item) => assetUrl(item.url))
  for (const url of urls) window.open(url, '_blank')
  return urls.length > 0
}
