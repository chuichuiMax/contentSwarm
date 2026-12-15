/** 与 WorkBuddy 原型 RoW4B7hnUidgXnlRU3RhmG 对齐的演示种子数据 */

const buildingRow = (partial) => ({
  designUnits: 0,
  buildingUnits: 0,
  completedUnits: 0,
  developer: '长沙润湘置业开发有限公司',
  propertyCompany: '暂无资料',
  pricePerSqm: '8500',
  enabled: true,
  source: 'ERP',
  province: '湖南省',
  city: '长沙市',
  district: '雨花区',
  attr: '重点楼盘',
  type: '毛坯',
  ...partial,
  unitCount: partial.unitCount ?? partial.designUnits ?? 0
})

export const BUILDING_SEED = [
  buildingRow({
    id: 1,
    code: 'L43011120712',
    name: '建发玖洲和玺',
    alias: '玖洲和玺',
    district: '雨花区',
    address: '东塘街道平阳南路与长托路交汇处东南',
    company: '长沙芙蓉店',
    creator: '张三',
    designUnits: 5,
    buildingUnits: 5,
    completedUnits: 5,
    unitCount: 5
  }),
  buildingRow({
    id: 2,
    code: 'L43010220709',
    name: '中海·寰宇未来',
    alias: '',
    district: '岳麓区',
    address: '梅溪湖路与近湖二路交汇处',
    type: '精装',
    company: '长沙河西店',
    creator: '赵六',
    developer: '中海地产集团有限公司',
    designUnits: 10,
    buildingUnits: 10,
    completedUnits: 10,
    unitCount: 10
  }),
  buildingRow({
    id: 3,
    code: 'L43010220705',
    name: '龙湖春江曜园',
    alias: '春江曜园',
    source: 'AI',
    district: '天心区',
    address: '湘江中路与殷家冲路交汇处',
    type: '精装',
    company: '长沙芙蓉店',
    creator: '赵六',
    developer: '龙湖集团控股有限公司',
    designUnits: 14,
    buildingUnits: 14,
    completedUnits: 14,
    unitCount: 14
  }),
  buildingRow({
    id: 4,
    code: 'L43010320701',
    name: '洋湖天序',
    alias: '',
    district: '岳麓区',
    address: '洋湖大道与连山路交汇处',
    attr: '常规楼盘',
    company: '长沙洋湖店',
    creator: '李四',
    developer: '保利房地产集团股份有限公司',
    designUnits: 6,
    buildingUnits: 6,
    completedUnits: 6,
    unitCount: 6
  }),
  buildingRow({
    id: 5,
    code: 'L43010420702',
    name: '望发望江',
    alias: '',
    district: '岳麓区',
    address: '望岳街道杜鹃路万达广场旁',
    company: '长沙河西店',
    creator: '王工',
    developer: '长沙润湘置业开发有限公司',
    designUnits: 8,
    buildingUnits: 8,
    completedUnits: 8,
    pricePerSqm: '9200',
    unitCount: 8
  }),
  buildingRow({
    id: 6,
    code: 'L43010520703',
    name: '新芙蓉之都',
    alias: '',
    district: '芙蓉区',
    address: '芙蓉中路与人民东路交汇处东北',
    company: '长沙芙蓉店',
    creator: '张三',
    developer: '华润置地有限公司',
    designUnits: 12,
    buildingUnits: 12,
    completedUnits: 11,
    unitCount: 12
  }),
  buildingRow({
    id: 7,
    code: 'L43010620704',
    name: '六都国际',
    alias: '',
    district: '天心区',
    address: '芙蓉南路与披塘路交汇处',
    company: '长沙天心店',
    creator: '李四',
    developer: '保利房地产集团股份有限公司',
    designUnits: 9,
    buildingUnits: 7,
    completedUnits: 6,
    unitCount: 9
  }),
  buildingRow({
    id: 8,
    code: 'L43010720705',
    name: '北京润府',
    alias: '云曜',
    district: '开福区',
    address: '湘江北路与福元路交汇处',
    type: '精装',
    company: '长沙开福店',
    creator: '赵六',
    developer: '华润置地有限公司',
    designUnits: 16,
    buildingUnits: 10,
    completedUnits: 4,
    pricePerSqm: '12800',
    unitCount: 16
  }),
  buildingRow({
    id: 9,
    code: 'L43010820706',
    name: '洋湖天街',
    alias: '',
    district: '岳麓区',
    address: '洋湖路与潭州大道交汇处',
    attr: '常规楼盘',
    company: '长沙洋湖店',
    creator: '王工',
    developer: '龙湖集团控股有限公司',
    designUnits: 7,
    buildingUnits: 5,
    completedUnits: 3,
    unitCount: 7
  }),
  buildingRow({
    id: 10,
    code: 'L43010920707',
    name: '梅溪湖玺悦',
    alias: '',
    district: '岳麓区',
    address: '梅溪湖路与枫林三路交汇处',
    company: '长沙河西店',
    creator: '张三',
    developer: '中海地产集团有限公司',
    designUnits: 11,
    buildingUnits: 9,
    completedUnits: 9,
    pricePerSqm: '9800',
    unitCount: 11
  })
]

/** 楼盘详情页「基本信息 / 小区规划」演示字段（未单独配置时按 id 复用默认样板） */
export const BUILDING_PROFILE_DEFAULT = {
  propertyCategory: '普通住宅',
  buildingCategory: '板楼',
  propertyYears: '普通住宅为70年',
  ringRoad: '二至三环',
  developer: '长沙润湘置业开发有限公司',
  landArea: '50723.67㎡',
  floorArea: '106519.71㎡',
  households: '846户',
  plotRatio: '2.1',
  buildingCount: '19栋',
  propertyCompany: '暂无资料',
  propertyFee: '暂无资料',
  parkingSpaces: '794个',
  parkingNote: '车位配比：0.85',
  floorStatus: '13栋高层, 6栋小高层'
}

const LINGNAN_UNITS = 'fede4cb1-ca9f-4fe1-88cf-fd926f667e9f'
const lingnanPlan = (file) => `/public/estate-units/${LINGNAN_UNITS}/${file}.png`

export const BUILDING_MASTER_PLANS = {
  [LINGNAN_UNITS]: `/public/estate-units/${LINGNAN_UNITS}/master.png`
}

export const BUILDING_UNIT_SEED = [
  { id: 'ln-1', buildingId: LINGNAN_UNITS, rooms: 4, label: '四居', title: '望山II', layout: '四室两厅两卫', area: '140㎡（建面）', status: '在售', image: lingnanPlan('1') },
  { id: 'ln-2', buildingId: LINGNAN_UNITS, rooms: 4, label: '四居', title: '望山I', layout: '四室两厅两卫', area: '134㎡（建面）', status: '在售', image: lingnanPlan('2') },
  { id: 'ln-3', buildingId: LINGNAN_UNITS, rooms: 3, label: '三居', title: '入画II', layout: '三室两厅两卫', area: '112㎡（建面）', status: '在售', image: lingnanPlan('3') },
  { id: 'ln-4', buildingId: LINGNAN_UNITS, rooms: 3, label: '三居', title: '入画II 空间分布', layout: '三室两厅两卫', area: '112㎡（建面）', status: '在售', image: lingnanPlan('4') },
  { id: 'ln-5', buildingId: LINGNAN_UNITS, rooms: 4, label: '四居', title: '望山II D户型平面', layout: '四室两厅两卫', area: '140㎡（建面）', status: '在售', image: lingnanPlan('5') },
  { id: 'ln-6', buildingId: LINGNAN_UNITS, rooms: 3, label: '三居', title: '入画II 平面图', layout: '三室两厅两卫', area: '112㎡（建面）', status: '在售', image: lingnanPlan('6') },
  { id: 1, buildingId: 0, rooms: 1, label: '一居', title: '建面30㎡户型', layout: '1室1厅1卫', area: '30.00㎡（建面）', status: '在售' },
  { id: 2, buildingId: 0, rooms: 2, label: '二居', title: '建面86㎡户型', layout: '2室2厅1卫', area: '86.00㎡（建面）', status: '在售' },
  { id: 3, buildingId: 0, rooms: 3, label: '三居', title: '建面120㎡户型', layout: '3室2厅2卫', area: '120.00㎡（建面）', status: '在售' },
  { id: 4, buildingId: 0, rooms: 4, label: '四居', title: '建面143㎡户型', layout: '4室2厅2卫', area: '143.00㎡（建面）', status: '在售' },
  { id: 5, buildingId: 0, rooms: 2, label: '二居', title: '建面96㎡户型', layout: '2室2厅1卫', area: '96.00㎡（建面）', status: '在售' },
  { id: 6, buildingId: 0, rooms: 3, label: '三居', title: '建面180㎡户型', layout: '4室2厅2卫', area: '180.00㎡（建面）', status: '在售' }
]

export const SWEEP_LAYOUT_OPTIONS = [
  '1房1厅',
  '2房一厅',
  '3房两厅',
  '4房两厅',
  '公寓',
  '别墅',
  '复式',
  '其他'
]

export const SWEEP_DECOR_OPTIONS = [
  '√ (已选鸿扬)',
  '跟进中（有资源）',
  '跟进中（无资源）',
  'X (已装修)'
]

export const SWEEP_COMPETITOR_OPTIONS = ['点石', '名匠', '千思', '创意', '丽尔曼顿', '其他']

export const SWEEP_DEFAULT_SITUATION = {
  '√ (已选鸿扬)': '鸿扬',
  '跟进中（有资源）': '未装修',
  '跟进中（无资源）': '未装修',
  'X (已装修)': '竞品名称'
}

export const BUILDING_SWEEP_SEED = [
  {
    id: 1,
    buildingId: 4,
    estate: '洋湖天序',
    layout: '1房1厅',
    doorNo: '101',
    customerName: '黄总',
    area: '89',
    decorStatus: '√ (已选鸿扬)',
    situation: '鸿扬',
    competitor: '点石',
    filler: '张三',
    filledAt: '2026.11.24 11:11:12'
  },
  {
    id: 2,
    buildingId: 4,
    estate: '洋湖天序',
    layout: '2房一厅',
    doorNo: '102',
    customerName: '陈总',
    area: '112',
    decorStatus: '跟进中（有资源）',
    situation: '未装修',
    competitor: '名匠',
    filler: '张三',
    filledAt: '2026.11.24 11:11:12'
  },
  {
    id: 3,
    buildingId: 4,
    estate: '洋湖天序',
    layout: '3房两厅',
    doorNo: '103',
    customerName: '刘总',
    area: '128',
    decorStatus: '跟进中（无资源）',
    situation: '未装修',
    competitor: '千思',
    filler: '张三',
    filledAt: '2026.11.24 11:11:12'
  },
  {
    id: 4,
    buildingId: 4,
    estate: '洋湖天序',
    layout: '4房两厅',
    doorNo: '104',
    customerName: '周总',
    area: '143',
    decorStatus: 'X (已装修)',
    situation: '竞品名称',
    competitor: '创意',
    filler: '张三',
    filledAt: '2026.11.24 11:11:12'
  }
]

export const BUILDING_NEWS_SEED = [
  {
    id: 1,
    buildingId: 0,
    author: '张三 · 长沙芙蓉店 · 家装顾问',
    publishedAt: '2026-11-06 14:20:20',
    content: '这里是一线更新动态时自定义录入的文案',
    hasMedia: true
  },
  {
    id: 2,
    buildingId: 0,
    author: '李四 · 长沙河西店 · 设计顾问',
    publishedAt: '2026-11-05 10:08:15',
    content: '样板间开放，欢迎预约参观。',
    hasMedia: true
  }
]

export const WIKI_CATEGORIES = [
  { name: '装修知识', color: 'var(--main-50)', icon: '装' },
  { name: '设计方案', color: 'var(--color-info-50)', icon: '设' },
  { name: '材料工艺', color: 'var(--color-success-50)', icon: '材' },
  { name: '服务流程', color: 'var(--color-warning-50)', icon: '服' },
  { name: '常见问题', color: 'var(--gray-100)', icon: '问' }
]

export const WIKI_SEED = [
  {
    id: 1,
    title: '毛坯房验房标准与 18 项清单',
    category: '装修知识',
    tags: ['验房', '毛坯'],
    views: 3826,
    state: '已发布',
    author: '王工',
    updatedAt: '2026-11-06',
    favorite: true,
    summary:
      '毛坯交付是家装的第一道门槛，涵盖入户门、墙面、地面到水电强弱电的 18 个检查点，一线可按本清单逐项打勾。'
  },
  {
    id: 2,
    title: '120㎡三居焕新改造 5 种常见布局',
    category: '设计方案',
    tags: ['户型', '改造'],
    views: 2954,
    state: '已发布',
    author: '李设计师',
    updatedAt: '2026-11-05',
    favorite: false,
    summary: '针对常见 120㎡ 三居室，从动静分区、餐厨一体到收纳动线给出 5 种可落地的平面思路。'
  },
  {
    id: 3,
    title: '全屋定制板材环保等级选型指南',
    category: '材料工艺',
    tags: ['板材', '环保'],
    views: 2410,
    state: '已发布',
    author: '材料部',
    updatedAt: '2026-11-03',
    favorite: true,
    summary: '对比 ENF / E0 / E1 及常见颗粒板、欧松板、实木指接板的使用场景与报价区间。'
  },
  {
    id: 4,
    title: '鸿扬家装施工全流程与节点说明',
    category: '服务流程',
    tags: ['工期', '节点'],
    views: 2108,
    state: '已发布',
    author: '客服中心',
    updatedAt: '2026-11-01',
    favorite: false,
    summary: '从量房沟通到竣工交付 7 个阶段的责任人与客户确认点，便于门店统一话术。'
  }
]

export const WIKI_HOT_QUESTIONS = ['毛坯房验房', '全屋定制板材', '卫生间防水', '装修工期', '120㎡三居改造']

export const WIKI_FILE_SEED = [
  { id: 1, name: '品牌介绍.word', type: 'word', sourceName: '品牌介绍.word', uploader: '张三', uploadedAt: '2026-10-08 09:12:00' },
  { id: 2, name: '管控优势.pdf', type: 'pdf', sourceName: '管控优势.pdf', uploader: '李四', uploadedAt: '2026-10-09 14:20:00' },
  { id: 3, name: '设计优势.word', type: 'word', sourceName: '设计优势.word', uploader: '王工', uploadedAt: '2026-10-11 11:05:00' },
  { id: 4, name: '材料优势.pdf', type: 'pdf', sourceName: '材料优势.pdf', uploader: '张三', uploadedAt: '2026-10-12 16:30:00' },
  { id: 5, name: '工艺优势.word', type: 'word', sourceName: '工艺优势.word', uploader: '张三', uploadedAt: '2026-10-15 10:18:00' },
  { id: 6, name: '售后优势.pdf', type: 'pdf', sourceName: '售后优势.pdf', uploader: '客服中心', uploadedAt: '2026-10-18 08:45:00' }
]

export const PRODUCT_PLAN_SEED = [
  {
    id: 1,
    estate: '洋湖天序',
    province: '湖南省',
    city: '长沙市',
    district: '岳麓区',
    layout: '一居',
    fileName: '长沙·洋湖天序.PPT',
    state: '上传成功',
    uploader: '张三',
    uploadedAt: '2026-11-24 11:11:12'
  },
  {
    id: 2,
    estate: '新芙蓉之都',
    province: '湖南省',
    city: '长沙市',
    district: '芙蓉区',
    layout: '二居',
    fileName: '长沙·新芙蓉之都.PPT',
    state: '上传失败',
    uploader: '张三',
    uploadedAt: '2026-11-22 09:30:00'
  },
  {
    id: 3,
    estate: '六都国际',
    province: '湖南省',
    city: '长沙市',
    district: '天心区',
    layout: '三居',
    fileName: '长沙·六都国际.PPT',
    state: '上传成功',
    uploader: '李四',
    uploadedAt: '2026-11-20 16:45:00'
  }
]