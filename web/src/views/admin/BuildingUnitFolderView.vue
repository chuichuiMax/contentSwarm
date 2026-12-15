<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { ArrowLeft, Check, Plus, X } from 'lucide-vue-next'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { userApi } from '@/apis/user_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { assetUrl } from '@/utils/assetUrl'
import { useUserStore } from '@/stores/user'
import ImageTapPreview from '@/components/shared/ImageTapPreview.vue'
import { useImageTapPreview } from '@/composables/useImageTapPreview'

const MATERIAL_TYPES = ['毛坯图', '效果图', '平面图']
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
  unit: { type: Object, default: null }
})
const emit = defineEmits(['back'])

const userStore = useUserStore()
const { previewOpen, previewSrc, previewAlt, openImagePreview } = useImageTapPreview()
const activeTab = ref('毛坯图')
const images = ref([])
const selectedIds = ref([])
const uploadOpen = ref(false)
const uploading = ref(false)
const sharing = ref(false)
const materialType = ref('毛坯图')
const space = ref('客厅')
const slots = ref([null, null])
const fileInput0 = ref(null)
const fileInput1 = ref(null)
const fileInputs = [fileInput0, fileInput1]

const addressText = computed(() => `${props.building.name || ''}${props.folder.name || ''}`)
const visibleImages = computed(() => images.value.filter((item) => item.materialType === activeTab.value))
const selectedCount = computed(() => selectedIds.value.length)
const selectedCrossTab = computed(() => {
  const picked = images.value.filter((item) => selectedIds.value.includes(item.id))
  const types = new Set(picked.map((item) => item.materialType))
  return types.size > 1
})

function loadImages() {
  images.value = adminPlatformStore.unitGalleryImagesForFolder(props.folder.id)
}

loadImages()

function displayName(fileName, room) {
  const base = String(fileName || '图片').replace(/\.[^.]+$/, '') || '图片'
  return `${base}-${room}`
}

function todayText() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}.${month}.${day}`
}

function revokeSlot(slot) {
  if (slot?.objectUrl) URL.revokeObjectURL(slot.objectUrl)
}

function resetSlots() {
  for (const slot of slots.value) revokeSlot(slot)
  slots.value = [null, null]
}

function openUpload() {
  materialType.value = activeTab.value
  space.value = '客厅'
  resetSlots()
  uploadOpen.value = true
}

function closeUpload() {
  uploadOpen.value = false
  resetSlots()
}

function pickFile(index) {
  if (slots.value[index] || uploading.value) return
  fileInputs[index].value?.click()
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

function onFileChange(event, index) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!file.type.startsWith('image/')) {
    message.warning('请上传图片')
    return
  }
  revokeSlot(slots.value[index])
  const next = [...slots.value]
  next[index] = { file, name: file.name, objectUrl: URL.createObjectURL(file) }
  slots.value = next
}

function clearSlot(index) {
  revokeSlot(slots.value[index])
  const next = [...slots.value]
  next[index] = null
  slots.value = next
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

function toShareSheet(item) {
  const url = shareImagePath(item.url)
  if (!url.startsWith('/public/')) return null
  const materialType = item.materialType || activeTab.value
  return { title: item.name || '图片', url, material_type: materialType }
}

function buildSheetGroups(picked) {
  return MATERIAL_TYPES.map((label) => ({
    label,
    sheets: picked
      .filter((item) => item.materialType === label)
      .map(toShareSheet)
      .filter(Boolean)
  })).filter((group) => group.sheets.length)
}

async function shareSelected() {
  const picked = images.value.filter((item) => selectedIds.value.includes(item.id))
  if (!picked.length) {
    message.warning('请选择要分享的图片（可切换毛坯图/效果图/平面图多选）')
    return
  }
  const sheetGroups = buildSheetGroups(picked)
  const sheets = sheetGroups.flatMap((group) => group.sheets)
  if (!sheets.length) {
    message.error('所选图片地址无效，无法生成分享链接')
    return
  }
  sharing.value = true
  try {
    const area = props.folder?.area ? `${props.folder.area}㎡` : ''
    const layout = props.unit?.title || props.folder?.remark || ''
    const buildingName = props.building?.name || ''
    const title = buildingName && area ? `${buildingName}建面${props.folder.area}㎡` : buildingName || props.folder?.name || '户型图库'
    const heroCaption = [layout, picked[0]?.name].filter(Boolean).join(' · ')
    const saved = await encyclopediaApi.createShare({
      title,
      parts: [],
      sheets,
      sheet_groups: sheetGroups,
      unit_gallery: {
        building_name: buildingName,
        folder_name: props.folder?.name || '',
        area,
        layout,
        hero_caption: heroCaption
      },
      hide_brand: true
    })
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

async function submitUpload() {
  const picked = slots.value.filter(Boolean)
  if (!picked.length) {
    message.warning('请上传图片')
    return
  }
  uploading.value = true
  try {
    const created = []
    for (const slot of picked) {
      const file = await prepareUploadFile(slot.file)
      const data = await userApi.uploadImage(file)
      const url = data?.image_url || data?.url
      if (!url) throw new Error('上传失败')
      created.push({
        id: `ugi-${Date.now()}-${created.length}`,
        folderId: props.folder.id,
        buildingId: props.building.id,
        materialType: materialType.value,
        space: space.value,
        name: displayName(slot.name, space.value),
        url,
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
    activeTab.value = materialType.value
    loadImages()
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
          <a-button type="link" class="crumb-link" @click="emit('back')">楼盘管理-户型-{{ activeTab }}</a-button>
        </a-breadcrumb-item>
        <a-breadcrumb-item>{{ folder.name }}</a-breadcrumb-item>
      </a-breadcrumb>
      <div class="folder-toolbar">
        <a-button type="link" class="back-link" @click="emit('back')">
          <ArrowLeft :size="16" />返回图库
        </a-button>
        <div class="folder-tabs">
          <button
            v-for="tab in MATERIAL_TYPES"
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
          <a-button type="primary" @click="openUpload">上传图片</a-button>
          <a-button :loading="sharing" @click="shareSelected">
            分享<span v-if="selectedCount" class="share-count">（{{ selectedCount }}）</span>
          </a-button>
        </div>
      </div>
    </div>

    <div class="page-body">
      <p v-if="selectedCount" class="selection-hint">
        已选 {{ selectedCount }} 张<span v-if="selectedCrossTab">，含多种素材类型</span>；可切换上方 Tab 继续勾选后一并分享
      </p>
      <div v-if="visibleImages.length" class="photo-grid">
        <article v-for="item in visibleImages" :key="item.id" class="photo-card">
          <div class="photo-frame">
            <img
              :src="assetUrl(item.url)"
              :alt="item.name"
              class="previewable"
              @click="openImagePreview(assetUrl(item.url), item.name)"
            >
            <button
              type="button"
              class="photo-check"
              :class="{ on: selectedIds.includes(item.id) }"
              :aria-label="selectedIds.includes(item.id) ? '取消选择' : '选择图片'"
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
        </article>
      </div>
      <a-empty v-else description="当前分类还没有图片" />
    </div>

    <a-modal
      v-model:open="uploadOpen"
      title="上传图片"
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
            <a-radio v-for="item in MATERIAL_TYPES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <div class="form-row">
          <span class="form-label required">空间</span>
          <a-radio-group v-model:value="space" class="space-grid">
            <a-radio v-for="item in SPACES" :key="item" :value="item">{{ item }}</a-radio>
          </a-radio-group>
        </div>
        <div class="form-row">
          <span class="form-label required">上传<br><small>(图片/视频)</small></span>
          <div class="upload-slots">
            <button
              v-for="index in 2"
              :key="index"
              type="button"
              class="upload-slot"
              :class="{ filled: slots[index - 1] }"
              @click="pickFile(index - 1)"
            >
              <template v-if="slots[index - 1]">
                <img :src="slots[index - 1].objectUrl" alt="">
                <span class="slot-remove" @click.stop="clearSlot(index - 1)">
                  <X :size="14" />
                </span>
              </template>
              <Plus v-else :size="22" class="slot-plus" />
            </button>
            <input
              ref="fileInput0"
              type="file"
              accept="image/*"
              class="hidden-input"
              @change="onFileChange($event, 0)"
            >
            <input
              ref="fileInput1"
              type="file"
              accept="image/*"
              class="hidden-input"
              @change="onFileChange($event, 1)"
            >
          </div>
        </div>
      </div>
    </a-modal>

    <ImageTapPreview v-model:open="previewOpen" :src="previewSrc" :alt="previewAlt" />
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

.selection-hint {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--main-50);
  color: var(--gray-700);
  font-size: 13px;
  line-height: 1.5;
}

.share-count {
  margin-left: 2px;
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
}

.photo-frame {
  position: relative;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border-radius: 2px;
  background: var(--gray-50);

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;

    &.previewable {
      cursor: zoom-in;
    }
  }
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

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  &.filled {
    border-style: solid;
    cursor: default;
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
</style>
