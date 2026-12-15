function csvCell(value) {
  const text = String(value ?? '')
  if (/[",\r\n]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`
  }
  return text
}

/** 浏览器下载 CSV（含 UTF-8 BOM，便于 Excel 打开中文）。 */
export function downloadCsv(filename, headers, rows) {
  const headLine = headers.map(csvCell).join(',')
  const bodyLines = rows.map((row) => row.map(csvCell).join(','))
  const blob = new Blob([`\uFEFF${[headLine, ...bodyLines].join('\r\n')}`], {
    type: 'text/csv;charset=utf-8'
  })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
}