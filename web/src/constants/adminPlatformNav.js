/** AI 后台管理平台侧栏页签（原型：素材库 / 楼盘管理 / 鸿扬百科 / 整体产品方案） */
export const ADMIN_PLATFORM_NAV_ITEMS = [
  {
    key: 'buildings',
    name: '楼盘管理',
    path: '/admin-platform/buildings'
  },
  {
    key: 'encyclopedia',
    name: '鸿扬百科',
    path: '/admin-platform/encyclopedia'
  },
  {
    key: 'product-solutions',
    name: '整体产品方案',
    path: '/admin-platform/product-solutions'
  }
]

export const ADMIN_PLATFORM_ACTIVE_PATHS = ADMIN_PLATFORM_NAV_ITEMS.map((item) => item.path)