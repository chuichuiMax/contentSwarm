function trimOrigin(origin) {
  return String(origin || '').replace(/\/$/, '') || (typeof window !== 'undefined' ? window.location.origin : '')
}

export function buildDesignerShareUrl(query = {}, origin) {
  const name = String(query.name || '').trim()
  if (!name) return ''
  const params = new URLSearchParams({ name })
  const store = String(query.store || '').trim()
  if (store) params.set('store', store)
  return `${trimOrigin(origin)}/share/designer?${params}`
}

export function buildPmQualificationShareUrl(query = {}, origin) {
  const employeeId = String(query.employeeId || '').trim()
  if (!employeeId) return ''
  const params = new URLSearchParams({ employeeId })
  const title = String(query.title || '').trim()
  if (title) params.set('title', title)
  return `${trimOrigin(origin)}/share/pm-qualification?${params}`
}

export function buildDesignerMpSharePath(query = {}) {
  const name = String(query.name || '').trim()
  if (!name) return ''
  const store = encodeURIComponent(String(query.store || '').trim())
  return `/pages/buildings/designer-profile?name=${encodeURIComponent(name)}&store=${store}`
}

export function buildPmQualificationMpSharePath(query = {}) {
  const employeeId = String(query.employeeId || '').trim()
  if (!employeeId) return ''
  const title = String(query.title || '').trim()
  const extra = title ? `&title=${encodeURIComponent(title)}` : ''
  return `/pages/buildings/pm-qualification?employeeId=${encodeURIComponent(employeeId)}${extra}`
}