<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { Plus, Search, Upload, X } from 'lucide-vue-next'
import PlanFileUploadPicker from '@/components/admin/PlanFileUploadPicker.vue'
import { BUILDING_PROFILE_DEFAULT } from '@/data/adminPlatformSeed'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle, flushAdminPlatformBundleSync } from '@/utils/adminPlatformBundleSync'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { employeeApi } from '@/apis/employee_api'
import { assetUrl } from '@/utils/assetUrl'
import { estateImageOriginalUrl, estateImageThumbUrl } from '@/utils/estatePublicImage'
import {
  EARLY_STAGE_PRODUCT_TAB,
  EARLY_STAGE_PRODUCT_TYPE_OPTIONS,
  earlyProductTypeLabel
} from '@/constants/earlyStageProduct'
import {
  openPlanFiles,
  planRecordIsImage,
  planRecordPreviewUrl,
  planRecordsFromUploads
} from '@/utils/planFiles'
import { useUserStore } from '@/stores/user'
import BuildingSweepPanel from '@/views/admin/BuildingSweepPanel.vue'
import BuildingAerialPanel from '@/views/admin/BuildingAerialPanel.vue'
import { albumCategoryByName, albumTabsFromPhotoAlbum } from '@/utils/buildingPhotoAlbum'
import {
  BUILDING_NEWS_TYPE_OPTIONS,
  buildingNewsTypeLabel
} from '@/constants/buildingNewsTypes'
import { UNIT_GALLERY_MATERIAL_TABS } from '@/constants/unitGalleryMaterialTabs'
import {
  ensureUnitGalleryFolder,
  folderHasMaterialTypeForUnit,
  parseUnitGalleryPlanArea
} from '@/utils/unitGalleryFolder'
import { canManageEstateBuilding, loadEstateRosterAccess } from '@/utils/estateRosterAccess'
import {
  canDeleteEarlyStagePlan,
  earlyStagePlanActorFromUserStore
} from '@/utils/earlyStagePlanAccess'
import {
  ESTATE_BUILDING_SECTION_DETAIL,
  ESTATE_BUILDING_SECTION_EARLY_STAGE_PLANS,
  ESTATE_BUILDING_SECTION_BUILDING_NEWS,
  ESTATE_BUILDING_SECTION_FLOOR_PLANS,
  ESTATE_BUILDING_SECTION_LISTING_DYNAMICS,
  estateBuildingSectionSlugForTab,
  mergeEstateBuildingSection,
  persistEstateBuildingBundleSection
} from '@/utils/estateBuildingSections'

const DETAIL_TABS = ['楼盘详情', '户型', '楼盘动态', '楼盘相册', EARLY_STAGE_PRODUCT_TAB, '房源动态', '航拍']
const FLOOR_PLAN_ROOM_OPTIONS = ['一居', '二居', '三居', '四居', '五居', '六居']

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const activeTab = ref('楼盘详情')
const building = ref(null)
const unitRoomFilter = ref('全部')
const albumSubTab = ref('')
const planKeyword = ref('')
const planProductTypeFilter = ref()
const rosterAccess = ref(null)
const canUploadEstateContent = computed(() =>
  canManageEstateBuilding(rosterAccess.value, buildingId.value)
)

const newsList = ref([])
const newsTypeFilter = ref()
const newsOpen = ref(false)
const newsSubmitting = ref(false)
const newsText = ref('')
const newsType = ref()
const newsSlots = ref([])
const newsFileInput = ref(null)

const planRows = ref([])
const planUploadOpen = ref(false)
const planUploading = ref(false)
const planUploadFiles = ref([])
const planUploadProductType = ref()
const planUploadRemark = ref('')

const floorPlans = ref([])
const floorPlanFormOpen = ref(false)
const floorPlanSaving = ref(false)
const floorPlanImageUploading = ref(false)
const floorPlanEditingId = ref(null)
const floorPlanForm = ref({ area: '', label: undefined, image: '' })
const seedFloorPlanHideTick = ref(0)

const openingScheduleModalOpen = ref(false)
const deliveryScheduleModalOpen = ref(false)

const teamEditOpen = ref(false)
const teamManagerSaving = ref(false)
const teamManagerName = ref('')
const employeeSearchLoading = ref(false)
const employeeOptions = ref([])

const sectionLoaded = ref({})
const buildingApiUsesSections = ref(true)

const buildingId = computed(() => String(route.params.id || ''))

const estateManagerDisplay = computed(() => {
  const fromApi = String(building.value?.estateManagerName || '').trim()
  if (fromApi) return fromApi
  const plan = building.value?.detailProfile?.managerBusinessPlan2026
  const fromPlan = plan && typeof plan === 'object' ? String(plan.estateManager || '').trim() : ''
  return fromPlan || '—'
})

const profile = computed(() => {
  if (!building.value) return BUILDING_PROFILE_DEFAULT
  const extra = building.value.detailProfile || {}
  const baseAddress = `${building.value.province || ''}${building.value.city || ''}${building.value.district || ''} ${building.value.address || ''}`.trim()
  return {
    ...BUILDING_PROFILE_DEFAULT,
    developer: building.value.developer || BUILDING_PROFILE_DEFAULT.developer,
    propertyCompany: building.value.propertyCompany || BUILDING_PROFILE_DEFAULT.propertyCompany,
    address: baseAddress,
    landArea: extra.landArea || BUILDING_PROFILE_DEFAULT.landArea,
    floorArea: extra.floorArea || BUILDING_PROFILE_DEFAULT.floorArea,
    households: extra.households || BUILDING_PROFILE_DEFAULT.households,
    plotRatio: extra.plotRatio || BUILDING_PROFILE_DEFAULT.plotRatio,
    buildingCount: extra.buildingCount || BUILDING_PROFILE_DEFAULT.buildingCount,
    propertyFee: extra.propertyFee || BUILDING_PROFILE_DEFAULT.propertyFee,
    floorStatus: extra.floorStatus || BUILDING_PROFILE_DEFAULT.floorStatus,
    openingTime: String(extra.openingTime || '').trim() || '暂无资料',
    deliveryTime: String(extra.deliveryTime || '').trim() || '暂无资料'
  }
})

const openingSchedule = computed(() => {
  const rows = building.value?.detailProfile?.openingSchedule
  return Array.isArray(rows) ? rows : []
})

const deliverySchedule = computed(() => {
  const rows = building.value?.detailProfile?.deliverySchedule
  return Array.isArray(rows) ? rows : []
})

const hasDongtaiSchedule = computed(
  () => openingSchedule.value.length > 0 || deliverySchedule.value.length > 0
)

const apiFloorPlans = computed(() => {
  if (floorPlans.value.length) return floorPlans.value
  const plans = building.value?.floorPlans
  return Array.isArray(plans) && plans.length ? plans : []
})

const units = computed(() => {
  void seedFloorPlanHideTick.value
  if (apiFloorPlans.value.length) return apiFloorPlans.value
  return adminPlatformStore.unitsForBuilding(buildingId.value)
})

function floorPlanIsPersisted(planId) {
  const key = String(planId ?? '').trim()
  if (!key) return false
  return apiFloorPlans.value.some((row) => String(row.id) === key)
}
const photoAlbum = computed(() => {
  const raw = building.value?.detailProfile?.photoAlbum
  if (raw && typeof raw === 'object') return raw
  return null
})
const albumTabs = computed(() => albumTabsFromPhotoAlbum(photoAlbum.value))
const activeAlbumCategory = computed(() =>
  albumCategoryByName(photoAlbum.value, albumSubTab.value)
)
watch(
  albumTabs,
  (tabs) => {
    if (!tabs?.length) return
    if (!tabs.includes(albumSubTab.value)) albumSubTab.value = tabs[0]
  },
  { immediate: true }
)

const UNIT_FILTER_ROOM_KEYS = ['一居', '二居', '三居', '四居']

const unitFilters = computed(() => {
  const counts = { 一居: 0, 二居: 0, 三居: 0, 四居: 0 }
  for (const u of units.value) {
    if (UNIT_FILTER_ROOM_KEYS.includes(u.label)) counts[u.label] += 1
  }
  return [
    { key: '全部', count: units.value.length },
    ...UNIT_FILTER_ROOM_KEYS.map((key) => ({ key, count: counts[key] }))
  ]
})

const filteredUnits = computed(() => {
  if (unitRoomFilter.value === '全部') return units.value
  return units.value.filter((u) => u.label === unitRoomFilter.value)
})

const filteredNewsList = computed(() => {
  const list = newsList.value || []
  const filter = String(newsTypeFilter.value || '').trim()
  if (!filter) return list
  return list.filter((item) => buildingNewsTypeLabel(item) === filter)
})

const filteredPlans = computed(() => {
  let list = [...planRows.value]
  if (planProductTypeFilter.value) {
    list = list.filter((row) => earlyProductTypeLabel(row) === planProductTypeFilter.value)
  }
  const q = planKeyword.value.trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      [row.fileName, row.layout, row.remark, earlyProductTypeLabel(row), row.uploader]
        .join(' ')
        .toLowerCase()
        .includes(q)
    )
  }
  return list
})

function refreshBundleTabLists() {
  newsList.value = adminPlatformStore.attachNewsMedia(
    adminPlatformStore.newsForBuilding(buildingId.value)
  )
  planRows.value = adminPlatformStore.plansForBuilding(buildingId.value, building.value?.name)
}

async function loadBuildingFullFallback() {
  const data = await estateBuildingApi.getBuilding(buildingId.value)
  building.value = data?.building ?? null
  floorPlans.value = Array.isArray(building.value?.floorPlans)
    ? building.value.floorPlans.map((row) => ({ ...row }))
    : []
  await ensureAdminPlatformBundle()
  refreshBundleTabLists()
  buildingApiUsesSections.value = false
  sectionLoaded.value = { legacy: true }
  try {
    const fpData = await estateBuildingApi.getBuildingSection(
      buildingId.value,
      ESTATE_BUILDING_SECTION_FLOOR_PLANS
    )
    unitGalleryMaterialByFolder.value =
      fpData?.unitGalleryMaterialByFolder && typeof fpData.unitGalleryMaterialByFolder === 'object'
        ? fpData.unitGalleryMaterialByFolder
        : {}
  } catch {
    unitGalleryMaterialByFolder.value = {}
  }
}

async function loadBuildingSection(section) {
  if (!buildingId.value || sectionLoaded.value[section]) return
  const data = await estateBuildingApi.getBuildingSection(buildingId.value, section)
  if (section === ESTATE_BUILDING_SECTION_DETAIL) {
    building.value = data?.building ?? building.value
  } else if (section === ESTATE_BUILDING_SECTION_FLOOR_PLANS) {
    floorPlans.value = Array.isArray(data?.floorPlans)
      ? data.floorPlans.map((row) => ({ ...row }))
      : []
    unitGalleryMaterialByFolder.value =
      data?.unitGalleryMaterialByFolder && typeof data.unitGalleryMaterialByFolder === 'object'
        ? data.unitGalleryMaterialByFolder
        : {}
  } else if (section === 'photo-album') {
    building.value = mergeEstateBuildingSection(building.value, section, data)
  } else if (
    section === ESTATE_BUILDING_SECTION_BUILDING_NEWS ||
    section === ESTATE_BUILDING_SECTION_EARLY_STAGE_PLANS ||
    section === ESTATE_BUILDING_SECTION_LISTING_DYNAMICS
  ) {
    persistEstateBuildingBundleSection(buildingId.value, section, data)
    refreshBundleTabLists()
  }
  sectionLoaded.value = { ...sectionLoaded.value, [section]: true }
}

async function ensureTabSection(tab) {
  const section = estateBuildingSectionSlugForTab(tab)
  if (!section || section === ESTATE_BUILDING_SECTION_DETAIL) return
  if (sectionLoaded.value[section]) {
    refreshBundleTabLists()
    return
  }
  try {
    await loadBuildingSection(section)
  } catch {
    if (buildingApiUsesSections.value) {
      await loadBuildingFullFallback()
    }
  }
}

async function loadBuilding() {
  sectionLoaded.value = {}
  buildingApiUsesSections.value = true
  floorPlans.value = []
  newsList.value = []
  planRows.value = []
  try {
    const data = await estateBuildingApi.getBuildingSection(buildingId.value, ESTATE_BUILDING_SECTION_DETAIL)
    building.value = data?.building ?? null
    sectionLoaded.value = { [ESTATE_BUILDING_SECTION_DETAIL]: true }
  } catch (err) {
    try {
      await loadBuildingFullFallback()
    } catch (fallbackErr) {
      message.error(fallbackErr?.message || err?.message || '加载楼盘失败')
      building.value = null
    }
  }
  if (!building.value) {
    message.error('未找到该楼盘')
    router.replace({ name: 'AdminPlatformBuildings' })
    return
  }
  const tabRaw = route.query.tab
  const tab = typeof tabRaw === 'string' && tabRaw === '扫楼' ? '房源动态' : tabRaw
  if (typeof tab === 'string' && DETAIL_TABS.includes(tab)) {
    activeTab.value = tab
  }
  await ensureTabSection(activeTab.value)
}

function goBack() {
  router.push({ name: 'AdminPlatformBuildings' })
}

const UNIT_MATERIAL_TABS = UNIT_GALLERY_MATERIAL_TABS

function openUnitMaterials(unit, tab = '平面图') {
  const unitKey = unit?.id != null ? String(unit.id) : ''
  if (!unitKey) return
  const materialTab = UNIT_MATERIAL_TABS.includes(tab) ? tab : '平面图'
  ensureUnitGalleryFolder(adminPlatformStore, {
    buildingId: buildingId.value,
    unit,
    username: userStore.username || '当前用户',
    estateName: building.value?.name
  })
  router.push({
    name: 'AdminPlatformBuildingUnitGallery',
    params: { id: buildingId.value },
    query: { unit: unitKey, tab: materialTab }
  })
}

const unitGalleryMaterialByFolder = ref({})

function unitMaterialHasContent(unit, materialType) {
  return folderHasMaterialTypeForUnit(
    adminPlatformStore,
    unitGalleryMaterialByFolder.value,
    buildingId.value,
    unit,
    materialType
  )
}

function unitCardHeadTitle(unit) {
  const title = String(unit?.title || '').trim()
  if (title && !isAreaOnlyText(title)) return title
  const area = parseUnitGalleryPlanArea(unit)
  if (area) return `${area}㎡户型`
  return '户型'
}

const imagePreviewOpen = ref(false)
const imagePreviewUrls = ref([])
const imagePreviewIndex = ref(0)

function previewBuildingImage(path) {
  if (!path) return
  imagePreviewUrls.value = [estateImageOriginalUrl(path)]
  imagePreviewIndex.value = 0
  imagePreviewOpen.value = true
}

function previewBuildingImageList(imagePaths, index = 0) {
  const urls = (Array.isArray(imagePaths) ? imagePaths : [])
    .map((p) => (typeof p === 'string' ? p : p?.image))
    .filter(Boolean)
    .map((p) => estateImageOriginalUrl(p))
  if (!urls.length) return
  imagePreviewIndex.value = Math.max(0, Math.min(index, urls.length - 1))
  imagePreviewUrls.value = urls
  imagePreviewOpen.value = true
}

function shiftBuildingImagePreview(step) {
  const total = imagePreviewUrls.value.length
  if (total <= 1) return
  imagePreviewIndex.value = (imagePreviewIndex.value + step + total) % total
}

const AREA_ONLY_RE = /^\d+(\.\d+)?㎡/

function isAreaOnlyText(text) {
  const compact = String(text || '')
    .trim()
    .replace(/\s*\(建面\)\s*/g, '')
    .replace(/\s*（建面）\s*/g, '')
  return AREA_ONLY_RE.test(compact)
}

function unitLayoutTitle(unit) {
  const layout = String(unit?.layout || '').trim()
  if (layout && !isAreaOnlyText(layout)) return layout
  const title = String(unit?.title || '').trim()
  if (title && !isAreaOnlyText(title)) return title
  return ''
}

const GENERIC_UNIT_LAYOUT_TITLES = new Set(['户型', '户型图'])
const GENERATED_FLAT_LAYOUT_TITLE_RE = /^\d+(\.\d+)?平户型$/

function shouldShowUnitLayoutTitle(unit) {
  const text = unitLayoutTitle(unit).trim()
  if (!text || GENERIC_UNIT_LAYOUT_TITLES.has(text)) return false
  const head = unitCardHeadTitle(unit).trim()
  if (text === head) return false
  if (
    GENERATED_FLAT_LAYOUT_TITLE_RE.test(text) &&
    GENERATED_FLAT_LAYOUT_TITLE_RE.test(head)
  ) {
    return false
  }
  return true
}

function unitAreaLine(unit) {
  const area = String(unit?.area || '').trim()
  return area || '—'
}

function floorPlanAreaInput(unit) {
  const match = String(unit?.area || '').match(/[\d.]+/)
  return match ? match[0] : ''
}

function floorPlanLabelForPayload(row) {
  const label = String(row?.label || '').trim()
  if (FLOOR_PLAN_ROOM_OPTIONS.includes(label)) return label
  const rooms = Number(row?.rooms)
  const byRooms = FLOOR_PLAN_ROOM_OPTIONS[rooms - 1]
  if (rooms >= 1 && rooms <= 6 && byRooms) return byRooms
  return label
}

function floorPlanFormPayload(planId) {
  return {
    id: String(planId),
    label: floorPlanLabelForPayload({ label: floorPlanForm.value.label }),
    area: String(floorPlanForm.value.area || '').trim(),
    image: String(floorPlanForm.value.image || '').trim()
  }
}

function applyBuildingFloorPlansFromResponse(data) {
  const saved = data?.building?.floorPlans
  if (!Array.isArray(saved)) return
  floorPlans.value = saved.map((row) => ({ ...row }))
  if (building.value) {
    building.value = { ...building.value, floorPlans: floorPlans.value }
  }
}

function openFloorPlanCreate() {
  floorPlanEditingId.value = null
  floorPlanForm.value = { area: '', label: undefined, image: '' }
  floorPlanFormOpen.value = true
}

function openFloorPlanEdit(unit) {
  floorPlanEditingId.value = unit.id
  floorPlanForm.value = {
    area: floorPlanAreaInput(unit),
    label: FLOOR_PLAN_ROOM_OPTIONS.includes(unit.label) ? unit.label : undefined,
    image: String(unit.image || '').trim()
  }
  floorPlanFormOpen.value = true
}

function closeFloorPlanForm() {
  floorPlanFormOpen.value = false
  floorPlanEditingId.value = null
}

async function submitFloorPlanForm() {
  const area = String(floorPlanForm.value.area || '').trim()
  const label = floorPlanForm.value.label
  const image = String(floorPlanForm.value.image || '').trim()
  if (!area) {
    message.warning('请填写面积')
    return Promise.reject(new Error('validation'))
  }
  if (!label) {
    message.warning('请选择几居')
    return Promise.reject(new Error('validation'))
  }
  if (!image) {
    message.warning('请上传户型图')
    return Promise.reject(new Error('validation'))
  }
  if (floorPlanSaving.value) return Promise.reject(new Error('busy'))
  floorPlanSaving.value = true
  try {
    const planId =
      floorPlanEditingId.value != null
        ? String(floorPlanEditingId.value)
        : `fp-${Date.now().toString(36)}`
    const payload = floorPlanFormPayload(planId)
    const usePatch = floorPlanEditingId.value != null && floorPlanIsPersisted(planId)
    const data = usePatch
      ? await estateBuildingApi.patchFloorPlan(buildingId.value, planId, payload)
      : await estateBuildingApi.createFloorPlan(buildingId.value, payload)
    applyBuildingFloorPlansFromResponse(data)
    message.success(floorPlanEditingId.value != null ? '户型已更新' : '户型已添加')
    closeFloorPlanForm()
  } catch (err) {
    message.error(err?.message || '保存失败')
    return Promise.reject(err)
  } finally {
    floorPlanSaving.value = false
  }
}

async function uploadFloorPlanImageRequest({ file, onSuccess, onError }) {
  if (floorPlanImageUploading.value) return
  floorPlanImageUploading.value = true
  try {
    const blob = file?.originFileObj || file
    const data = await estateBuildingApi.uploadFloorPlanImage(buildingId.value, blob)
    floorPlanForm.value.image = data.url
    onSuccess?.(data)
  } catch (err) {
    message.error(err?.message || '上传失败')
    onError?.(err)
    return Promise.reject(err)
  } finally {
    floorPlanImageUploading.value = false
  }
}

function openTeamEdit() {
  teamManagerName.value =
    estateManagerDisplay.value === '—' ? '' : String(estateManagerDisplay.value || '').trim()
  employeeOptions.value = []
  teamEditOpen.value = true
  if (teamManagerName.value) {
    searchEmployeesForManager(teamManagerName.value)
  }
}

function closeTeamEdit() {
  teamEditOpen.value = false
}

async function searchEmployeesForManager(keyword) {
  const q = String(keyword || '').trim()
  if (!q) {
    employeeOptions.value = []
    return
  }
  employeeSearchLoading.value = true
  try {
    const data = await employeeApi.listEmployees({ keyword: q })
    const list = Array.isArray(data?.employees) ? data.employees : []
    employeeOptions.value = list.map((row) => {
      const name = String(row.name || '').trim()
      const branch = String(row.current_branch || '').trim()
      return {
        value: name,
        label: branch ? `${name} · ${branch}` : name
      }
    })
  } catch {
    employeeOptions.value = []
  } finally {
    employeeSearchLoading.value = false
  }
}

async function submitTeamManager() {
  const name = String(teamManagerName.value ?? '').trim()
  if (teamManagerSaving.value) return Promise.reject(new Error('busy'))
  teamManagerSaving.value = true
  try {
    const data = await estateBuildingApi.patchEstateManager(buildingId.value, name)
    if (data?.building) building.value = data.building
    message.success(name ? '楼盘经理已保存，将同步楼盘列表' : '已清除楼盘经理')
    closeTeamEdit()
  } catch (err) {
    message.error(err?.message || '保存失败')
    return Promise.reject(err)
  } finally {
    teamManagerSaving.value = false
  }
}

function confirmDeleteFloorPlan(unit) {
  Modal.confirm({
    title: '删除户型',
    content: `确认删除 ${unitAreaLine(unit)}？`,
    okType: 'danger',
    onOk: async () => {
      if (!floorPlanIsPersisted(unit.id)) {
        adminPlatformStore.rememberHiddenSeedFloorPlan(buildingId.value, unit.id)
        seedFloorPlanHideTick.value += 1
        message.success('已删除默认户型')
        return
      }
      try {
        const data = await estateBuildingApi.deleteFloorPlan(buildingId.value, String(unit.id))
        applyBuildingFloorPlansFromResponse(data)
        message.success('已删除')
      } catch (err) {
        message.error(err?.message || '删除失败')
      }
    }
  })
}

function revokeNewsSlot(slot) {
  if (slot?.objectUrl) URL.revokeObjectURL(slot.objectUrl)
}

function resetNewsSlots() {
  for (const slot of newsSlots.value) revokeNewsSlot(slot)
  newsSlots.value = []
}

function isNewsVideoSrc(src) {
  const s = String(src || '')
  if (!s) return false
  if (s.includes('/videos/estate-building-news')) return true
  return /\.(mp4|mov|m4v|webm)(\?|$)/i.test(s.split('?')[0])
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

/** 压缩后写入 localStorage，避免 QuotaExceeded 导致点击无反馈 */
function compressImageForStorage(file, maxWidth = 720, quality = 0.72) {
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(objectUrl)
      const scale = Math.min(1, maxWidth / img.width)
      const width = Math.max(1, Math.round(img.width * scale))
      const height = Math.max(1, Math.round(img.height * scale))
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        reject(new Error('canvas'))
        return
      }
      ctx.drawImage(img, 0, 0, width, height)
      resolve(canvas.toDataURL('image/jpeg', quality))
    }
    img.onerror = () => {
      URL.revokeObjectURL(objectUrl)
      reject(new Error('image'))
    }
    img.src = objectUrl
  })
}

function withTimeout(promise, ms, label) {
  return Promise.race([
    promise,
    new Promise((_, reject) => {
      setTimeout(() => reject(new Error(label)), ms)
    })
  ])
}

/** 上传至 OSS public，与小程序 building-news-images/upload 同源 */
async function buildUploadedNewsMedia(slots) {
  const previews = []
  for (const slot of slots) {
    if (!slot?.file) continue
    const data = await estateBuildingApi.uploadBuildingNewsMedia(slot.file)
    const url = String(data?.url || data?.image_url || '').trim()
    if (url) previews.push(url)
  }
  return previews
}

/** 仅返回可持久化的 data URL，避免 blob 被 revoke 后列表破图 */
async function buildStableMediaPreviews(slots) {
  const previews = []
  for (const slot of slots) {
    if (slot.kind !== 'image') continue
    if (slot.previewDataUrl) {
      previews.push(slot.previewDataUrl)
      continue
    }
    if (slot.file) {
      try {
        previews.push(await withTimeout(compressImageForStorage(slot.file), 8000, 'compress timeout'))
        continue
      } catch {
        /* fallthrough */
      }
    }
    if (slot.dataUrl && !slot.dataUrl.startsWith('blob:')) {
      previews.push(slot.dataUrl)
    }
  }
  return previews
}

const NEWS_PLACEHOLDER_TEXT = '这里是一线更新动态时自定义录入的文案'

function newsBodyText(item) {
  const text = String(item?.content || '').trim()
  if (!text || text === NEWS_PLACEHOLDER_TEXT) return ''
  return text
}

function openNewsModal() {
  newsText.value = ''
  newsType.value = undefined
  resetNewsSlots()
  newsOpen.value = true
}

function closeNewsModal() {
  newsOpen.value = false
  resetNewsSlots()
}

function pickNewsFile() {
  if (newsSubmitting.value) return
  newsFileInput.value?.click()
}

async function onNewsFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!file.type.startsWith('image/') && !file.type.startsWith('video/')) {
    message.warning('仅支持图片或视频')
    return
  }
  const kind = file.type.startsWith('video/') ? 'video' : 'image'
  const objectUrl = URL.createObjectURL(file)
  let previewDataUrl = ''
  if (kind === 'image') {
    try {
      previewDataUrl = await withTimeout(compressImageForStorage(file), 8000, 'compress timeout')
    } catch {
      try {
        previewDataUrl = await readFileAsDataUrl(file)
      } catch {
        previewDataUrl = ''
      }
    }
  }
  newsSlots.value = [...newsSlots.value, { name: file.name, kind, objectUrl, previewDataUrl, file }]
}

function clearNewsSlot(index) {
  revokeNewsSlot(newsSlots.value[index])
  const next = [...newsSlots.value]
  next.splice(index, 1)
  newsSlots.value = next
}

/** Modal @ok：校验失败 reject 保持打开；成功则关闭弹窗 */
async function onNewsModalOk() {
  const picked = [...newsSlots.value]
  const text = newsText.value.trim()
  const type = String(newsType.value || '').trim()
  if (!type) {
    message.warning('请选择动态类型')
    return Promise.reject(new Error('validation'))
  }
  if (!picked.length && !text) {
    message.warning('请上传图片/视频或填写动态描述')
    return Promise.reject(new Error('validation'))
  }
  if (newsSubmitting.value) return Promise.reject(new Error('busy'))

  newsSubmitting.value = true
  try {
    const authorBase = userStore.username || '当前用户'
    const author = `${authorBase} · ${building.value?.company || '门店'} · 家装顾问`
    const stored = adminPlatformStore.loadBuildingNews()
    const id = stored.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0) + 1
    const mediaPreviews = picked.length ? await buildUploadedNewsMedia(picked) : []
    if (picked.length && !mediaPreviews.length) {
      message.error('图片上传失败，请检查网络或换较小的文件')
      return Promise.reject(new Error('upload'))
    }
    const entry = {
      id,
      buildingId: buildingId.value,
      author,
      publishedAt: new Date().toLocaleString('zh-CN', { hour12: false }),
      newsType: type,
      content: text,
      hasMedia: mediaPreviews.length > 0,
      mediaPreviews
    }
    const persistRows = [
      {
        id: entry.id,
        buildingId: entry.buildingId,
        author: entry.author,
        publishedAt: entry.publishedAt,
        newsType: entry.newsType,
        content: entry.content,
        hasMedia: entry.hasMedia
      },
      ...stored.filter((item) => item.buildingId !== 0)
    ].slice(0, 40)
    const saved = adminPlatformStore.saveBuildingNews(persistRows)
    adminPlatformStore.persistNewsMedia(entry.id, mediaPreviews)
    newsList.value.unshift(entry)
    newsText.value = ''
    resetNewsSlots()
    newsOpen.value = false
    if (saved) message.success('动态已发布（演示）')
    else message.warning('文案已发布；图片仅在当前页展示，刷新后可能不保留')
  } catch (err) {
    console.error(err)
    message.error('发布失败，请换一张较小的图片后重试')
    return Promise.reject(err)
  } finally {
    newsSubmitting.value = false
  }
}

function openPlanUpload() {
  planUploadFiles.value = []
  planUploadProductType.value = undefined
  planUploadRemark.value = ''
  planUploadOpen.value = true
}

function closePlanUpload() {
  planUploadOpen.value = false
}

async function submitPlanUpload() {
  if (planUploading.value) return
  if (!planUploadProductType.value) {
    message.warning('请选择产品类型')
    return
  }
  const picked = planUploadFiles.value
  if (!picked.length) {
    message.warning('请上传文档、CAD 或图片')
    return
  }
  const b = building.value
  planUploading.value = true
  try {
    const uploaded = []
    for (const item of picked) {
      const saved = await estateBuildingApi.uploadPlanFile(item.file)
      uploaded.push({ name: saved.name || item.name, url: saved.url, kind: item.kind })
    }
    const startId = adminPlatformStore.nextPlanId()
    const uploader = userStore.user?.name || userStore.user?.username || '当前用户'
    const uploadedAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
    const newRows = planRecordsFromUploads(uploaded, {
      startId,
      estate: b.name,
      buildingId: b.id,
      province: b.province,
      city: b.city,
      district: b.district,
      productType: planUploadProductType.value,
      remark: planUploadRemark.value,
      uploader,
      uploaderUid: userStore.uid,
      uploadedAt
    })
    planRows.value.unshift(...newRows)
    adminPlatformStore.savePlansForBuilding(b.id, b.name, planRows.value)
    await flushAdminPlatformBundleSync()
    closePlanUpload()
    message.success(newRows.length > 1 ? `已上传 ${newRows.length} 个文件` : '上传成功')
  } catch (err) {
    message.error(err?.message || '上传失败')
  } finally {
    planUploading.value = false
  }
}

function viewPlan(record) {
  if (!openPlanFiles(record)) message.info('这条方案没有上传文件')
}

function canDeletePlan(record) {
  return canDeleteEarlyStagePlan(record, earlyStagePlanActorFromUserStore(userStore))
}

function removePlan(row) {
  if (!canDeletePlan(row)) {
    message.warning('仅管理员或上传人可删除')
    return
  }
  Modal.confirm({
    title: '删除方案',
    content: `确认删除「${row.fileName}」？`,
    okType: 'danger',
    onOk: async () => {
      adminPlatformStore.rememberDeletedRow('plans', row.id, row)
      planRows.value = planRows.value.filter((item) => item.id !== row.id)
      adminPlatformStore.savePlansForBuilding(building.value.id, building.value.name, planRows.value)
      try {
        await flushAdminPlatformBundleSync()
        message.success('已删除')
      } catch (err) {
        message.error(err?.message || '已本地删除，同步服务器失败，请刷新后重试')
      }
    }
  })
}

function stateColor(state) {
  return state === '上传成功' ? 'success' : 'error'
}

watch(() => route.params.id, loadBuilding, { immediate: false })

watch(activeTab, (tab) => {
  ensureTabSection(tab)
})

onMounted(async () => {
  try {
    rosterAccess.value = await loadEstateRosterAccess()
  } catch {
    rosterAccess.value = null
  }
  await loadBuilding()
})
</script>

<template>
  <div v-if="building" class="admin-platform-page">
    <div class="detail-head">
      <a-breadcrumb>
        <a-breadcrumb-item>
          <a-button type="link" class="crumb-back" @click="goBack">楼盘管理</a-button>
        </a-breadcrumb-item>
        <a-breadcrumb-item>楼盘详情</a-breadcrumb-item>
      </a-breadcrumb>
      <h1 class="title">{{ building.name }}</h1>
    </div>

    <div class="detail-tabs">
      <button
        v-for="tab in DETAIL_TABS"
        :key="tab"
        type="button"
        class="detail-tab"
        :class="{ active: activeTab === tab }"
        @click="activeTab = tab"
      >
        {{ tab }}
      </button>
    </div>

    <div class="page-body">
      <section v-if="activeTab === '楼盘详情'" class="info-section">
        <div class="info-section-top">
        <div class="info-col">
          <h3>基本信息</h3>
          <ul class="info-list">
            <li><span>楼盘名称</span><b>{{ building.name }}</b></li>
            <li><span>楼盘别名</span><b>{{ building.alias || '—' }}</b></li>
            <li><span>楼盘编码</span><b>{{ building.code || '—' }}</b></li>
            <li><span>物业类别</span><b>{{ profile.propertyCategory }}</b></li>
            <li><span>建筑类别</span><b>{{ profile.buildingCategory }}</b></li>
            <li><span>产权年限</span><b>{{ profile.propertyYears }}</b></li>
            <li><span>环线位置</span><b>{{ profile.ringRoad }}</b></li>
            <li v-if="!hasDongtaiSchedule"><span>开盘时间</span><b>{{ profile.openingTime }}</b></li>
            <li v-if="!hasDongtaiSchedule"><span>交房时间</span><b>{{ profile.deliveryTime }}</b></li>
            <li><span>开发商</span><b>{{ profile.developer }}</b></li>
            <li><span>楼盘地址</span><b>{{ profile.address }}</b></li>
          </ul>
        </div>
        <div class="info-col">
          <h3>小区规划</h3>
          <ul class="info-list">
            <li><span>占地面积</span><b>{{ profile.landArea }}</b></li>
            <li><span>建筑面积</span><b>{{ profile.floorArea }}</b></li>
            <li><span>总户数</span><b>{{ profile.households }}</b></li>
            <li><span>容积率</span><b>{{ profile.plotRatio }}</b></li>
            <li><span>楼栋总数</span><b>{{ profile.buildingCount }}</b></li>
            <li><span>物业公司</span><b>{{ profile.propertyCompany }}</b></li>
            <li><span>物业费描述</span><b>{{ profile.propertyFee }}</b></li>
            <li><span>停车位</span><b>{{ profile.parkingSpaces }}</b></li>
            <li><span>停车位描述</span><b>{{ profile.parkingNote }}</b></li>
            <li><span>楼层状况</span><b>{{ profile.floorStatus }}</b></li>
          </ul>
        </div>
        </div>
        <div class="info-section-bottom">
          <div v-if="hasDongtaiSchedule" class="info-col dongtai-col">
            <h3>开盘 / 交房时间</h3>
            <ul class="info-list dongtai-links">
              <li v-if="openingSchedule.length">
                <span>开盘时间</span>
                <span class="dongtai-value">
                  <b>{{ profile.openingTime }}</b>
                  <button type="button" class="dongtai-detail-link" @click="openingScheduleModalOpen = true">
                    查看详情
                  </button>
                </span>
              </li>
              <li v-else>
                <span>开盘时间</span><b>{{ profile.openingTime }}</b>
              </li>
              <li v-if="deliverySchedule.length">
                <span>交房时间</span>
                <span class="dongtai-value">
                  <b>{{ profile.deliveryTime }}</b>
                  <button type="button" class="dongtai-detail-link" @click="deliveryScheduleModalOpen = true">
                    查看详情
                  </button>
                </span>
              </li>
              <li v-else>
                <span>交房时间</span><b>{{ profile.deliveryTime }}</b>
              </li>
            </ul>
          </div>
          <div class="info-col team-col">
            <div class="team-col-head">
              <h3>团队成员</h3>
              <button type="button" class="team-edit-link" @click="openTeamEdit">编辑</button>
            </div>
            <ul class="info-list">
              <li><span>楼盘经理</span><b>{{ estateManagerDisplay }}</b></li>
            </ul>
          </div>
        </div>
      </section>

      <section v-else-if="activeTab === '户型'">
        <div class="section-toolbar unit-filters-row">
          <div class="unit-filters">
            <button
              v-for="item in unitFilters"
              :key="item.key"
              type="button"
              class="unit-filter"
              :class="{ active: unitRoomFilter === item.key }"
              @click="unitRoomFilter = item.key"
            >
              {{ item.key }}({{ item.count }})
            </button>
          </div>
          <a-button v-if="canUploadEstateContent" type="primary" danger @click="openFloorPlanCreate">
            <template #icon><Plus :size="16" /></template>
            新增户型
          </a-button>
        </div>
        <div class="unit-grid">
          <article v-for="unit in filteredUnits" :key="unit.id" class="unit-card">
            <div class="unit-plan-frame">
              <button type="button" class="unit-plan" aria-label="查看户型素材" @click="openUnitMaterials(unit, '平面图')">
                <img v-if="unit.image" :src="estateImageThumbUrl(unit.image, 480)" class="unit-photo" :alt="unit.title" />
                <div v-else class="plan-mock" aria-hidden="true" />
              </button>
              <button
                v-if="unit.image"
                type="button"
                class="unit-enlarge-btn"
                aria-label="放大户型图"
                @click.stop="previewBuildingImage(unit.image)"
              >
                放大
              </button>
            </div>
            <div class="unit-head">
              <span class="unit-head-title">{{ unitCardHeadTitle(unit) }}</span>
              <span v-if="unit.label" class="unit-room-tag">{{ unit.label }}</span>
            </div>
            <p v-if="shouldShowUnitLayoutTitle(unit)" class="unit-layout-line">{{ unitLayoutTitle(unit) }}</p>
            <p class="unit-meta" :class="{ 'unit-meta--lead': !shouldShowUnitLayoutTitle(unit) }">
              {{ unitAreaLine(unit) }}
            </p>
            <div class="unit-materials">
              <button
                v-for="materialTab in UNIT_MATERIAL_TABS"
                :key="materialTab"
                type="button"
                class="unit-material-btn"
                :class="{ filled: unitMaterialHasContent(unit, materialTab) }"
                @click="openUnitMaterials(unit, materialTab)"
              >
                {{ materialTab }}
              </button>
            </div>
            <div class="unit-card-foot">
              <button type="button" class="unit-card-action" @click="openFloorPlanEdit(unit)">编辑</button>
              <button type="button" class="unit-card-action danger" @click="confirmDeleteFloorPlan(unit)">
                删除
              </button>
            </div>
          </article>
        </div>
      </section>

      <section v-else-if="activeTab === '楼盘动态'" class="news-panel">
        <div class="section-toolbar news-toolbar">
          <a-select
            v-model:value="newsTypeFilter"
            allow-clear
            placeholder="请选择动态类型"
            :options="BUILDING_NEWS_TYPE_OPTIONS"
            class="news-type-filter"
          />
          <a-button v-if="canUploadEstateContent" type="primary" @click="openNewsModal">
            新增动态
          </a-button>
        </div>
        <p v-if="!filteredNewsList.length" class="news-empty">
          {{
            newsList.length && newsTypeFilter
              ? '暂无该类型动态'
              : '暂无动态，点击右上角新增'
          }}
        </p>
        <div v-else class="news-feed">
          <article v-for="item in filteredNewsList" :key="item.id" class="news-card">
            <span v-if="buildingNewsTypeLabel(item)" class="news-type-tag">
              {{ buildingNewsTypeLabel(item) }}
            </span>
            <p class="news-author">{{ item.author }}</p>
            <time class="news-time">{{ item.publishedAt }}</time>
            <p v-if="newsBodyText(item)" class="news-body">{{ newsBodyText(item) }}</p>
            <div v-if="item.mediaPreviews?.length" class="news-media">
              <template v-for="(src, mediaIndex) in item.mediaPreviews" :key="mediaIndex">
                <video
                  v-if="isNewsVideoSrc(src)"
                  :src="assetUrl(src)"
                  class="news-thumb"
                  controls
                  playsinline
                  preload="metadata"
                />
                <img
                  v-else
                  :src="estateImageThumbUrl(src, 360)"
                  class="news-thumb news-thumb-clickable"
                  alt=""
                  role="button"
                  tabindex="0"
                  @click="previewBuildingImageList(item.mediaPreviews, mediaIndex)"
                  @keydown.enter="previewBuildingImageList(item.mediaPreviews, mediaIndex)"
                >
              </template>
            </div>
          </article>
        </div>
      </section>

      <section v-else-if="activeTab === '楼盘相册'">
        <div v-if="albumTabs.length" class="album-subtabs">
          <button
            v-for="tab in albumTabs"
            :key="tab"
            type="button"
            class="album-subtab"
            :class="{ active: albumSubTab === tab }"
            @click="albumSubTab = tab"
          >
            {{ tab }}
          </button>
        </div>
        <div v-else class="album-frame">
          <p class="album-empty">暂无相册图片</p>
        </div>
        <div v-if="albumTabs.length" class="album-frame">
          <div v-if="activeAlbumCategory" class="album-grid">
            <p v-if="!activeAlbumCategory.images?.length" class="album-empty">暂无图片</p>
            <figure
              v-for="(item, idx) in activeAlbumCategory.images"
              :key="`${activeAlbumCategory.name}-${idx}`"
              class="album-shot"
            >
              <div class="album-media-frame">
                <img v-if="item.image" :src="estateImageThumbUrl(item.image, 480)" class="unit-photo small" :alt="item.title">
                <div v-else class="plan-mock small" />
                <button
                  v-if="item.image"
                  type="button"
                  class="media-preview-btn"
                  aria-label="预览大图"
                  @click.stop="previewBuildingImageList(activeAlbumCategory.images, idx)"
                >
                  预览
                </button>
              </div>
              <figcaption>{{ item.title }}</figcaption>
            </figure>
          </div>
        </div>
      </section>

      <section v-else-if="activeTab === EARLY_STAGE_PRODUCT_TAB">
        <div class="section-toolbar">
          <a-input v-model:value="planKeyword" allow-clear placeholder="输入搜索关键词" class="search">
            <template #prefix><Search :size="16" /></template>
          </a-input>
          <a-select
            v-model:value="planProductTypeFilter"
            allow-clear
            placeholder="请选择产品类型"
            :options="EARLY_STAGE_PRODUCT_TYPE_OPTIONS"
            class="plan-type-filter"
          />
          <a-button v-if="canUploadEstateContent" type="primary" @click="openPlanUpload">
            <template #icon><Upload :size="16" /></template>
            上传
          </a-button>
        </div>
        <a-table
          :data-source="filteredPlans"
          row-key="id"
          :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
          :scroll="{ x: 960 }"
        >
          <a-table-column title="序号" key="idx" :width="64">
            <template #default="{ index }">{{ index + 1 }}</template>
          </a-table-column>
          <a-table-column title="关联楼盘" data-index="estate" key="estate" :width="140">
            <template #default="{ record }">
              <a-button type="link" class="link-cell">{{ record.estate }}</a-button>
            </template>
          </a-table-column>
          <a-table-column title="产品类型" key="productType" :width="128">
            <template #default="{ record }">{{ earlyProductTypeLabel(record) }}</template>
          </a-table-column>
          <a-table-column title="备注" data-index="remark" key="remark" :width="160" ellipsis />
          <a-table-column title="文件名称" key="fileName" :width="220">
            <template #default="{ record }">
              <span class="plan-file-cell">
                <img
                  v-if="planRecordIsImage(record)"
                  :src="planRecordPreviewUrl(record)"
                  class="plan-file-cell-thumb"
                  alt=""
                >
                <a-button type="link" size="small" class="plan-file-link" @click="viewPlan(record)">
                  {{ record.fileName }}
                </a-button>
              </span>
            </template>
          </a-table-column>
          <a-table-column title="状态" key="state" :width="100">
            <template #default="{ record }">
              <a-tag :color="stateColor(record.state)">{{ record.state }}</a-tag>
            </template>
          </a-table-column>
          <a-table-column title="上传人" data-index="uploader" key="uploader" :width="100" />
          <a-table-column title="上传时间" data-index="uploadedAt" key="uploadedAt" :width="170" />
          <a-table-column title="操作" key="action" fixed="right" :width="120">
            <template #default="{ record }">
              <a-button type="link" size="small" @click="viewPlan(record)">查看</a-button>
              <a-button
                v-if="canDeletePlan(record)"
                type="link"
                size="small"
                danger
                @click="removePlan(record)"
              >删除</a-button>
            </template>
          </a-table-column>
        </a-table>
      </section>

      <BuildingSweepPanel v-else-if="activeTab === '房源动态'" :building="building" />

      <BuildingAerialPanel
        v-else-if="activeTab === '航拍'"
        :building-id="buildingId"
        :can-manage="canUploadEstateContent"
        @refresh="loadBuilding"
      />
    </div>

    <a-modal
      v-model:open="newsOpen"
      title="新增楼盘动态"
      width="560px"
      destroy-on-close
      ok-text="确定"
      cancel-text="取消"
      :confirm-loading="newsSubmitting"
      :ok-button-props="{ danger: true }"
      @cancel="closeNewsModal"
      @ok="onNewsModalOk"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘名称</span>
          <span class="static-name">{{ building.name }}</span>
        </label>
        <label class="upload-field">
          <span class="upload-label required">动态类型</span>
          <a-select
            v-model:value="newsType"
            allow-clear
            placeholder="请选择动态类型"
            :options="BUILDING_NEWS_TYPE_OPTIONS"
          />
        </label>
        <div class="upload-field">
          <span class="upload-label required">上传 (图片/视频)</span>
          <div class="upload-slots">
            <button
              v-for="(slot, index) in newsSlots"
              :key="`news-${index}-${slot.name}`"
              type="button"
              class="upload-slot filled"
            >
              <img
                v-if="slot.kind === 'image'"
                :src="slot.objectUrl"
                class="slot-preview"
                alt=""
              >
              <video
                v-else
                :src="slot.objectUrl"
                class="slot-preview"
                muted
                playsinline
              />
              <span class="slot-remove" role="button" tabindex="0" @click.stop="clearNewsSlot(index)">
                <X :size="14" />
              </span>
            </button>
            <button type="button" class="upload-slot" @click="pickNewsFile">
              <Plus :size="28" class="slot-plus" />
            </button>
          </div>
          <input
            ref="newsFileInput"
            type="file"
            accept="image/*,video/*"
            class="hidden-input"
            @change="onNewsFile"
          >
        </div>
        <label class="upload-field">
          <span class="upload-label">动态描述</span>
          <a-textarea v-model:value="newsText" :rows="4" placeholder="请输入动态描述" />
        </label>
      </div>
    </a-modal>

    <a-modal
      v-model:open="planUploadOpen"
      :title="`上传${EARLY_STAGE_PRODUCT_TAB}`"
      width="560px"
      destroy-on-close
      @cancel="closePlanUpload"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘名称</span>
          <span class="static-name">{{ building.name }}</span>
        </label>
        <label class="upload-field">
          <span class="upload-label required">产品类型</span>
          <a-select
            v-model:value="planUploadProductType"
            allow-clear
            placeholder="请选择产品类型"
            :options="EARLY_STAGE_PRODUCT_TYPE_OPTIONS"
          />
        </label>
        <div class="upload-field">
          <span class="upload-label required">上传 (文件/图片)</span>
          <PlanFileUploadPicker v-model="planUploadFiles" />
        </div>
        <label class="upload-field">
          <span class="upload-label">备注</span>
          <a-textarea
            v-model:value="planUploadRemark"
            :rows="3"
            :maxlength="500"
            show-count
            placeholder="请输入备注，非必填"
          />
        </label>
      </div>
      <template #footer>
        <a-button class="news-modal-cancel" @click="closePlanUpload">取消</a-button>
        <a-button type="primary" danger :loading="planUploading" @click="submitPlanUpload">确定</a-button>
      </template>
    </a-modal>

    <a-modal
      v-model:open="teamEditOpen"
      title="编辑团队成员"
      width="480px"
      destroy-on-close
      ok-text="保存"
      cancel-text="取消"
      :confirm-loading="teamManagerSaving"
      @cancel="closeTeamEdit"
      @ok="submitTeamManager"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘经理</span>
          <a-select
            v-model:value="teamManagerName"
            show-search
            allow-clear
            placeholder="输入姓名搜索员工"
            :filter-option="false"
            :loading="employeeSearchLoading"
            :options="employeeOptions"
            @search="searchEmployeesForManager"
          />
        </label>
        <p class="team-edit-hint">保存后将同步更新楼盘列表中的「楼盘经理」列。</p>
      </div>
    </a-modal>

    <a-modal
      v-model:open="floorPlanFormOpen"
      :title="floorPlanEditingId != null ? '编辑户型' : '新增户型'"
      width="520px"
      destroy-on-close
      ok-text="确定"
      cancel-text="取消"
      :confirm-loading="floorPlanSaving"
      @cancel="closeFloorPlanForm"
      @ok="submitFloorPlanForm"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘名称</span>
          <span class="static-name">{{ building?.name }}</span>
        </label>
        <label class="upload-field">
          <span class="upload-label required">面积</span>
          <a-input
            v-model:value="floorPlanForm.area"
            placeholder="请输入面积，如 251"
            suffix="㎡"
            maxlength="12"
          />
        </label>
        <label class="upload-field">
          <span class="upload-label required">几居</span>
          <a-select
            v-model:value="floorPlanForm.label"
            allow-clear
            placeholder="请选择几居"
            :options="FLOOR_PLAN_ROOM_OPTIONS.map((v) => ({ label: v, value: v }))"
          />
        </label>
        <div class="upload-field">
          <span class="upload-label required">户型图</span>
          <div class="floor-plan-upload-row">
            <a-upload
              accept="image/jpeg,image/png,image/webp,image/gif"
              :show-upload-list="false"
              :custom-request="uploadFloorPlanImageRequest"
            >
              <a-button :loading="floorPlanImageUploading">
                <template #icon><Upload :size="16" /></template>
                上传户型图
              </a-button>
            </a-upload>
            <img
              v-if="floorPlanForm.image"
              :src="assetUrl(floorPlanForm.image)"
              class="floor-plan-thumb"
              alt=""
            >
          </div>
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="imagePreviewOpen"
      title="图片预览"
      width="min(960px, 92vw)"
      :footer="null"
      centered
      destroy-on-close
    >
      <div v-if="imagePreviewUrls.length" class="building-image-preview">
        <img :src="imagePreviewUrls[imagePreviewIndex]" alt="">
        <div v-if="imagePreviewUrls.length > 1" class="building-image-preview-nav">
          <a-button size="small" @click="shiftBuildingImagePreview(-1)">上一张</a-button>
          <span>{{ imagePreviewIndex + 1 }} / {{ imagePreviewUrls.length }}</span>
          <a-button size="small" @click="shiftBuildingImagePreview(1)">下一张</a-button>
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="openingScheduleModalOpen"
      title="开盘时间详情"
      :footer="null"
      width="640px"
    >
      <div class="dongtai-modal-list">
        <article v-for="(row, idx) in openingSchedule" :key="idx" class="dongtai-modal-card">
          <h4>{{ row.date || '—' }}</h4>
          <p v-if="row['开盘时间']"><span>开盘时间</span>{{ row['开盘时间'] }}</p>
          <p v-if="row['开盘楼栋']"><span>开盘楼栋</span>{{ row['开盘楼栋'] }}</p>
          <p v-if="row['开盘详情']"><span>开盘详情</span>{{ row['开盘详情'] }}</p>
        </article>
      </div>
    </a-modal>
    <a-modal
      v-model:open="deliveryScheduleModalOpen"
      title="交房时间详情"
      :footer="null"
      width="640px"
    >
      <div class="dongtai-modal-list">
        <article v-for="(row, idx) in deliverySchedule" :key="idx" class="dongtai-modal-card">
          <h4>{{ row.date || '—' }}</h4>
          <p v-if="row['交房时间']"><span>交房时间</span>{{ row['交房时间'] }}</p>
          <p v-if="row['交房楼栋']"><span>交房楼栋</span>{{ row['交房楼栋'] }}</p>
          <p v-if="row['交房详情']"><span>交房详情</span>{{ row['交房详情'] }}</p>
        </article>
      </div>
    </a-modal>
  </div>
</template>

<style scoped lang="less">
.admin-platform-page {
  min-height: 100%;
  background: var(--gray-0);
}

.detail-head {
  padding: 16px var(--page-padding) 0;

  .crumb-back {
    padding: 0;
  }

  .title {
    margin: 8px 0 0;
    font-size: 22px;
    font-weight: 600;
  }
}

.detail-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  padding: 12px var(--page-padding) 0;
  border-bottom: 1px solid var(--gray-100);
}

.detail-tab {
  padding: 8px 2px 12px;
  border: none;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  background: none;
  color: var(--gray-700);
  font-size: 15px;
  cursor: pointer;

  &.active {
    border-bottom-color: var(--main-color);
    color: var(--main-700);
    font-weight: 600;
  }
}

.page-body {
  padding: 20px var(--page-padding) 40px;
}

.info-section {
  display: flex;
  flex-direction: column;
  gap: 32px;

  h3 {
    margin: 0 0 16px;
    font-size: 16px;
    font-weight: 600;
  }
}

.info-section-top,
.info-section-bottom {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 32px 40px;
}

.info-section-bottom:has(.dongtai-col:only-child),
.info-section-bottom:has(.team-col:only-child) {
  grid-template-columns: minmax(0, 1fr);
  max-width: 50%;
}

.team-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--gray-100);

  h3 {
    margin: 0;
  }
}

.team-edit-link {
  padding: 0;
  border: none;
  background: none;
  font-size: 14px;
  color: var(--main-color);
  cursor: pointer;

  &:hover {
    color: var(--main-700);
  }
}

.team-edit-hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--gray-500);
  line-height: 1.5;
}

.info-list {
  margin: 0;
  padding: 0;
  list-style: none;

  li {
    display: grid;
    grid-template-columns: 120px 1fr;
    gap: 8px;
    padding: 8px 0;
    border-bottom: 1px solid var(--gray-50);
    font-size: 14px;
    line-height: 1.6;
  }

  span {
    color: var(--gray-500);
  }

  b {
    font-weight: 400;
    color: var(--gray-1000);
  }
}

.unit-filters-row {
  align-items: center;

  .unit-filters {
    flex: 1;
    min-width: 0;
    margin-bottom: 0;
  }

  :deep(.ant-btn-primary) {
    flex-shrink: 0;
    margin-left: auto;
  }
}

.unit-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 16px;
}

.unit-filter {
  padding: 4px 12px;
  border: 1px solid var(--gray-150);
  border-radius: 4px;
  background: var(--gray-0);
  color: var(--gray-700);
  cursor: pointer;

  &.active {
    border-color: var(--main-color);
    color: var(--main-700);
  }
}

.unit-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 16px;
}

.unit-card {
  overflow: hidden;
  border: 1px solid var(--gray-100);
  border-radius: 4px;
  background: var(--gray-0);
}

.unit-card-foot {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 0 10px 10px;
}

.unit-card-action {
  padding: 0;
  border: none;
  background: none;
  font-size: 12px;
  color: var(--color-primary-600);
  cursor: pointer;

  &.danger {
    color: var(--color-error-600);
  }
}

.floor-plan-upload-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.floor-plan-thumb {
  width: 72px;
  height: 72px;
  object-fit: cover;
  border-radius: 4px;
  border: 1px solid var(--gray-100);
}

.unit-plan {
  position: relative;
  display: block;
  width: 100%;
  height: 200px;
  padding: 0;
  border: none;
  background: var(--gray-50);
  cursor: pointer;
}

.unit-plan-frame {
  position: relative;
}

.unit-enlarge-btn {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  height: 24px;
  padding: 0 8px;
  border: none;
  border-radius: 3px;
  background: color-mix(in srgb, var(--gray-900) 72%, transparent);
  color: var(--gray-0);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;

  &:hover {
    background: color-mix(in srgb, var(--gray-900) 85%, transparent);
  }
}

.unit-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  background: var(--gray-50);
  border-top: 1px solid var(--gray-100);
  border-bottom: 1px solid var(--gray-100);
}

.unit-head-title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--gray-900);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.unit-room-tag {
  flex: none;
  padding: 2px 8px;
  border-radius: 3px;
  background: color-mix(in srgb, var(--main-100) 70%, var(--gray-0));
  color: var(--main-700);
  font-size: 11px;
}

.unit-materials {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  padding: 8px 10px 10px;
}

.unit-material-btn {
  min-height: 28px;
  padding: 4px 6px;
  border: 1px solid var(--gray-200);
  border-radius: 3px;
  background: var(--gray-0);
  color: var(--gray-600);
  font-size: 12px;
  line-height: 1.2;
  cursor: pointer;

  &:hover {
    border-color: var(--main-300);
    color: var(--main-700);
  }

  &.filled {
    border-color: var(--color-error-500);
    color: var(--color-error-700);
    background: var(--color-error-50);
    font-weight: 500;

    &:hover {
      border-color: var(--color-error-500);
      color: var(--color-error-700);
    }
  }
}

.unit-photo {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: var(--gray-25);

  &.small {
    height: 120px;
  }
}

.plan-mock {
  width: 100%;
  height: 100%;
  background:
    linear-gradient(var(--gray-200) 1px, transparent 1px) 0 0 / 20px 20px,
    linear-gradient(90deg, var(--gray-200) 1px, transparent 1px) 0 0 / 20px 20px,
    var(--gray-25);

  &.small {
    height: 120px;
  }
}

.unit-layout-line {
  margin: 0;
  padding: 10px 10px 0;
  color: var(--gray-900);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.4;
}

.unit-meta {
  margin: 0;
  padding: 4px 10px 12px;
  color: var(--gray-700);
  font-size: 13px;
  line-height: 1.5;

  &.unit-meta--lead {
    padding-top: 10px;
  }
}

.plan-file-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
}

.plan-file-cell-thumb {
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  border: 1px solid var(--gray-200);
  border-radius: 4px;
  object-fit: cover;
  background: var(--gray-50);
}

.plan-file-link {
  max-width: 160px;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.section-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;

  .search {
    width: min(320px, 100%);
  }

  .plan-type-filter {
    width: min(200px, 100%);
  }

  .news-type-filter {
    width: min(220px, 100%);
  }

  .ant-btn-primary:last-child {
    margin-left: auto;
  }
}

.news-empty {
  margin: 0;
  padding: 32px 0;
  text-align: center;
  color: var(--gray-500);
  font-size: 14px;
}

.news-feed {
  display: flex;
  flex-direction: column;
}

.news-card {
  padding: 16px 0 20px;
  border-bottom: 1px dashed var(--gray-200);

  &:last-child {
    border-bottom: none;
    padding-bottom: 0;
  }

  .news-type-tag {
    display: inline-block;
    margin-bottom: 10px;
    padding: 4px 12px;
    border-radius: 999px;
    background: var(--main-20);
    color: var(--main-600);
    font-size: 12px;
    font-weight: 500;
    line-height: 1.4;
  }

  .news-author {
    margin: 0 0 6px;
    font-size: 14px;
    font-weight: 600;
    color: var(--gray-900);
    line-height: 1.4;
  }

  .news-time {
    display: block;
    margin-bottom: 10px;
    color: var(--gray-500);
    font-size: 13px;
    line-height: 1.4;
  }

  .news-body {
    margin: 0 0 12px;
    color: var(--gray-800);
    font-size: 14px;
    line-height: 1.6;
  }
}

.news-media {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.news-thumb-clickable {
  cursor: pointer;
}

.news-thumb {
  width: 120px;
  height: 90px;
  border-radius: 4px;
  object-fit: cover;
  background: var(--gray-100);

  &--placeholder {
    width: 120px;
    height: 90px;
    background: linear-gradient(135deg, var(--gray-100), var(--gray-50));
  }
}

.album-subtabs {
  display: flex;
  gap: 24px;
  margin-bottom: 16px;
}

.album-subtab {
  padding: 6px 0;
  border: none;
  border-bottom: 2px solid transparent;
  background: none;
  color: var(--gray-700);
  cursor: pointer;

  &.active {
    border-bottom-color: var(--main-color);
    color: var(--main-700);
    font-weight: 600;
  }
}

.album-frame {
  padding: 12px;
  border: 1px solid var(--gray-100);
  border-radius: 8px;
  background: var(--gray-25);
}

.master-photo-wrap {
  position: relative;
}

.master-photo {
  display: block;
  width: 100%;
  max-height: 720px;
  object-fit: contain;
  border-radius: 4px;
  background: var(--gray-0);
}

.album-media-frame {
  position: relative;
  display: block;
}

.media-preview-btn {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 32px;
  height: 22px;
  padding: 0 6px;
  border: none;
  border-radius: 3px;
  background: var(--main-600);
  color: var(--gray-0);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;

  &:hover {
    background: var(--main-700);
  }
}

.building-image-preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;

  img {
    display: block;
    max-width: 100%;
    max-height: min(72vh, 720px);
    object-fit: contain;
  }
}

.building-image-preview-nav {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: var(--gray-700);
}

.master-plan {
  min-height: 420px;
  border-radius: 4px;
  background:
    linear-gradient(160deg, var(--main-50), var(--gray-0) 45%, var(--color-success-50)),
    repeating-linear-gradient(
      90deg,
      color-mix(in srgb, var(--main-200) 35%, transparent) 0,
      color-mix(in srgb, var(--main-200) 35%, transparent) 12px,
      transparent 12px,
      transparent 24px
    );
}

.album-empty {
  width: 100%;
  margin: 0;
  padding: 24px 0;
  color: var(--gray-500);
  font-size: 13px;
  text-align: center;
}

.album-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}

.album-shot {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.album-shot figcaption {
  font-size: 12px;
  color: var(--gray-700);
  line-height: 1.35;
  word-break: break-all;
}

.album-unit {
  padding: 0;
  border: none;
  background: none;
  cursor: pointer;

  span {
    display: block;
    margin-top: 6px;
    font-size: 13px;
    text-align: center;
    color: var(--gray-900);
  }
}

.link-cell {
  padding: 0;
}

.upload-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.upload-field {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.upload-hint {
  margin: 0;
  color: var(--gray-500);
  font-size: 13px;
}

.upload-label {
  font-size: 14px;
  color: var(--gray-900);

  &.required::before {
    margin-right: 2px;
    color: var(--color-error-600);
    content: '*';
  }
}

.static-name {
  font-size: 14px;
  color: var(--gray-800);
}

.upload-slots {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.upload-slot {
  position: relative;
  display: flex;
  overflow: hidden;
  align-items: center;
  justify-content: center;
  width: 96px;
  height: 96px;
  padding: 0;
  border: 1px dashed var(--gray-300);
  border-radius: 4px;
  background: var(--gray-0);
  cursor: pointer;

  &.filled {
    border-style: solid;
    border-color: var(--gray-200);
    cursor: default;
  }

  .slot-preview {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .slot-remove {
    position: absolute;
    top: 4px;
    right: 4px;
    display: flex;
    padding: 2px;
    border-radius: 4px;
    background: color-mix(in srgb, var(--gray-0) 85%, transparent);
    color: var(--gray-700);
    cursor: pointer;

    &:hover {
      color: var(--color-error-600);
    }
  }

  .slot-plus {
    color: var(--gray-400);
  }
}

.hidden-input {
  display: none;
}

:deep(.ant-modal-footer .ant-btn-default) {
  border-color: var(--color-error-500);
  color: var(--color-error-700);

  &:hover {
    border-color: var(--color-error-700);
    color: var(--color-error-700);
  }
}

.dongtai-value {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  text-align: right;

  b {
    font-weight: 600;
    color: var(--gray-900);
  }
}

.dongtai-detail-link {
  padding: 0;
  border: none;
  background: none;
  font-size: 14px;
  font-weight: 400;
  color: var(--main-color);
  cursor: pointer;

  &:hover {
    color: var(--main-700);
  }
}

.dongtai-modal-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 60vh;
  overflow-y: auto;
}

.dongtai-modal-card {
  padding: 16px;
  border: 1px solid var(--gray-100);
  border-radius: 8px;
  background: var(--gray-10);

  h4 {
    margin: 0 0 12px;
    font-size: 16px;
    font-weight: 600;
    color: var(--color-error-500);
  }

  p {
    margin: 0 0 8px;
    font-size: 14px;
    line-height: 1.5;
    color: var(--gray-800);

    span {
      display: inline-block;
      min-width: 72px;
      margin-right: 8px;
      color: var(--gray-500);
    }
  }
}

@media (max-width: 900px) {
  .info-section-top,
  .info-section-bottom {
    grid-template-columns: 1fr;
  }

  .info-section-bottom:has(.dongtai-col:only-child),
  .info-section-bottom:has(.team-col:only-child) {
    max-width: none;
  }
}
</style>