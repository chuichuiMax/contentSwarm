<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { ArrowLeft, Check, Plus, X } from 'lucide-vue-next'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import {
  ensureAdminPlatformBundle,
  flushAdminPlatformBundleSync,
  scheduleAdminPlatformBundleSync
} from '@/utils/adminPlatformBundleSync'
import { assetUrl } from '@/utils/assetUrl'
import {
  isUnitGalleryDocumentItem,
  isUnitGalleryVideoFile,
  isUnitGalleryVideoItem,
  mediaKindFromUnitGalleryFile,
  mergeUnitGalleryImagesFromServer,
  mergeUnitGalleryLinksFromServer,
  normalizeUnitGalleryLinkUrl,
  normalizeUnitGalleryStoredUrl,
  unitGalleryDocumentIconUrl,
  unitGalleryDocumentLabel,
  unitGalleryItemMediaType
} from '@/utils/unitGalleryAssets'
import {
  documentEmbedPreviewSrc,
  publicFileAbsoluteUrl,
  usesOfficeOnlinePreview
} from '@/utils/officeDocumentPreview'
import { useUserStore } from '@/stores/user'
import { DECORATION_GALLERY_STYLES } from '@/data/decorationGalleryStyles'

const IMAGE_MATERIAL_TYPES = ['毛坯图', '效果图', '平面图']
const FOLDER_TABS = [...IMAGE_MATERIAL_TYPES, '链接']
const LINK_MATERIAL_TYPES = ['毛坯图', '效果图', '平面图']
const MAX_UPLOAD_FILES = 9
const MEDIA_ACCEPT =
  'image/*,video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm,.m4v,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.dwg,.dxf,application/pdf,application/acad,application/x-dwg,application/dxf'
const SHAREABLE_MEDIA = new Set(['image', 'video', 'pdf'])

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
  folder: { type: Object, required: true }
})
const emit = defineEmits(['back'])

const userStore = useUserStore()
const activeTab = ref('毛坯图')
const images = ref([])
const links = ref([])
const selectedIds = ref([])
const uploadOpen = ref(false)
const linkUploadOpen = ref(false)
const linkEditingId = ref('')
const linkUrl = ref('')
const linkMaterialType = ref('毛坯图')
const linkDesignStyle = ref(undefined)
const linkRemark = ref('')
const linkDesignStyleOptions = DECORATION_GALLERY_STYLES.map((label) => ({ value: label, label }))
const uploading = ref(false)
const sharing = ref(false)
const materialType = ref('毛坯图')
const space = ref('客厅')
const slots = ref([])
const fileInputRef = ref(null)
const docPreviewOpen = ref(false)
const docPreviewItem = ref(null)

const isLinkTab = computed(() => activeTab.value === '链接')
const addressText = computed(() => {
  const city = props.building?.city || '长沙'
  const folder = props.folder || {}
  const room = folder.name || [folder.buildingNo, folder.roomNo].filter(Boolean).join('')
  const area = folder.area ? `${folder.area}m²` : ''
  return [city, room, area].filter(Boolean).join(' · ')
})
const visibleImages = computed(() =>
  images.value.filter((item) => item.materialType === activeTab.value)
)
const sortedLinks = computed(() =>
  [...links.value].sort((a, b) => String(b.uploadedAt || '').localeCompare(String(a.uploadedAt || '')))
)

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
}

async function loadLinks() {
  const folderId = props.folder?.id
  if (!folderId) {
    links.value = []
    return
  }
  await ensureAdminPlatformBundle()
  try {
    const data = await estateBuildingApi.listUnitGalleryLinks(folderId)
    mergeUnitGalleryLinksFromServer(adminPlatformStore, folderId, data?.links)
  } catch {
    /* 使用本地缓存 */
  }
  links.value = adminPlatformStore.unitGalleryLinksForFolder(folderId)
}

async function loadFolderData() {
  await Promise.all([loadImages(), loadLinks()])
}

watch(() => props.folder?.id, loadFolderData, { immediate: true })

watch(activeTab, () => {
  selectedIds.value = []
})

function displayName(fileName, room, kind = 'image') {
  const fallback =
    { video: '视频', pdf: 'PDF', word: 'Word', excel: 'Excel', ppt: 'PPT', cad: 'CAD' }[kind] || '图片'
  const base = String(fileName || fallback).replace(/\.[^.]+$/, '') || fallback
  return room ? `${base}-${room}` : base
}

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
  if (isLinkTab.value) {
    openLinkUpload()
    return
  }
  materialType.value = IMAGE_MATERIAL_TYPES.includes(activeTab.value) ? activeTab.value : '毛坯图'
  space.value = '客厅'
  resetSlots()
  uploadOpen.value = true
}

function openLinkUpload() {
  linkEditingId.value = ''
  linkMaterialType.value = '毛坯图'
  linkDesignStyle.value = undefined
  linkRemark.value = ''
  linkUrl.value = ''
  linkUploadOpen.value = true
}

function openLinkEdit(row) {
  linkEditingId.value = String(row?.id || '')
  linkMaterialType.value = row?.materialType || '毛坯图'
  linkDesignStyle.value = row?.designStyle || undefined
  linkRemark.value = row?.remark || ''
  linkUrl.value = row?.url || ''
  linkUploadOpen.value = true
}

function closeLinkUpload() {
  linkUploadOpen.value = false
  linkEditingId.value = ''
  linkUrl.value = ''
  linkDesignStyle.value = undefined
  linkRemark.value = ''
}

function closeUpload() {
  uploadOpen.value = false
  resetSlots()
}

const canPickMoreFiles = computed(
  () => !uploading.value && slots.value.length < MAX_UPLOAD_FILES
)

const uploadAccept = computed(() => {
  if (materialType.value === '平面图') {
    return 'image/*,.png,.jpg,.jpeg,.webp,.dwg,.dxf,application/acad,application/x-dwg,application/dxf'
  }
  return MEDIA_ACCEPT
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
  if (!kind) return null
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
  for (const file of files) {
    if (next.length >= MAX_UPLOAD_FILES) break
    const slot = slotFromFile(file)
    if (!slot) {
      skipped += 1
      continue
    }
    next.push(slot)
  }
  if (skipped) message.warning('支持图片、视频、PDF、Excel、Word、PPT、CAD（dwg/dxf）')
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
  if (isLinkTab.value) {
    await shareSelectedLinks()
    return
  }
  const picked = visibleImages.value.filter((item) => selectedIds.value.includes(item.id))
  if (!picked.length) {
    message.warning('请选择要分享的素材')
    return
  }
  const sheets = picked
    .map((item) => {
      const kind = unitGalleryItemMediaType(item)
      return {
        title: item.name || mediaKindLabel(kind),
        url: shareImagePath(item.url),
        kind: kind === 'video' || kind === 'pdf' ? kind : 'image'
      }
    })
    .filter((sheet) => SHAREABLE_MEDIA.has(sheet.kind) && sheet.url.startsWith('/public/'))
  if (!sheets.length) {
    message.error('所选素材无法分享（仅支持图片、视频、PDF）')
    return
  }
  sharing.value = true
  try {
    const title = [props.building?.name, props.folder?.name, activeTab.value].filter(Boolean).join('-')
    const saved = await encyclopediaApi.createShare({ title: title || '户型图库', parts: [], sheets })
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

async function shareSelectedLinks() {
  const pool = sortedLinks.value
  if (!pool.length) {
    message.warning('请先上传链接')
    return
  }
  const sheets = pool.map((row) => ({
    title: `${row.materialType || '链接'} · ${row.url}`,
    url: normalizeUnitGalleryLinkUrl(row.url)
  }))
  sharing.value = true
  try {
    const title = [props.building?.name, props.folder?.name, '链接'].filter(Boolean).join('-')
    const saved = await encyclopediaApi.createShare({ title: title || '户型链接', parts: [], sheets })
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

function removeLink(row) {
  Modal.confirm({
    title: '删除链接',
    content: `确认删除「${row.url}」？`,
    okType: 'danger',
    onOk: () => {
      const next = adminPlatformStore.loadUnitGalleryLinks().filter((item) => item.id !== row.id)
      if (!adminPlatformStore.saveUnitGalleryLinks(next)) {
        message.error('删除失败')
        return
      }
      const tombstones = adminPlatformStore.loadDeletedRowIds()
      const blocked = new Set([...(tombstones.unitGalleryLinks || []), String(row.id)])
      adminPlatformStore.saveDeletedRowIds({ ...tombstones, unitGalleryLinks: [...blocked] })
      scheduleAdminPlatformBundleSync()
      loadLinks()
      message.success('已删除')
    }
  })
}

async function submitLinkUpload() {
  const normalized = normalizeUnitGalleryLinkUrl(linkUrl.value)
  if (!normalized || !/^https?:\/\/.+/i.test(normalized)) {
    message.warning('请输入有效链接')
    return Promise.reject(new Error('link'))
  }
  const patch = {
    folderId: props.folder.id,
    materialType: linkMaterialType.value,
    designStyle: linkDesignStyle.value || '',
    remark: (linkRemark.value || '').trim().slice(0, 200),
    url: normalized
  }
  if (linkEditingId.value) {
    const editId = linkEditingId.value
    const stamp = uploadedAtText()
    const applyEdit = (item) => ({ ...item, ...patch, updatedAt: stamp })
    const all = adminPlatformStore.loadUnitGalleryLinks().map((item) =>
      String(item.id) === editId ? applyEdit(item) : item
    )
    if (!adminPlatformStore.saveUnitGalleryLinks(all)) {
      message.error('保存失败')
      return Promise.reject(new Error('save'))
    }
    try {
      const data = await estateBuildingApi.updateUnitGalleryLink(editId, patch)
      const updated = data?.link
      if (updated && typeof updated === 'object') {
        const synced = adminPlatformStore.loadUnitGalleryLinks().map((item) =>
          String(item.id) === editId ? { ...item, ...updated } : item
        )
        adminPlatformStore.saveUnitGalleryLinks(synced)
      }
    } catch (err) {
      const status = err?.status ?? err?.response?.status
      if (status !== 404) {
        message.warning(err?.message || '服务端未更新，已保存本机并同步 bundle')
      }
    }
    try {
      await flushAdminPlatformBundleSync()
    } catch {
      scheduleAdminPlatformBundleSync()
    }
    activeTab.value = '链接'
    links.value = adminPlatformStore.unitGalleryLinksForFolder(props.folder.id)
    closeLinkUpload()
    message.success('链接已更新')
    return
  }
  const entry = {
    id: `ugl-${Date.now()}`,
    folderId: props.folder.id,
    buildingId: props.building.id,
    materialType: patch.materialType,
    designStyle: patch.designStyle,
    remark: patch.remark,
    url: patch.url,
    uploadedAt: uploadedAtText(),
    uploader: userStore.username || '当前用户'
  }
  const all = adminPlatformStore.loadUnitGalleryLinks()
  all.unshift(entry)
  if (!adminPlatformStore.saveUnitGalleryLinks(all)) {
    message.error('保存失败')
    return Promise.reject(new Error('save'))
  }
  scheduleAdminPlatformBundleSync()
  activeTab.value = '链接'
  loadLinks()
  closeLinkUpload()
  message.success('链接已保存')
}

async function submitUpload() {
  const picked = slots.value
  if (!picked.length) {
    message.warning('请选择文件')
    return
  }
  uploading.value = true
  try {
    const created = []
    const itemSpace = materialType.value === '平面图' ? '' : space.value
    for (const slot of picked) {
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
        space: itemSpace,
        name: displayName(slot.name, itemSpace, kind),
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
    activeTab.value = materialType.value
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
          <a-button type="link" class="crumb-link" @click="emit('back')">楼盘管理-户型-{{ isLinkTab ? '链接' : activeTab }}</a-button>
        </a-breadcrumb-item>
        <a-breadcrumb-item>{{ folder.name }}</a-breadcrumb-item>
      </a-breadcrumb>
      <div class="folder-toolbar">
        <a-button type="link" class="back-link" @click="emit('back')">
          <ArrowLeft :size="16" />返回图库
        </a-button>
        <div class="folder-tabs">
          <button
            v-for="tab in FOLDER_TABS"
            :key="tab"
            type="button"
            class="folder-tab"
            :class="{ active: activeTab === tab }"
            @click="activeTab = tab"
          >
            {{ tab }}
          </button>
        </div>
        <div class="folder-actions">
          <a-button type="primary" @click="openUpload">{{ isLinkTab ? '上传链接' : '上传' }}</a-button>
          <a-button :loading="sharing" @click="shareSelected">分享</a-button>
        </div>
      </div>
    </div>

    <div class="page-body">
      <template v-if="isLinkTab">
        <a-table
          v-if="sortedLinks.length"
          :data-source="sortedLinks"
          row-key="id"
          :pagination="false"
          class="link-table"
        >
          <a-table-column title="序号" key="seq" :width="72">
            <template #default="{ index }">{{ index + 1 }}</template>
          </a-table-column>
          <a-table-column title="链接" data-index="url" key="url">
            <template #default="{ record }">
              <a :href="record.url" target="_blank" rel="noopener noreferrer" class="link-url">{{ record.url }}</a>
            </template>
          </a-table-column>
          <a-table-column title="备注" data-index="remark" key="remark" :width="160">
            <template #default="{ record }">{{ record.remark || '—' }}</template>
          </a-table-column>
          <a-table-column title="风格" data-index="designStyle" key="designStyle" :width="120">
            <template #default="{ record }">{{ record.designStyle || '—' }}</template>
          </a-table-column>
          <a-table-column title="素材类型" data-index="materialType" key="materialType" :width="120" />
          <a-table-column title="上传人" data-index="uploader" key="uploader" :width="100" />
          <a-table-column title="上传时间" data-index="uploadedAt" key="uploadedAt" :width="180" />
          <a-table-column title="操作" key="action" :width="128">
            <template #default="{ record }">
              <a-button type="link" @click="openLinkEdit(record)">编辑</a-button>
              <a-button type="link" danger @click="removeLink(record)">删除</a-button>
            </template>
          </a-table-column>
        </a-table>
        <a-empty v-else description="当前还没有链接" />
      </template>
      <div v-else-if="visibleImages.length" class="photo-grid">
        <article v-for="item in visibleImages" :key="item.id" class="photo-card">
          <div class="photo-frame">
            <video
              v-if="isUnitGalleryVideoItem(item)"
              :src="assetUrl(item.url)"
              muted
              playsinline
              preload="metadata"
              controls
            />
            <img v-else-if="!isUnitGalleryDocumentItem(item)" :src="assetUrl(item.url)" :alt="item.name">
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
      v-model:open="linkUploadOpen"
      :title="linkEditingId ? '编辑链接' : '上传链接'"
      width="720px"
      :mask-closable="true"
      @cancel="closeLinkUpload"
    >
      <template #footer>
        <a-button type="primary" @click="closeLinkUpload">取消</a-button>
        <a-button type="primary" @click="submitLinkUpload">确定</a-button>
      </template>
      <div class="upload-form">
        <div class="form-row">
          <span class="form-label">楼盘详细地址</span>
          <a-input :value="addressText" disabled />
        </div>
        <div class="form-row">
          <span class="form-label required">素材类型</span>
          <a-radio-group v-model:value="linkMaterialType">
            <a-radio v-for="item in LINK_MATERIAL_TYPES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <div class="form-row">
          <span class="form-label">备注</span>
          <a-input
            v-model:value="linkRemark"
            placeholder="选填"
            allow-clear
            :maxlength="200"
            show-count
          />
        </div>
        <div class="form-row">
          <span class="form-label">风格</span>
          <a-select
            v-model:value="linkDesignStyle"
            placeholder="选填，与案例图库风格一致"
            show-search
            allow-clear
            :options="linkDesignStyleOptions"
            class="link-style-select"
          />
        </div>
        <div class="form-row">
          <span class="form-label required">上传链接</span>
          <a-input v-model:value="linkUrl" placeholder="https://example.com" allow-clear />
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="uploadOpen"
      title="上传素材"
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
          <span class="form-label required">素材类型</span>
          <a-radio-group v-model:value="materialType">
            <a-radio v-for="item in IMAGE_MATERIAL_TYPES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <div v-if="materialType !== '平面图'" class="form-row">
          <span class="form-label required">空间</span>
          <a-radio-group v-model:value="space" class="space-grid">
            <a-radio v-for="item in SPACES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <p v-else class="form-hint">平面图支持上传 CAD 图纸（.dwg / .dxf）或图片，无需选择空间；点击 CAD 卡片将下载原文件。</p>
        <div class="form-row">
          <span class="form-label required">
            上传<br><small>{{ materialType === '平面图' ? '(图/CAD)' : '(图/视频/文档)' }}</small>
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
  gap: 28px;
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

.link-table {
  background: var(--gray-0);
}

.link-url {
  color: var(--main-700);
  word-break: break-all;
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
