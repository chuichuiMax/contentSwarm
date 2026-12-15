export const copyTextToClipboard = async (value) => {
  const text = String(value ?? '')
  // HTTP 页面上 clipboard 接口存在但会拒绝，且 await 之后就失去了点击手势，回退复制也会失败。
  const secure = typeof window === 'undefined' || window.isSecureContext !== false

  if (secure && typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return
    } catch {
      // 安全上下文里仍可能被权限拒绝，继续走选区复制。
    }
  }

  if (
    typeof document === 'undefined' ||
    !document.body ||
    typeof document.execCommand !== 'function'
  ) {
    throw new Error('Clipboard API is unavailable')
  }

  const textArea = document.createElement('textarea')
  const activeElement = document.activeElement
  textArea.value = text
  textArea.setAttribute('readonly', '')
  textArea.style.position = 'fixed'
  textArea.style.opacity = '0'
  textArea.style.pointerEvents = 'none'
  document.body.appendChild(textArea)

  try {
    textArea.focus()
    textArea.select()
    textArea.setSelectionRange?.(0, text.length)
    if (!document.execCommand('copy')) {
      throw new Error('Clipboard copy command failed')
    }
  } finally {
    textArea.remove()
    activeElement?.focus?.()
  }
}
