<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { Plus, Search, Upload, X } from 'lucide-vue-next'
import PlanFileUploadPicker from '@/components/admin/PlanFileUploadPicker.vue'
import { BUILDING_MASTER_PLANS, BUILDING_PROFILE_DEFAULT } from '@/data/adminPlatformSeed'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle } from '@/utils/adminPlatformBundleSync'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { assetUrl } from '@/utils/assetUrl'
import { openPlanFiles, planRecordsFromUploads } from '@/utils/planFiles'
import { useUserStore } from '@/stores/user'
import BuildingSweepPanel from '@/views/admin/BuildingSweepPanel.vue'

const DETAIL_TABS = ['楼盘详情', '户型', '楼盘动态', '楼盘相册', '整体产品方案', '扫楼']

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const activeTab = ref('楼盘详情')
const building = ref(null)
const unitRoomFilter = ref('全部')
const albumSubTab = ref('总平面')
const planKeyword = ref('')

const newsList = ref([])
const newsOpen = ref(false)
const newsSubmitting = ref(false)
const newsText = ref('')
const newsSlots = ref([])
const newsFileInput = ref(null)

const planRows = ref([])
const planUploadOpen = ref(false)
const planUploading = ref(false)
const planUploadFiles = ref([])

const buildingId = computed(() => String(route.params.id || ''))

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

const units = computed(() => {
  const plans = building.value?.floorPlans
  if (Array.isArray(plans) && plans.length) return plans
  return adminPlatformStore.unitsForBuilding(buildingId.value)
})
const photoAlbum = computed(() => {
  const raw = building.value?.detailProfile?.photoAlbum
  if (raw && typeof raw === 'object') return raw
  return null
})
const masterPlan = computed(
  () => photoAlbum.value?.masterPlan || BUILDING_MASTER_PLANS[buildingId.value] || ''
)
const albumTabs = computed(() => {
  const cats = photoAlbum.value?.categories
  if (Array.isArray(cats) && cats.length) {
    return ['总平面', ...cats.map((c) => c.name)]
  }
  return ['总平面', '户型图']
})
const activeAlbumCategory = computed(() => {
  if (albumSubTab.value === '总平面' || albumSubTab.value === '户型图') return null
  return photoAlbum.value?.categories?.find((c) => c.name === albumSubTab.value) || null
})

const unitFilters = computed(() => {
  const counts = { 一居: 0, 二居: 0, 三居: 0, 四居: 0 }
  for (const u of units.value) counts[u.label] = (counts[u.label] || 0) + 1
  return [
    { key: '全部', count: units.value.length },
    ...Object.entries(counts).map(([key, count]) => ({ key, count }))
  ]
})

const filteredUnits = computed(() => {
  if (unitRoomFilter.value === '全部') return units.value
  return units.value.filter((u) => u.label === unitRoomFilter.value)
})

const filteredPlans = computed(() => {
  let list = [...planRows.value]
  const q = planKeyword.value.trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      [row.fileName, row.layout, row.uploader].join(' ').toLowerCase().includes(q)
    )
  }
  return list
})

async function loadBuilding() {
  try {
    const data = await estateBuildingApi.getBuilding(buildingId.value)
    building.value = data?.building ?? null
  } catch (err) {
    message.error(err?.message || '加载楼盘失败')
    building.value = null
  }
  if (!building.value) {
    message.error('未找到该楼盘')
    router.replace({ name: 'AdminPlatformBuildings' })
    return
  }
  await ensureAdminPlatformBundle()
  newsList.value = adminPlatformStore.attachNewsMedia(adminPlatformStore.newsForBuilding(buildingId.value))
  planRows.value = adminPlatformStore.plansForBuilding(buildingId.value, building.value.name)
  const tab = route.query.tab
  if (typeof tab === 'string' && DETAIL_TABS.includes(tab)) {
    activeTab.value = tab
  }
}

function goBack() {
  router.push({ name: 'AdminPlatformBuildings' })
}

function openUnitGallery(unit) {
  router.push({
    name: 'AdminPlatformBuildingUnitGallery',
    params: { id: buildingId.value },
    query: unit?.id != null ? { unit: String(unit.id) } : {}
  })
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
  return '户型'
}

function unitAreaLine(unit) {
  const area = String(unit?.area || '').trim()
  return area || '—'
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
  if (!picked.length && !text) {
    message.warning('请上传图片/视频或填写楼盘信息')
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
  planUploadOpen.value = true
}

function closePlanUpload() {
  planUploadOpen.value = false
}

async function submitPlanUpload() {
  if (planUploading.value) return
  const picked = planUploadFiles.value
  if (!picked.length) {
    message.warning('请上传 Word、Excel、PDF 或 CAD（dwg/dxf）')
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
    const startId = planRows.value.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0) + 1
    const uploader = userStore.user?.name || userStore.user?.username || '当前用户'
    const uploadedAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
    const newRows = planRecordsFromUploads(uploaded, {
      startId,
      estate: b.name,
      buildingId: b.id,
      province: b.province,
      city: b.city,
      district: b.district,
      uploader,
      uploadedAt
    })
    planRows.value.unshift(...newRows)
    adminPlatformStore.savePlansForBuilding(b.id, b.name, planRows.value)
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

function removePlan(row) {
  Modal.confirm({
    title: '删除方案',
    content: `确认删除「${row.fileName}」？`,
    okType: 'danger',
    onOk: () => {
      planRows.value = planRows.value.filter((item) => item.id !== row.id)
      adminPlatformStore.savePlansForBuilding(building.value.id, building.value.name, planRows.value)
      message.success('已删除')
    }
  })
}

function stateColor(state) {
  return state === '上传成功' ? 'success' : 'error'
}

watch(() => route.params.id, loadBuilding, { immediate: false })

onMounted(loadBuilding)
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
            <li><span>开盘时间</span><b>{{ profile.openingTime }}</b></li>
            <li><span>交房时间</span><b>{{ profile.deliveryTime }}</b></li>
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
      </section>

      <section v-else-if="activeTab === '户型'">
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
        <div class="unit-grid">
          <article v-for="unit in filteredUnits" :key="unit.id" class="unit-card">
            <button type="button" class="unit-plan" aria-label="查看户型图库" @click="openUnitGallery(unit)">
              <span class="unit-status">{{ unit.status }}</span>
              <img v-if="unit.image" :src="assetUrl(unit.image)" class="unit-photo" :alt="unit.title" />
              <div v-else class="plan-mock" aria-hidden="true" />
            </button>
            <div class="unit-banner">
              <em>{{ unit.label }}</em>
            </div>
            <p class="unit-layout-line">{{ unitLayoutTitle(unit) }}</p>
            <p class="unit-meta">{{ unitAreaLine(unit) }}</p>
          </article>
        </div>
      </section>

      <section v-else-if="activeTab === '楼盘动态'">
        <div class="section-toolbar">
          <a-button type="primary" @click="openNewsModal">新增动态</a-button>
        </div>
        <div class="news-feed">
          <article v-for="item in newsList" :key="item.id" class="news-card">
            <header>
              <b>{{ item.author }}</b>
              <time>{{ item.publishedAt }}</time>
            </header>
            <p v-if="newsBodyText(item)">{{ newsBodyText(item) }}</p>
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
                  :src="assetUrl(src)"
                  class="news-thumb"
                  alt=""
                >
              </template>
            </div>
          </article>
        </div>
      </section>

      <section v-else-if="activeTab === '楼盘相册'">
        <div class="album-subtabs">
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
        <div class="album-frame">
          <img
            v-if="albumSubTab === '总平面' && masterPlan"
            :src="assetUrl(masterPlan)"
            class="master-photo"
            alt="总平面"
          />
          <div v-else-if="albumSubTab === '总平面'" class="master-plan" />
          <div v-else-if="activeAlbumCategory" class="album-grid">
            <figure
              v-for="(item, idx) in activeAlbumCategory.images"
              :key="`${activeAlbumCategory.name}-${idx}`"
              class="album-shot"
            >
              <img v-if="item.image" :src="assetUrl(item.image)" class="unit-photo small" :alt="item.title" />
              <div v-else class="plan-mock small" />
              <figcaption>{{ item.title }}</figcaption>
            </figure>
          </div>
          <div v-else class="album-grid">
            <button
              v-for="unit in units"
              :key="unit.id"
              type="button"
              class="album-unit"
              @click="openUnitGallery(unit)"
            >
              <img v-if="unit.image" :src="assetUrl(unit.image)" class="unit-photo small" :alt="unit.title" />
              <div v-else class="plan-mock small" />
              <span>{{ unit.title }}</span>
            </button>
          </div>
        </div>
      </section>

      <section v-else-if="activeTab === '整体产品方案'">
        <div class="section-toolbar">
          <a-input v-model:value="planKeyword" allow-clear placeholder="输入搜索关键词" class="search">
            <template #prefix><Search :size="16" /></template>
          </a-input>
          <a-button type="primary" @click="openPlanUpload">
            <template #icon><Upload :size="16" /></template>
            上传
          </a-button>
        </div>
        <a-table
          :data-source="filteredPlans"
          row-key="id"
          :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
          :scroll="{ x: 1100 }"
        >
          <a-table-column title="序号" key="idx" :width="64">
            <template #default="{ index }">{{ index + 1 }}</template>
          </a-table-column>
          <a-table-column title="关联楼盘" data-index="estate" key="estate" :width="140">
            <template #default="{ record }">
              <a-button type="link" class="link-cell">{{ record.estate }}</a-button>
            </template>
          </a-table-column>
          <a-table-column title="省" data-index="province" key="province" :width="88" />
          <a-table-column title="市" data-index="city" key="city" :width="88" />
          <a-table-column title="区/县" data-index="district" key="district" :width="100" />
          <a-table-column title="户型" data-index="layout" key="layout" :width="80" />
          <a-table-column title="文件名称" data-index="fileName" key="fileName" />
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
              <a-button type="link" size="small" danger @click="removePlan(record)">删除</a-button>
            </template>
          </a-table-column>
        </a-table>
      </section>

      <BuildingSweepPanel v-else-if="activeTab === '扫楼'" :building="building" />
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
          <span class="upload-label">楼盘信息</span>
          <a-textarea v-model:value="newsText" :rows="4" placeholder="请输入楼盘动态信息" />
        </label>
      </div>
    </a-modal>

    <a-modal
      v-model:open="planUploadOpen"
      title="上传整体产品方案"
      width="560px"
      destroy-on-close
      @cancel="closePlanUpload"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘名称</span>
          <span class="static-name">{{ building.name }}</span>
        </label>
        <div class="upload-field">
          <span class="upload-label required">上传 (Word / Excel / PDF)</span>
          <PlanFileUploadPicker v-model="planUploadFiles" />
        </div>
      </div>
      <template #footer>
        <a-button class="news-modal-cancel" @click="closePlanUpload">取消</a-button>
        <a-button type="primary" danger :loading="planUploading" @click="submitPlanUpload">确定</a-button>
      </template>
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
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 32px 48px;

  h3 {
    margin: 0 0 16px;
    font-size: 16px;
    font-weight: 600;
  }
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

.unit-status {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 1;
  padding: 2px 8px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--color-warning-500) 90%, var(--gray-1000));
  color: var(--gray-0);
  font-size: 12px;
  font-style: normal;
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

.unit-banner {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding: 6px 10px;
  background: color-mix(in srgb, var(--gray-1000) 55%, transparent);
  color: var(--gray-0);
  font-size: 12px;

  em {
    font-style: normal;
    opacity: 0.95;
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

  .ant-btn-primary:last-child {
    margin-left: auto;
  }
}

.news-feed {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.news-card {
  padding-bottom: 20px;
  border-bottom: 1px solid var(--gray-100);

  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;

    b {
      font-size: 14px;
    }

    time {
      color: var(--gray-500);
      font-size: 13px;
    }
  }

  p {
    margin: 0 0 12px;
    color: var(--gray-800);
    line-height: 1.6;
  }
}

.news-media {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.news-thumb {
  width: min(240px, 100%);
  max-height: 200px;
  border-radius: 4px;
  object-fit: cover;

  &--placeholder {
    width: min(480px, 100%);
    height: 160px;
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

.master-photo {
  display: block;
  width: 100%;
  max-height: 720px;
  object-fit: contain;
  border-radius: 4px;
  background: var(--gray-0);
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

@media (max-width: 900px) {
  .info-section {
    grid-template-columns: 1fr;
  }
}
</style>