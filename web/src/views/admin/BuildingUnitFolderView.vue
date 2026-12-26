<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { ArrowLeft, Check, Plus, X } from 'lucide-vue-next'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import {
  ensureAdminPlatformBundle,
  scheduleAdminPlatformBundleSync
} from '@/utils/adminPlatformBundleSync'
import { assetUrl } from '@/utils/assetUrl'
import { estateImageThumbUrl } from '@/utils/estatePublicImage'
import { buildUnitGalleryShareTitle } from '@/utils/unitGalleryShareTitle'
import {
  isUnitGalleryDocumentItem,
  isUnitGalleryVideoFile,
  isUnitGalleryVideoItem,
  mediaKindFromUnitGalleryFile,
  mergeUnitGalleryImagesFromServer,
  normalizeUnitGalleryLinkUrl,
  normalizeUnitGalleryStoredUrl,
  unitGalleryDocumentIconUrl,
  unitGalleryDocumentLabel,
  unitGalleryItemMediaType,
  nextUnitGallerySpaceFileNames
} from '@/utils/unitGalleryAssets'
import {
  documentEmbedPreviewSrc,
  publicFileAbsoluteUrl,
  usesOfficeOnlinePreview
} from '@/utils/officeDocumentPreview'
import { useUserStore } from '@/stores/user'
import {
  UNIT_GALLERY_FOLDER_TABS,
  UNIT_GALLERY_MATERIAL_TABS,
  unitGalleryIsRoamingMaterial,
  unitGalleryMaterialNeedsSpace
} from '@/constants/unitGalleryMaterialTabs'
import {
  DEFAULT_UNIT_GALLERY_SCHEME,
  UNIT_GALLERY_SCHEMES,
  UNIT_GALLERY_SCHEME_ALL,
  normalizeUnitGalleryScheme,
  normalizeUnitGalleryViewScheme
} from '@/constants/unitGallerySchemes'
import {
  unitGallerySchemeGroups,
  unitGallerySchemesWithTabItems
} from '@/utils/unitGalleryFolder'
import { canManageEstateBuilding, loadEstateRosterAccess } from '@/utils/estateRosterAccess'
import {
  readUnitGalleryShareSelection,
  writeUnitGalleryShareSelection
} from '@/utils/unitGalleryShareSelection'
import {
  unitGalleryItemIsShareable,
  unitGalleryMediaKindAllowedForUpload,
  unitGalleryShareSheetKindFromItem,
  unitGalleryUploadAccept,
  unitGalleryUploadFieldHint,
  unitGalleryUploadInvalidKindMessage,
  unitGalleryUploadSizeHint,
  unitGalleryUploadFileWithinSizeLimit,
  unitGalleryUploadTooLargeMessage
} from '@/constants/unitGalleryUploadRules'

const FOLDER_TABS = UNIT_GALLERY_FOLDER_TABS
const IMAGE_MATERIAL_TYPES = UNIT_GALLERY_MATERIAL_TABS
const MAX_UPLOAD_FILES = 9

const SPACES = [
  '客厅', '餐厅', '客餐厅',
  '厨房', '主卧', '次卧/儿童房',
  '书房', '主卫', '公卫',
  '阳台', '玄关', '衣帽间',
  '茶室', '影音室', '酒窖',
  '健身房', '长辈房', '客房'
]

const props = defineProps({
  building: { type: Object, required: true },
  folder: { type: Object, required: true },
  initialTab: { type: String, default: '毛坯图' },
  initialScheme: { type: String, default: UNIT_GALLERY_SCHEME_ALL },
  unitMaterialMode: { type: Boolean, default: false }
})
const emit = defineEmits(['back', 'tab-change', 'scheme-change'])

const userStore = useUserStore()
const rosterAccess = ref(null)
const canUploadEstateContent = computed(() =>
  canManageEstateBuilding(rosterAccess.value, props.building?.id)
)

onMounted(async () => {
  try {
    rosterAccess.value = await loadEstateRosterAccess()
  } catch {
    rosterAccess.value = null
  }
})

function resolveMaterialTab(tab) {
  const text = String(tab || '').trim()
  return UNIT_GALLERY_MATERIAL_TABS.includes(text) ? text : '毛坯图'
}

const activeTab = ref(resolveMaterialTab(props.initialTab))
const activeScheme = ref(normalizeUnitGalleryViewScheme(props.initialScheme))
const uploadScheme = ref(DEFAULT_UNIT_GALLERY_SCHEME)
const images = ref([])
const selectedIds = ref([])
const uploadOpen = ref(false)
const uploading = ref(false)
const sharing = ref(false)
const materialType = ref('毛坯图')
const space = ref('客厅')
const slots = ref([])
const roamLinkUrl = ref('')
const roamRemark = ref('')
const fileInputRef = ref(null)
const docPreviewOpen = ref(false)
const docPreviewItem = ref(null)

const addressText = computed(() => {
  const city = props.building?.city || '长沙'
  const folder = props.folder || {}
  const room = folder.name || [folder.buildingNo, folder.roomNo].filter(Boolean).join('')
  const area = folder.area ? `${folder.area}m²` : ''
  return [city, room, area].filter(Boolean).join(' · ')
})
const schemeGroups = computed(() =>
  unitGallerySchemeGroups(images.value, activeTab.value, activeScheme.value)
)

const visibleImages = computed(() => schemeGroups.value.flatMap((group) => group.items))

const hiddenSelectedCount = computed(() => {
  const visible = new Set(visibleImages.value.map((row) => row.id))
  return selectedIds.value.filter((id) => !visible.has(id)).length
})

const shareButtonLabel = computed(() => {
  if (sharing.value) return '分享中…'
  const n = selectedIds.value.length
  return n ? `分享（${n}）` : '分享'
})

const schemesWithTabItems = computed(() =>
  unitGallerySchemesWithTabItems(images.value, activeTab.value)
)

const schemeFilterOptions = computed(() => [
  { label: UNIT_GALLERY_SCHEME_ALL, value: UNIT_GALLERY_SCHEME_ALL },
  ...schemesWithTabItems.value.map((value) => ({ label: value, value }))
])

const uploadSchemeOptions = computed(() =>
  UNIT_GALLERY_SCHEMES.map((value) => ({ label: value, value }))
)

watch(
  () => props.initialTab,
  (tab) => {
    activeTab.value = resolveMaterialTab(tab)
  }
)

watch(
  () => props.initialScheme,
  (scheme) => {
    activeScheme.value = normalizeUnitGalleryViewScheme(scheme)
  }
)

watch(schemesWithTabItems, (schemes) => {
  if (activeScheme.value === UNIT_GALLERY_SCHEME_ALL) return
  if (!schemes.includes(activeScheme.value)) {
    activeScheme.value = UNIT_GALLERY_SCHEME_ALL
    if (props.unitMaterialMode) emit('scheme-change', UNIT_GALLERY_SCHEME_ALL)
  }
})

function switchMaterialTab(tab) {
  const next = resolveMaterialTab(tab)
  activeTab.value = next
  if (props.unitMaterialMode) emit('tab-change', next)
}

function switchScheme(scheme) {
  const next = normalizeUnitGalleryViewScheme(scheme)
  activeScheme.value = next
  if (props.unitMaterialMode) emit('scheme-change', next)
}
async function loadImages() {
  const folderId = props.folder?.id
  if (!folderId) {
    images.value = []
    return
  }
  await ensureAdminPlatformBundle()
  try {
    const data = await estateBuildingApi.listUnitGalleryImages(folderId)
    mergeUnitGalleryImagesFromServer(adminPlatformStore, folderId, data?.images)
  } catch {
    /* 使用本地缓存 */
  }
  images.value = adminPlatformStore.unitGalleryImagesForFolder(folderId)
  const known = new Set(images.value.map((row) => row.id))
  selectedIds.value = selectedIds.value.filter((id) => known.has(id))
}

async function loadFolderData() {
  const folderId = props.folder?.id
  if (folderId) {
    selectedIds.value = readUnitGalleryShareSelection(folderId)
  } else {
    selectedIds.value = []
  }
  await loadImages()
}

watch(() => props.folder?.id, loadFolderData, { immediate: true })

watch(
  selectedIds,
  (ids) => {
    const folderId = props.folder?.id
    if (folderId) writeUnitGalleryShareSelection(folderId, ids)
  },
  { deep: true }
)

function mediaKindLabel(kind) {
  if (kind && kind !== 'image' && kind !== 'video') return unitGalleryDocumentLabel(kind)
  return kind === 'video' ? '视频' : '图片'
}

const docPreviewKind = computed(() =>
  docPreviewItem.value ? unitGalleryItemMediaType(docPreviewItem.value) : ''
)

const docPreviewSrc = computed(() => {
  if (!docPreviewItem.value?.url) return ''
  return documentEmbedPreviewSrc(docPreviewItem.value.url, docPreviewKind.value)
})

function openDocumentItem(item) {
  if (!item?.url) {
    message.warning('文件地址无效')
    return
  }
  const kind = unitGalleryItemMediaType(item)
  if (kind === 'cad') {
    downloadDocumentItem(item)
    return
  }
  docPreviewItem.value = item
  docPreviewOpen.value = true
}

function closeDocumentPreview() {
  docPreviewOpen.value = false
  docPreviewItem.value = null
}

function downloadDocumentItem(item = docPreviewItem.value) {
  const url = publicFileAbsoluteUrl(item?.url)
  if (!url) {
    message.warning('文件地址无效')
    return
  }
  window.open(url, '_blank', 'noopener,noreferrer')
}

function todayText() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}.${month}.${day}`
}

function uploadedAtText(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function revokeSlot(slot) {
  if (slot?.objectUrl) URL.revokeObjectURL(slot.objectUrl)
}

function resetSlots() {
  for (const slot of slots.value) revokeSlot(slot)
  slots.value = []
}

function openUpload() {
  materialType.value = IMAGE_MATERIAL_TYPES.includes(activeTab.value) ? activeTab.value : '毛坯图'
  uploadScheme.value =
    activeScheme.value === UNIT_GALLERY_SCHEME_ALL
      ? DEFAULT_UNIT_GALLERY_SCHEME
      : activeScheme.value
  space.value = '客厅'
  roamLinkUrl.value = ''
  roamRemark.value = ''
  resetSlots()
  uploadOpen.value = true
}

function closeUpload() {
  uploadOpen.value = false
  roamLinkUrl.value = ''
  roamRemark.value = ''
  resetSlots()
}

const canPickMoreFiles = computed(
  () => !uploading.value && slots.value.length < MAX_UPLOAD_FILES
)

const uploadAccept = computed(() => unitGalleryUploadAccept(materialType.value))

const uploadTypeHint = computed(() => unitGalleryUploadFieldHint(materialType.value))
const uploadSizeHint = computed(() => unitGalleryUploadSizeHint(materialType.value))

const uploadModalTitle = computed(() =>
  unitGalleryIsRoamingMaterial(materialType.value) ? '上传漫游链接' : '上传素材'
)

watch(materialType, () => {
  if (uploadOpen.value) resetSlots()
})

function pickFiles() {
  if (!canPickMoreFiles.value) return
  fileInputRef.value?.click()
}

function compressImage(file) {
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(objectUrl)
      const scale = Math.min(1, 1600 / img.width)
      const width = Math.max(1, Math.round(img.width * scale))
      const height = Math.max(1, Math.round(img.height * scale))
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        reject(new Error('无法处理图片'))
        return
      }
      ctx.drawImage(img, 0, 0, width, height)
      canvas.toBlob((blob) => {
        if (!blob) {
          reject(new Error('无法处理图片'))
          return
        }
        const base = file.name.replace(/\.[^.]+$/, '') || 'image'
        resolve(new File([blob], `${base}.jpg`, { type: 'image/jpeg' }))
      }, 'image/jpeg', 0.82)
    }
    img.onerror = () => {
      URL.revokeObjectURL(objectUrl)
      reject(new Error('无法读取图片'))
    }
    img.src = objectUrl
  })
}

async function prepareUploadFile(file) {
  if (file.size <= 4 * 1024 * 1024 && /jpe?g|png|webp/.test(file.type)) return file
  return compressImage(file)
}

function slotFromFile(file) {
  const kind = mediaKindFromUnitGalleryFile(file)
  if (!kind || !unitGalleryMediaKindAllowedForUpload(materialType.value, kind)) return null
  const objectUrl = kind === 'image' || kind === 'video' ? URL.createObjectURL(file) : ''
  return {
    file,
    name: file.name,
    kind,
    objectUrl
  }
}

function onFilesChange(event) {
  const input = event.target
  const files = [...(input.files || [])]
  input.value = ''
  if (!files.length) return
  const next = [...slots.value]
  let skipped = 0
  let oversized = 0
  for (const file of files) {
    if (next.length >= MAX_UPLOAD_FILES) break
    const slot = slotFromFile(file)
    if (!slot) {
      skipped += 1
      continue
    }
    if (!unitGalleryUploadFileWithinSizeLimit(file)) {
      oversized += 1
      continue
    }
    next.push(slot)
  }
  if (oversized) message.warning(`部分文件超过大小限制（${uploadSizeHint.value || '见类型说明'}）`)
  if (skipped) message.warning(unitGalleryUploadInvalidKindMessage(materialType.value))
  if (!next.length && files.length) {
    message.warning('请选择有效文件')
    return
  }
  slots.value = next
}

function clearSlot(index) {
  revokeSlot(slots.value[index])
  slots.value = slots.value.filter((_, i) => i !== index)
}

function toggleSelect(id) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = [...next]
}

function shareImagePath(url) {
  const raw = String(url || '').split('?')[0].split('#')[0]
  if (raw.startsWith('/public/')) return raw
  try {
    if (/^https?:\/\//i.test(raw)) {
      const { pathname } = new URL(raw)
      if (pathname.startsWith('/public/')) return pathname
    }
  } catch {
    return raw
  }
  const base = import.meta.env.BASE_URL || '/'
  if (base !== '/' && raw.startsWith(base)) {
    const stripped = `/${raw.slice(base.length).replace(/^\//, '')}`
    if (stripped.startsWith('/public/')) return stripped
  }
  return raw
}

async function copyShareUrl(url) {
  try {
    await copyTextToClipboard(url)
    message.success('链接已复制')
  } catch {
    message.warning('复制失败，请手动选择链接')
  }
}

async function shareSelected() {
  const idSet = new Set(selectedIds.value)
  const picked = images.value.filter((item) => idSet.has(item.id))
  if (!picked.length) {
    message.warning('请选择要分享的素材')
    return
  }
  const sheets = picked
    .filter((item) => unitGalleryItemIsShareable(item))
    .map((item) => {
      const kind = unitGalleryShareSheetKindFromItem(item)
      const mediaKind = unitGalleryItemMediaType(item)
      return {
        title: item.name || mediaKindLabel(mediaKind),
        url: shareImagePath(item.url),
        kind
      }
    })
    .filter((sheet) => sheet.url.startsWith('/public/'))
  if (!sheets.length) {
    message.error('所选素材无法分享（分享链接仅支持图片与视频）')
    return
  }
  sharing.value = true
  try {
    const title = buildUnitGalleryShareTitle(props.building, props.folder, picked)
    const saved = await encyclopediaApi.createShare({ title, parts: [], sheets })
    const url = `${window.location.origin}/share/encyclopedia/${saved.share.id}`
    Modal.success({
      title: '分享链接已生成',
      content: url,
      okText: '复制',
      onOk: () => copyShareUrl(url)
    })
  } catch (err) {
    message.error(err?.message || '生成分享链接失败')
  } finally {
    sharing.value = false
  }
}

function rememberDeleted(dataset, id) {
  if (id == null || id === '') return
  const current = adminPlatformStore.loadDeletedRowIds()
  const list = Array.isArray(current[dataset]) ? current[dataset].map(String) : []
  const key = String(id)
  if (!list.includes(key)) list.push(key)
  current[dataset] = list
  adminPlatformStore.saveDeletedRowIds(current)
}

function removeMedia(row) {
  Modal.confirm({
    title: '删除素材',
    content: `确认删除「${row.name || '该文件'}」？`,
    okType: 'danger',
    onOk: () => {
      const next = adminPlatformStore.loadUnitGalleryImages().filter((item) => item.id !== row.id)
      if (!adminPlatformStore.saveUnitGalleryImages(next)) {
        message.error('删除失败')
        return
      }
      rememberDeleted('unitGalleryImages', row.id)
      selectedIds.value = selectedIds.value.filter((id) => id !== row.id)
      loadImages()
      message.success('已删除')
    }
  })
}

async function submitRoamingLink() {
  const normalized = normalizeUnitGalleryLinkUrl(roamLinkUrl.value)
  if (!normalized || !/^https?:\/\/.+/i.test(normalized)) {
    message.warning('请输入有效漫游链接')
    return
  }
  uploading.value = true
  try {
    const folderImages = adminPlatformStore.unitGalleryImagesForFolder(props.folder.id)
    const uploadSchemeValue = normalizeUnitGalleryScheme(uploadScheme.value)
    const [name] = nextUnitGallerySpaceFileNames({
      space: '',
      materialType: materialType.value,
      existingRows: folderImages,
      count: 1,
      scheme: uploadSchemeValue
    })
    const remark = String(roamRemark.value || '').trim().slice(0, 200)
    const entry = {
      id: `ugi-${Date.now()}`,
      folderId: props.folder.id,
      buildingId: props.building.id,
      materialType: materialType.value,
      scheme: normalizeUnitGalleryScheme(uploadScheme.value),
      space: '',
      name: name || `${materialType.value}1`,
      url: normalized,
      mediaType: 'link',
      remark,
      uploadedAt: todayText(),
      uploader: userStore.username || '当前用户'
    }
    const all = adminPlatformStore.loadUnitGalleryImages()
    all.unshift(entry)
    if (!adminPlatformStore.saveUnitGalleryImages(all)) {
      message.error('保存失败')
      return
    }
    scheduleAdminPlatformBundleSync()
    images.value = adminPlatformStore.unitGalleryImagesForFolder(props.folder.id)
    switchMaterialTab(materialType.value)
    closeUpload()
    message.success('漫游链接已保存')
  } finally {
    uploading.value = false
  }
}

async function submitUpload() {
  if (unitGalleryIsRoamingMaterial(materialType.value)) {
    await submitRoamingLink()
    return
  }
  const picked = slots.value
  if (!picked.length) {
    message.warning('请选择文件')
    return
  }
  const invalid = picked.some(
    (slot) => !unitGalleryMediaKindAllowedForUpload(materialType.value, slot.kind)
  )
  if (invalid) {
    message.warning(unitGalleryUploadInvalidKindMessage(materialType.value))
    return
  }
  const tooBig = picked.find((slot) => !unitGalleryUploadFileWithinSizeLimit(slot.file))
  if (tooBig) {
    message.warning(unitGalleryUploadTooLargeMessage(tooBig.kind))
    return
  }
  uploading.value = true
  try {
    const created = []
    const itemSpace = unitGalleryMaterialNeedsSpace(materialType.value) ? space.value : ''
    const folderImages = adminPlatformStore.unitGalleryImagesForFolder(props.folder.id)
    const uploadSchemeValue = normalizeUnitGalleryScheme(uploadScheme.value)
    const uploadNames = nextUnitGallerySpaceFileNames({
      space: itemSpace,
      materialType: materialType.value,
      existingRows: folderImages,
      count: picked.length,
      scheme: uploadSchemeValue
    })
    for (let index = 0; index < picked.length; index += 1) {
      const slot = picked[index]
      const file =
        slot.kind === 'image' ? await prepareUploadFile(slot.file) : slot.file
      const data = await estateBuildingApi.uploadUnitGalleryMedia(file)
      const rawUrl = data?.image_url || data?.url
      if (!rawUrl) throw new Error('上传失败')
      const url = normalizeUnitGalleryStoredUrl(rawUrl)
      const kind =
        data?.mediaType || mediaKindFromUnitGalleryFile(slot.file) || (isUnitGalleryVideoFile(slot.file) ? 'video' : 'image')
      created.push({
        id: `ugi-${Date.now()}-${created.length}`,
        folderId: props.folder.id,
        buildingId: props.building.id,
        materialType: materialType.value,
        scheme: normalizeUnitGalleryScheme(uploadScheme.value),
        space: itemSpace,
        name: uploadNames[index] || `${itemSpace || materialType.value}1`,
        url,
        mediaType: kind,
        uploadedAt: todayText(),
        uploader: userStore.username || '当前用户'
      })
    }
    const all = adminPlatformStore.loadUnitGalleryImages()
    all.unshift(...created)
    if (!adminPlatformStore.saveUnitGalleryImages(all)) {
      message.error('图片已上传，但列表保存失败')
      return
    }
    scheduleAdminPlatformBundleSync()
    images.value = adminPlatformStore.unitGalleryImagesForFolder(props.folder.id)
    switchMaterialTab(materialType.value)
    loadFolderData()
    closeUpload()
    message.success('上传成功')
  } catch (err) {
    message.error(err?.message || '上传失败')
  } finally {
    uploading.value = false
  }
}

onBeforeUnmount(() => {
  for (const slot of slots.value) revokeSlot(slot)
})
</script>

<template>
  <div class="admin-platform-page">
    <div class="folder-head">
      <a-breadcrumb>
        <a-breadcrumb-item>工作区</a-breadcrumb-item>
        <a-breadcrumb-item>
          <a-button type="link" class="crumb-link" @click="emit('back')">楼盘管理 - 户型 - 素材</a-button>
        </a-breadcrumb-item>
      </a-breadcrumb>
      <div class="folder-toolbar">
        <a-button type="link" class="back-link" @click="emit('back')">
          <ArrowLeft :size="16" />{{ unitMaterialMode ? '返回户型' : '返回图库' }}
        </a-button>
        <div class="folder-tabs">
          <button
            v-for="tab in FOLDER_TABS"
            :key="tab"
            type="button"
            class="folder-tab"
            :class="{ active: activeTab === tab }"
            @click="switchMaterialTab(tab)"
          >
            {{ tab }}
          </button>
        </div>
        <div class="folder-actions">
          <a-button v-if="canUploadEstateContent" type="primary" @click="openUpload">
            上传图片
          </a-button>
          <a-button :loading="sharing" @click="shareSelected">{{ shareButtonLabel }}</a-button>
        </div>
      </div>
    </div>

    <div class="page-body">
      <div class="scheme-filter-row">
        <a-select
          class="scheme-select"
          :value="activeScheme"
          :options="schemeFilterOptions"
          @change="switchScheme"
        />
        <p v-if="hiddenSelectedCount" class="share-selection-hint">
          另有 {{ hiddenSelectedCount }} 项已选（其它页签或方案）
        </p>
      </div>
      <template v-if="schemeGroups.length">
        <section
          v-for="group in schemeGroups"
          :key="group.scheme"
          class="scheme-section"
        >
          <div class="scheme-bar">
            <span class="scheme-mark" aria-hidden="true" />
            <span class="scheme-title">{{ group.scheme }}</span>
          </div>
          <div class="photo-grid">
            <article v-for="item in group.items" :key="item.id" class="photo-card">
          <div class="photo-frame">
            <div
              v-if="unitGalleryIsRoamingMaterial(item.materialType)"
              class="roam-thumb"
            >
              <span class="roam-thumb-label">漫游链接</span>
            </div>
            <video
              v-else-if="isUnitGalleryVideoItem(item)"
              :src="assetUrl(item.url)"
              muted
              playsinline
              preload="metadata"
              controls
            />
            <img
              v-else-if="!isUnitGalleryDocumentItem(item)"
              :src="estateImageThumbUrl(item.url, 480)"
              :alt="item.name"
            >
            <div
              v-else
              class="doc-thumb"
              role="button"
              tabindex="0"
              @click="openDocumentItem(item)"
              @keydown.enter="openDocumentItem(item)"
            >
              <img
                class="doc-thumb-icon"
                :src="unitGalleryDocumentIconUrl(unitGalleryItemMediaType(item))"
                :alt="mediaKindLabel(unitGalleryItemMediaType(item))"
              >
              <span>{{ mediaKindLabel(unitGalleryItemMediaType(item)) }}</span>
            </div>
            <button
              type="button"
              class="photo-check"
              :class="{ on: selectedIds.includes(item.id) }"
              :aria-label="selectedIds.includes(item.id) ? '取消选择' : '选择素材'"
              @click="toggleSelect(item.id)"
            >
              <Check :size="14" />
            </button>
          </div>
          <strong>{{ item.name }}</strong>
          <p v-if="unitGalleryIsRoamingMaterial(item.materialType)" class="roam-link-line">
            <a :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.url }}</a>
          </p>
          <p v-if="item.remark" class="roam-remark">{{ item.remark }}</p>
          <p>
            <span>上传时间：{{ item.uploadedAt }}</span>
            <span>上传人：{{ item.uploader }}</span>
          </p>
          <div class="photo-actions">
            <a-button
              v-if="isUnitGalleryDocumentItem(item)"
              type="link"
              size="small"
              @click.stop="openDocumentItem(item)"
            >
              打开
            </a-button>
            <a-button type="link" size="small" danger @click.stop="removeMedia(item)">
              删除
            </a-button>
          </div>
            </article>
          </div>
        </section>
      </template>
      <a-empty v-else description="当前分类还没有素材" />
    </div>

    <a-modal
      v-model:open="docPreviewOpen"
      :title="docPreviewItem?.name || '文档预览'"
      width="min(960px, 94vw)"
      destroy-on-close
      :footer="null"
      @cancel="closeDocumentPreview"
    >
      <p v-if="usesOfficeOnlinePreview(docPreviewKind)" class="doc-preview-hint">
        使用 Office 在线预览（文件须公网可访问）。体积很大的 PPT 可能无法加载，请点击下方「下载原文件」用 Office/WPS 打开。
      </p>
      <iframe
        v-if="docPreviewSrc"
        class="doc-preview-iframe"
        :src="docPreviewSrc"
        :title="docPreviewItem?.name || '文档预览'"
      />
      <div class="doc-preview-actions">
        <a-button @click="downloadDocumentItem()">下载原文件</a-button>
        <a-button type="primary" @click="closeDocumentPreview">关闭</a-button>
      </div>
    </a-modal>

    <a-modal
      v-model:open="uploadOpen"
      :title="uploadModalTitle"
      width="720px"
      :mask-closable="!uploading"
      :closable="!uploading"
      @cancel="closeUpload"
    >
      <template #footer>
        <a-button type="primary" :disabled="uploading" @click="closeUpload">取消</a-button>
        <a-button type="primary" :loading="uploading" @click="submitUpload">确定</a-button>
      </template>
      <div class="upload-form">
        <div class="form-row">
          <span class="form-label">楼盘详细地址</span>
          <a-input :value="addressText" disabled />
        </div>
        <div class="form-row">
          <span class="form-label required">请选择方案</span>
          <a-select v-model:value="uploadScheme" :options="uploadSchemeOptions" placeholder="请选择方案" />
        </div>
        <div class="form-row">
          <span class="form-label required">素材类型</span>
          <a-radio-group v-model:value="materialType">
            <a-radio v-for="item in IMAGE_MATERIAL_TYPES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <div v-if="unitGalleryMaterialNeedsSpace(materialType)" class="form-row">
          <span class="form-label required">空间</span>
          <a-radio-group v-model:value="space" class="space-grid">
            <a-radio v-for="item in SPACES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
          <p class="form-hint inline-hint">该类型仅支持上传图片、视频</p>
        </div>
        <p v-else-if="materialType === '平面图'" class="form-hint">
          平面图支持图片、视频、CAD（.dwg / .dxf）、PDF，无需选择空间；CAD / PDF 可预览或下载。
          <template v-if="uploadSizeHint">（{{ uploadSizeHint }}）</template>
        </p>
        <p v-else-if="uploadSizeHint" class="form-hint">{{ uploadSizeHint }}</p>
        <template v-if="unitGalleryIsRoamingMaterial(materialType)">
          <p class="form-hint">毛坯漫游 / 效果漫游仅填写全景 H5 链接，不上传文件</p>
          <div class="form-row">
            <span class="form-label required">上传链接</span>
            <a-input
              v-model:value="roamLinkUrl"
              placeholder="请输入漫游链接地址，如 https://..."
              allow-clear
            />
          </div>
          <div class="form-row">
            <span class="form-label">备注</span>
            <a-input
              v-model:value="roamRemark"
              placeholder="选填"
              allow-clear
              :maxlength="200"
              show-count
            />
          </div>
        </template>
        <div v-else class="form-row">
          <span class="form-label required">
            上传<br><small v-if="uploadTypeHint">（{{ uploadTypeHint }}）</small>
          </span>
          <div class="upload-slots">
            <button
              v-for="(slot, index) in slots"
              :key="`slot-${index}-${slot.name}`"
              type="button"
              class="upload-slot filled"
            >
              <video
                v-if="slot.kind === 'video'"
                :src="slot.objectUrl"
                muted
                playsinline
                preload="metadata"
              />
              <img v-else-if="slot.objectUrl" :src="slot.objectUrl" alt="">
              <span v-else class="slot-doc">
                <img
                  class="slot-doc-icon"
                  :src="unitGalleryDocumentIconUrl(slot.kind)"
                  :alt="mediaKindLabel(slot.kind)"
                >
              </span>
              <span class="slot-remove" @click.stop="clearSlot(index)">
                <X :size="14" />
              </span>
            </button>
            <button
              v-if="canPickMoreFiles"
              type="button"
              class="upload-slot"
              @click="pickFiles"
            >
              <Plus :size="22" class="slot-plus" />
            </button>
            <input
              ref="fileInputRef"
              type="file"
              :accept="uploadAccept"
              multiple
              class="hidden-input"
              @change="onFilesChange"
            >
          </div>
        </div>
      </div>
    </a-modal>
  </div>
</template>

<style scoped lang="less">
.admin-platform-page {
  min-height: 100%;
  background: var(--gray-0);
}

.folder-head {
  padding: 16px var(--page-padding) 0;
}

.crumb-link,
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: auto;
  padding: 0;
}

.folder-toolbar {
  display: flex;
  align-items: center;
  gap: 28px;
  margin-top: 12px;
}

.folder-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 20px 28px;
}

.folder-tab {
  padding: 8px 0;
  border: none;
  border-bottom: 2px solid transparent;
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

.folder-actions {
  display: flex;
  gap: 12px;
  margin-left: auto;
}

.page-body {
  padding: 20px var(--page-padding) 40px;
}

.scheme-filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px 12px;
  margin-bottom: 16px;
}

.share-selection-hint {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary, #8c8c8c);
}

.scheme-section + .scheme-section {
  margin-top: 28px;
}

.scheme-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}

.scheme-mark {
  width: 4px;
  height: 16px;
  border-radius: 2px;
  background: var(--main-color);
}

.scheme-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--gray-900);
}

.scheme-select {
  width: 120px;
}

.link-table {
  background: var(--gray-0);
}

.link-url {
  color: var(--main-700);
  word-break: break-all;
}

.roam-thumb {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  min-height: 120px;
  background: var(--main-15);
  color: var(--main-700);
  font-size: 14px;
}

.roam-link-line {
  display: block !important;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.45;
  word-break: break-all;

  a {
    color: var(--main-color);
  }
}

.roam-remark {
  display: block;
  margin: 4px 0 0;
  color: var(--gray-600);
  font-size: 12px;
  line-height: 1.45;
}

.photo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 20px 16px;
}

.photo-card {
  min-width: 0;

  strong {
    display: block;
    margin-top: 8px;
    color: var(--gray-900);
    font-size: 14px;
    font-weight: 400;
  }

  p {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    margin: 4px 0 0;
    color: var(--gray-500);
    font-size: 12px;
  }

  .photo-del {
    margin-top: 4px;
    padding: 0;
    height: auto;
  }
}

.photo-frame {
  position: relative;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border-radius: 2px;
  background: var(--gray-50);

  img,
  video {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .doc-thumb {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    height: 100%;
    color: var(--gray-600);
    font-size: 13px;
    cursor: pointer;
  }

  .doc-thumb-icon {
    width: 48px;
    height: 48px;
    object-fit: contain;
  }
}

.photo-actions {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
  margin-top: 4px;
}

.photo-check {
  position: absolute;
  top: 8px;
  right: 8px;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 1px solid var(--gray-0);
  border-radius: 4px;
  background: color-mix(in srgb, var(--gray-1000) 28%, transparent);
  color: transparent;
  cursor: pointer;

  &.on {
    border-color: var(--main-color);
    background: var(--main-color);
    color: var(--gray-0);
  }
}

.upload-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding-top: 8px;
}

.form-row {
  display: grid;
  grid-template-columns: 120px 1fr;
  align-items: start;
  gap: 12px;
}

.form-label {
  padding-top: 6px;
  color: var(--gray-800);
  text-align: right;

  small {
    color: var(--gray-500);
    font-size: 12px;
  }

  &.required::before {
    margin-right: 2px;
    color: var(--color-error-600);
    content: '*';
  }
}

.space-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 8px;
}

.form-hint {
  margin: 0;
  color: var(--gray-500);
  font-size: 12px;
  line-height: 1.5;

  &.inline-hint {
    grid-column: 2;
    margin-top: -4px;
  }
}

.upload-slots {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.upload-slot {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 88px;
  height: 88px;
  padding: 0;
  overflow: hidden;
  border: 1px dashed var(--main-200, var(--main-color));
  border-radius: 4px;
  background: var(--gray-0);
  cursor: pointer;

  img,
  video {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  &.filled {
    border-style: solid;
    cursor: default;
  }

  .slot-doc {
    display: grid;
    place-items: center;
    width: 100%;
    height: 100%;
    padding: 8px;
  }

  .slot-doc-icon {
    width: 40px;
    height: 40px;
    object-fit: contain;
  }
}

.slot-plus {
  color: var(--main-color);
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
}

.hidden-input {
  display: none;
}

.doc-preview-hint {
  margin: 0 0 12px;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}

.doc-preview-iframe {
  width: 100%;
  min-height: min(72vh, 760px);
  border: none;
  border-radius: 8px;
  background: var(--gray-50);
}

.doc-preview-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}
</style>
