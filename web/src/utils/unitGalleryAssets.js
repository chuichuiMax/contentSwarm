/** 与小程序 `admin-platform-unit-galleries.mjs` 保持一致 */

import { unitGalleryMaterialNeedsSpace } from '@/constants/unitGalleryMaterialTabs'
import { normalizeUnitGalleryScheme } from '@/constants/unitGallerySchemes'
import { mergeListRows } from '@/utils/adminPlatformListMerge'
import { resolveFileIconUrl } from '@/utils/file_icon'

const UNIT_GALLERY_VIDEO_EXT = /\.(mp4|mov|webm|m4v)(\?|#|$)/i
const UNIT_GALLERY_PDF_EXT = /\.pdf(\?|#|$)/i
const UNIT_GALLERY_WORD_EXT = /\.docx?(\?|#|$)/i
const UNIT_GALLERY_EXCEL_EXT = /\.xls[x]?(\?|#|$)/i
const UNIT_GALLERY_PPT_EXT = /\.pptx?(\?|#|$)/i
const UNIT_GALLERY_CAD_EXT = /\.(dwg|dxf)(\?|#|$)/i

const DOC_MEDIA_KINDS = new Set(['pdf', 'word', 'excel', 'ppt', 'cad'])

const DOC_STUB_NAMES = {
  pdf: 'file.pdf',
  word: 'file.docx',
  excel: 'file.xlsx',
  ppt: 'file.pptx',
  cad: 'file.dwg'
}

export const UNIT_GALLERY_DOC_LABELS = {
  pdf: 'PDF',
  word: 'Word',
  excel: 'Excel',
  ppt: 'PPT',
  cad: 'CAD'
}

export function unitGalleryItemMediaType(item) {
  const raw = String(item?.mediaType || '').toLowerCase()
  if (['image', 'video', 'pdf', 'word', 'excel', 'ppt', 'cad'].includes(raw)) return raw
  const url = String(item?.url || '')
  if (isUnitGalleryVideoItem({ url })) return 'video'
  if (UNIT_GALLERY_CAD_EXT.test(url)) return 'cad'
  if (UNIT_GALLERY_PDF_EXT.test(url)) return 'pdf'
  if (UNIT_GALLERY_WORD_EXT.test(url)) return 'word'
  if (UNIT_GALLERY_EXCEL_EXT.test(url)) return 'excel'
  if (UNIT_GALLERY_PPT_EXT.test(url)) return 'ppt'
  return 'image'
}

export function isUnitGalleryVideoItem(item) {
  if (item?.mediaType === 'video') return true
  if (item?.mediaType === 'image') return false
  return UNIT_GALLERY_VIDEO_EXT.test(String(item?.url || ''))
}

export function isUnitGalleryDocumentItem(item) {
  return DOC_MEDIA_KINDS.has(unitGalleryItemMediaType(item))
}

export function unitGalleryDocumentLabel(kind) {
  return UNIT_GALLERY_DOC_LABELS[kind] || '文档'
}

export function unitGalleryDocumentIconUrl(kind) {
  const stub = DOC_STUB_NAMES[kind] || DOC_STUB_NAMES.pdf
  return resolveFileIconUrl(stub)
}

export function isUnitGalleryVideoFile(file) {
  if (!file) return false
  const type = String(file.type || '').toLowerCase()
  if (type.startsWith('video/')) return true
  if (type.startsWith('image/')) return false
  if (type === 'application/pdf') return false
  return UNIT_GALLERY_VIDEO_EXT.test(String(file.name || ''))
}

export function mediaKindFromUnitGalleryFile(file) {
  if (!file) return null
  const type = String(file.type || '').toLowerCase()
  const name = String(file.name || '').toLowerCase()
  if (isUnitGalleryVideoFile(file)) return 'video'
  if (type === 'application/pdf' || UNIT_GALLERY_PDF_EXT.test(name)) return 'pdf'
  if (type.includes('word') || type === 'application/msword' || UNIT_GALLERY_WORD_EXT.test(name)) return 'word'
  if (type.includes('spreadsheet') || type.includes('excel') || UNIT_GALLERY_EXCEL_EXT.test(name)) return 'excel'
  if (type.includes('presentation') || type.includes('powerpoint') || UNIT_GALLERY_PPT_EXT.test(name)) {
    return 'ppt'
  }
  if (type.includes('dwg') || type === 'application/acad' || type === 'application/x-dwg' || UNIT_GALLERY_CAD_EXT.test(name)) {
    return 'cad'
  }
  if (type.startsWith('image/') || /\.(jpe?g|png|webp|gif|heic|heif)$/.test(name)) return 'image'
  return null
}

export function normalizeUnitGalleryStoredUrl(url) {
  let raw = String(url || '').split('?')[0].split('#')[0].trim()
  if (!raw) return raw
  if (raw.startsWith('/public/http')) {
    return normalizeUnitGalleryStoredUrl(raw.slice('/public/'.length))
  }
  if (raw.startsWith('/public/')) return raw
  try {
    if (/^https?:\/\//i.test(raw)) {
      const { pathname } = new URL(raw)
      if (pathname.startsWith('/public/')) return pathname
      for (const marker of [
        '/images/estate-unit-gallery/',
        '/videos/estate-unit-gallery/',
        '/files/estate-unit-gallery/',
        '/images/estate-',
        '/videos/estate-',
        '/files/estate-'
      ]) {
        const idx = pathname.indexOf(marker)
        if (idx >= 0) return `/public${pathname.slice(idx)}`
      }
      if (/^\/(images|videos|files)\//.test(pathname)) return `/public${pathname}`
    }
  } catch {
    return raw
  }
  if (/^(images|videos|files)\//.test(raw)) return `/public/${raw.replace(/^\/+/, '')}`
  if (/^(images|videos|files)\/estate-unit-gallery\//.test(raw)) return `/public/${raw}`
  if (raw.startsWith('public/')) return `/${raw}`
  return raw
}

export function normalizeUnitGalleryLinkUrl(url) {
  const raw = String(url || '').trim()
  if (!raw) return ''
  if (/^https?:\/\//i.test(raw)) return raw
  return `https://${raw.replace(/^\/+/, '')}`
}

function unitGalleryListRowKey(row) {
  if (row?.id != null && row.id !== '') return String(row.id)
  const url = normalizeUnitGalleryStoredUrl(row?.url) || normalizeUnitGalleryLinkUrl(row?.url)
  return url || ''
}

export function mergeUnitGalleryLinksFromServer(store, folderId, serverRows) {
  const fid = String(folderId || '').trim()
  if (!fid || !store) return []
  const remote = (Array.isArray(serverRows) ? serverRows : []).map((row) => ({
    ...row,
    url: normalizeUnitGalleryLinkUrl(row.url)
  }))
  const localFolder = store.loadUnitGalleryLinks().filter((row) => String(row.folderId) === fid)
  const mergedFolder = mergeListRows(localFolder, remote, { rowKey: unitGalleryListRowKey })
  const others = store.loadUnitGalleryLinks().filter((row) => String(row.folderId) !== fid)
  store.saveUnitGalleryLinks([...mergedFolder, ...others])
  return mergedFolder
}

/** 「客厅1」「客厅2」：同文件夹 + 素材类型 + 空间下递增 */
export function parseUnitGallerySpaceSequence(name, space) {
  const label = String(name || '').trim()
  const room = String(space || '').trim()
  if (!room || !label.startsWith(room)) return 0
  const suffix = label.slice(room.length)
  const matched = /^(\d+)$/.exec(suffix)
  return matched ? Number(matched[1]) : 0
}

function unitGalleryRowsForScheme(rows, scheme) {
  const target = normalizeUnitGalleryScheme(scheme)
  return (Array.isArray(rows) ? rows : []).filter(
    (row) => row && typeof row === 'object' && normalizeUnitGalleryScheme(row.scheme) === target
  )
}

export function maxUnitGallerySpaceSequence(rows, space, materialType, scheme) {
  const room = String(space || '').trim()
  const type = String(materialType || '').trim()
  if (!room || !type) return 0
  const scoped =
    scheme != null && String(scheme).trim() ? unitGalleryRowsForScheme(rows, scheme) : rows
  let max = 0
  for (const row of Array.isArray(scoped) ? scoped : []) {
    if (String(row.materialType || '').trim() !== type) continue
    const rowSpace = String(row.space || '').trim()
    if (rowSpace && rowSpace !== room) continue
    max = Math.max(max, parseUnitGallerySpaceSequence(row.name, room))
  }
  return max
}

function unitGalleryFileNamePrefix(materialType) {
  const type = String(materialType || '').trim()
  if (type === '平面图') return '平面'
  return type || '素材'
}

function maxUnitGalleryTypeSequence(rows, materialType, scheme) {
  const type = String(materialType || '').trim()
  if (!type) return 0
  const prefix = unitGalleryFileNamePrefix(type)
  const scoped =
    scheme != null && String(scheme).trim() ? unitGalleryRowsForScheme(rows, scheme) : rows
  let max = 0
  for (const row of Array.isArray(scoped) ? scoped : []) {
    if (String(row.materialType || '').trim() !== type) continue
    const label = String(row.name || '').trim()
    for (const head of [prefix, type]) {
      const matched = new RegExp(`^${head}(\\d+)$`).exec(label)
      if (matched) max = Math.max(max, Number(matched[1]))
    }
  }
  return max
}

function parseUnitGalleryTypeSequence(name, materialType) {
  const type = String(materialType || '').trim()
  const label = String(name || '').trim()
  if (!type || !label) return 0
  const prefix = unitGalleryFileNamePrefix(type)
  for (const head of [prefix, type]) {
    const matched = new RegExp(`^${head}(\\d+)$`).exec(label)
    if (matched) return Number(matched[1])
  }
  return 0
}

/** 按文件夹 + 方案 + 类型 (+ 空间) 重新编号展示名（客厅1、平面2…） */
export function renumberUnitGalleryImageNames(rows) {
  if (!Array.isArray(rows)) return []
  const groupKey = (row) =>
    [
      String(row.folderId || ''),
      normalizeUnitGalleryScheme(row.scheme),
      String(row.materialType || '').trim(),
      unitGalleryMaterialNeedsSpace(row.materialType) ? String(row.space || '').trim() : ''
    ].join('\0')

  const groups = new Map()
  for (const row of rows) {
    if (!row || typeof row !== 'object') continue
    const key = groupKey(row)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(row)
  }

  const byId = new Map(rows.map((row) => [String(row.id), { ...row }]))
  for (const list of groups.values()) {
    const sample = list[0]
    const type = String(sample.materialType || '').trim()
    const room = unitGalleryMaterialNeedsSpace(type) ? String(sample.space || '').trim() : ''
    const sorted = [...list].sort((a, b) => {
      const sa = room ? parseUnitGallerySpaceSequence(a.name, room) : parseUnitGalleryTypeSequence(a.name, type)
      const sb = room ? parseUnitGallerySpaceSequence(b.name, room) : parseUnitGalleryTypeSequence(b.name, type)
      if (sa !== sb) return sa - sb
      return String(a.id || '').localeCompare(String(b.id || ''))
    })
    sorted.forEach((row, index) => {
      const name = room
        ? `${room}${index + 1}`
        : `${unitGalleryFileNamePrefix(type)}${index + 1}`
      const current = byId.get(String(row.id))
      if (current) current.name = name
    })
  }
  return rows.map((row) => byId.get(String(row.id)) || row)
}

export function nextUnitGallerySpaceFileNames({ space, materialType, existingRows, count, scheme }) {
  const total = Math.max(1, Number(count) || 1)
  const room = String(space || '').trim()
  const type = String(materialType || '').trim()
  if (!room || !unitGalleryMaterialNeedsSpace(materialType)) {
    const prefix = unitGalleryFileNamePrefix(type)
    const start = maxUnitGalleryTypeSequence(existingRows, type, scheme)
    return Array.from({ length: total }, (_, i) => `${prefix}${start + i + 1}`)
  }
  const start = maxUnitGallerySpaceSequence(existingRows, room, type, scheme)
  return Array.from({ length: total }, (_, i) => `${room}${start + i + 1}`)
}

export function mergeUnitGalleryImagesFromServer(store, folderId, serverRows) {
  const fid = String(folderId || '').trim()
  if (!fid || !store) return []
  const remote = (Array.isArray(serverRows) ? serverRows : []).map((row) => ({
    ...row,
    url: normalizeUnitGalleryStoredUrl(row.url),
    mediaType: row.mediaType || unitGalleryItemMediaType(row)
  }))
  const localFolder = store.loadUnitGalleryImages().filter((row) => String(row.folderId) === fid)
  const mergedFolder = mergeListRows(localFolder, remote, { rowKey: unitGalleryListRowKey })
  const others = store.loadUnitGalleryImages().filter((row) => String(row.folderId) !== fid)
  store.saveUnitGalleryImages([...mergedFolder, ...others])
  return mergedFolder
}