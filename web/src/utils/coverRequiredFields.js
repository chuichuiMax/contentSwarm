const FACT_ROLES = new Set([
  'project_name',
  'project_name_en',
  'project_area',
  'designer',
  'completion_year',
  'brand_name',
  'design_style',
  'layout',
  'service_region',
  'target_audience',
  'process_type',
  'service_years',
  'job_position'
])

const ROLE_LABELS = {
  project_name: '楼盘信息',
  project_name_en: '项目英文名',
  project_area: '外框面积',
  designer: '设计师',
  completion_year: '完成年份',
  brand_name: '品牌名称',
  design_style: '设计风格',
  layout: '户型',
  service_region: '所在区域',
  target_audience: '目标人群',
  process_type: '工艺类型',
  service_years: '年限',
  job_position: '岗位'
}

const ROLE_KEYS = {
  project_name: ['楼盘信息', 'community_name', 'project_name', '项目名称', 'case_background'],
  project_name_en: ['项目英文名', 'project_name_en', 'community_name_en'],
  project_area: ['外框面积', '项目面积', 'project_area', 'area', 'house_area', 'quantity'],
  designer: ['设计师', 'designer', 'designer_name'],
  completion_year: ['完成年份', 'completion_year', 'year'],
  brand_name: ['品牌名称', 'brand_name'],
  design_style: ['设计风格', 'design_style', 'scene'],
  layout: ['户型', '房屋布局', '户型布局', 'layout', 'house_layout'],
  service_region: ['所在区域', 'region', 'city', 'location', 'serviceCity'],
  target_audience: ['目标人群', 'target_audience', 'audience'],
  process_type: ['工艺类型', 'process_type', '工艺名称', 'process'],
  service_years: ['从业年限', '年限', 'service_years'],
  job_position: ['岗位', 'job', 'job_title', 'position']
}

const CHINESE_ROLE = Object.fromEntries(Object.entries(ROLE_LABELS).map(([role, label]) => [label, role]))

const textOf = (value) => {
  if (Array.isArray(value)) {
    return value
      .map((item) => String(item || '').trim())
      .filter(Boolean)
      .join('、')
  }
  return String(value || '').trim()
}

const normalizeRole = (role) => {
  const text = String(role || '').trim()
  if (!text) return ''
  if (FACT_ROLES.has(text)) return text
  if (CHINESE_ROLE[text]) return CHINESE_ROLE[text]
  for (const [normalized, keys] of Object.entries(ROLE_KEYS)) {
    if (keys.includes(text)) return normalized
  }
  return text
}

const inferRole = (field) => {
  const declared = normalizeRole(field?.semanticRole)
  if (FACT_ROLES.has(declared)) return declared
  const label = String(field?.label || '')
    .trim()
    .replace(/^<|>$/g, '')
  const inferred = normalizeRole(label)
  return FACT_ROLES.has(inferred) ? inferred : declared
}

const pickValue = (formValues, keys) => {
  for (const key of keys) {
    const text = textOf(formValues?.[key])
    if (text) return text
  }
  return ''
}

export function missingCoverRequiredFieldLabels(template, formValues = {}) {
  const missing = []
  const seen = new Set()
  for (const field of template?.fillable_fields || []) {
    if (field?.kind !== 'text' || !field?.constraints?.required) continue
    const role = inferRole(field)
    if (!FACT_ROLES.has(role)) continue
    let value = pickValue(formValues, ROLE_KEYS[role] || [])
    if (role === 'project_area' && !/\d+(?:\.\d+)?/.test(value)) value = ''
    if (role === 'completion_year' && !/(?:19|20)\d{2}/.test(value)) value = ''
    if (value) continue
    const label = ROLE_LABELS[role] || role
    if (seen.has(label)) continue
    seen.add(label)
    missing.push(label)
  }
  return missing
}
