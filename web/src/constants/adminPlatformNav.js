/** 楼盘与资料：左侧侧栏与 AppLayout 保持一致（扁平页签，无「楼盘与资料」分组） */
export const ADMIN_PLATFORM_NAV_ITEMS = [
  {
    key: 'buildings',
    name: '楼盘列表',
    path: '/admin-platform/buildings'
  },
  {
    key: 'encyclopedia',
    name: '鸿扬百科',
    path: '/admin-platform/encyclopedia'
  },
  {
    key: 'product-solutions',
    name: '产品整体方案',
    path: '/admin-platform/product-solutions'
  }
]

export const ADMIN_PLATFORM_ACTIVE_PATHS = ADMIN_PLATFORM_NAV_ITEMS.map((item) => item.path)