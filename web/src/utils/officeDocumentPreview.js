import { assetUrl } from '@/utils/assetUrl'

const OFFICE_KINDS = new Set(['word', 'excel', 'ppt'])

/** 供 Office Online / 新窗口使用的站点绝对 HTTPS 地址 */
export function publicFileAbsoluteUrl(path) {
  const href = assetUrl(path)
  if (!href) return ''
  if (/^https?:\/\//i.test(href)) return href
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}${href.startsWith('/') ? href : `/${href}`}`
  }
  return href
}

export function usesOfficeOnlinePreview(kind) {
  return OFFICE_KINDS.has(String(kind || '').toLowerCase())
}

export function officeOnlineEmbedUrl(pathOrUrl) {
  const abs = publicFileAbsoluteUrl(pathOrUrl)
  if (!abs) return ''
  return `https://view.officeapps.live.com/op/view.aspx?src=${encodeURIComponent(abs)}`
}

/** 户型图库 / 百科图库文档预览：PDF 直链，Office 走在线查看器 */
export function documentEmbedPreviewSrc(path, kind) {
  const k = String(kind || '').toLowerCase()
  if (k === 'pdf') return publicFileAbsoluteUrl(path)
  if (usesOfficeOnlinePreview(k)) return officeOnlineEmbedUrl(path)
  return publicFileAbsoluteUrl(path)
}