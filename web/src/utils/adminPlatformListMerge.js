/** PC / 小程序 bundle 列表合并：同 id 取 revision 较新的行（扫楼编辑等跨端同步） */

const REVISION_KEYS = ['filledAt', 'uploadedAt', 'publishedAt', 'updatedAt', 'createdAt']

export function parseLooseDateTime(value) {
  const s = String(value ?? '').trim()
  if (!s) return 0
  const m = s.match(
    /^(\d{4})[./-]?(\d{1,2})[./-]?(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/
  )
  if (m) {
    const iso = `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}T${String(m[4] ?? '0').padStart(2, '0')}:${m[5] ?? '00'}:${m[6] ?? '00'}`
    const t = Date.parse(iso)
    return Number.isNaN(t) ? 0 : t
  }
  const t = Date.parse(s)
  return Number.isNaN(t) ? 0 : t
}

export function rowRevision(row) {
  if (!row || typeof row !== 'object') return 0
  let max = 0
  for (const key of REVISION_KEYS) {
    max = Math.max(max, parseLooseDateTime(row[key]))
  }
  return max
}

export function pickNewerRow(left, right) {
  const a = rowRevision(left)
  const b = rowRevision(right)
  if (a !== b) return a > b ? left : right
  return right ?? left
}

export function mergeListRows(local, remote, { rowKey }) {
  const byKey = new Map()
  for (const row of [...(local || []), ...(remote || [])]) {
    const key = rowKey(row)
    if (!key) continue
    const existing = byKey.get(key)
    byKey.set(key, existing ? pickNewerRow(existing, row) : row)
  }
  const merged = []
  const seen = new Set()
  for (const row of [...(remote || []), ...(local || [])]) {
    const key = rowKey(row)
    if (!key || seen.has(key)) continue
    seen.add(key)
    merged.push(byKey.get(key))
  }
  return merged
}