<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Check, Folder, FolderPlus, Link2, Search, Trash2, Upload, X } from 'lucide-vue-next'
import PageHeader from '@/components/shared/PageHeader.vue'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { assetUrl } from '@/utils/assetUrl'
import { resolveFileIconUrl } from '@/utils/file_icon'
import { documentEmbedPreviewSrc, usesOfficeOnlinePreview } from '@/utils/officeDocumentPreview'
import EncyclopediaOutlineView from '@/views/admin/EncyclopediaOutlineView.vue'

const FILE_TYPE_OPTIONS = [
  { value: 'gallery', label: '图库' },
  { value: 'word', label: 'Word 文档' },
  { value: 'pdf', label: 'PDF 文档' },
  { value: 'ppt', label: 'PPT 演示' },
  { value: 'image', label: '图片' },
  { value: 'video', label: '视频' }
]
const GALLERY_FILE_NAME = /\.(png|jpe?g|webp|mp4|mov|webm|pdf|xls|xlsx|docx?|pptx?|dwg|dxf)$/i
const MAX_IMAGE_BYTES = 100 * 1024 * 1024
const MAX_VIDEO_BYTES = 80 * 1024 * 1024
const MAX_DOC_BYTES = 300 * 1024 * 1024
const MAX_GALLERY_ITEMS = 50
const GALLERY_INPUT_ACCEPT =
  '.png,.jpg,.jpeg,.webp,.mp4,.mov,.webm,.pdf,.xls,.xlsx,.doc,.docx,.ppt,.pptx,.dwg,.dxf,image/png,image/jpeg,image/webp,video/mp4,video/quicktime,video/webm,application/pdf,application/vnd.ms-powerpoint,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/acad,application/x-dwg,application/dxf'

const GALLERY_KIND_LABELS = {
  image: '图片',
  video: '视频',
  pdf: 'PDF',
  word: 'Word',
  excel: 'Excel',
  ppt: 'PPT',
  cad: 'CAD',
  link: '链接'
}

const GALLERY_DOC_ICON_STUB = {
  pdf: 'a.pdf',
  word: 'a.docx',
  excel: 'a.xlsx',
  ppt: 'a.pptx',
  cad: 'a.dwg'
}

const fileKeyword = ref('')
const wikiFiles = ref([])
const galleryOpen = ref(false)
const galleryName = ref('')
const galleryDescription = ref('')
const gallerySaving = ref(false)
const imageUploadOpen = ref(false)
const uploadGalleryId = ref('')
const selectedImages = ref([])
const uploadingImages = ref(false)
const uploadDragging = ref(false)
const imageInputRef = ref(null)
const linkUrl = ref('')
const linkName = ref('')
const linkSaving = ref(false)
const previewImage = ref(null)
const previewScale = ref(1)
const previewOffset = ref({ x: 0, y: 0 })
const previewDragging = ref(false)
const previewDragOrigin = ref(null)
const selectedImageUrls = ref([])
const sharingImages = ref(false)
const openedFileId = ref(null)
const PREVIEW_SCALE_MIN = 0.5
const PREVIEW_SCALE_MAX = 4
const PREVIEW_SCALE_STEP = 0.12

const previewTransformStyle = computed(() => ({
  transform: `translate(${previewOffset.value.x}px, ${previewOffset.value.y}px) scale(${previewScale.value})`,
  transition: previewDragging.value ? 'none' : 'transform 0.08s linear',
  cursor: previewDragging.value ? 'grabbing' : 'grab'
}))

const filteredFiles = computed(() => {
  const q = fileKeyword.value.trim().toLowerCase()
  if (!q) return wikiFiles.value
  return wikiFiles.value.filter((f) => f.name.toLowerCase().includes(q))
})

const galleryCards = computed(() =>
  filteredFiles.value.map((file) => ({
    file,
    ...galleryCardMeta(file)
  }))
)

const galleryImages = computed(() => galleryImageList(openedFile.value))
const galleryChoices = computed(() =>
  wikiFiles.value
    .filter((item) => item.type === 'gallery')
    .map((item) => ({
      value: item.id,
      label: `${item.name} — ${item.outline?.description || '未填写说明'}`
    }))
)
const selectedImageBytes = computed(() => selectedImages.value.reduce((sum, file) => sum + file.size, 0))
const openedFile = computed(() => wikiFiles.value.find((row) => row.id === openedFileId.value) || null)

function normalizeEncyclopediaFile(file) {
  if (!file || typeof file !== 'object') return file
  const type = file.type || file.file_type || 'word'
  return { ...file, type }
}

async function loadFiles() {
  try {
    const data = await encyclopediaApi.listFiles()
    wikiFiles.value = (Array.isArray(data?.files) ? data.files : []).map(normalizeEncyclopediaFile)
  } catch (err) {
    message.error(err?.message || '加载百科文件失败')
    wikiFiles.value = []
  }
}

function fileTypeLabel(type) {
  return FILE_TYPE_OPTIONS.find((o) => o.value === type)?.label || type || '文件'
}

function galleryImageList(file) {
  const images = file?.outline?.images
  return Array.isArray(images) ? images : []
}

function galleryItemKind(item) {
  const kind = item?.kind || 'image'
  return GALLERY_KIND_LABELS[kind] ? kind : 'image'
}

function galleryItemLabel(item) {
  return GALLERY_KIND_LABELS[galleryItemKind(item)] || '文件'
}

function isGalleryDocumentKind(kind) {
  return kind === 'pdf' || kind === 'word' || kind === 'excel' || kind === 'ppt'
}

function isGalleryFileIconKind(kind) {
  return isGalleryDocumentKind(kind) || kind === 'cad'
}

function galleryDocumentPreviewSrc(item) {
  if (!item?.url) return ''
  return documentEmbedPreviewSrc(item.url, galleryItemKind(item))
}

function galleryDocumentIconUrl(item) {
  const kind = galleryItemKind(item)
  const stub = GALLERY_DOC_ICON_STUB[kind]
  return resolveFileIconUrl(stub || 'file.pdf')
}

function galleryCoverUrl(file) {
  const images = galleryImageList(file)
  const first = images.find((image) => image?.url && galleryItemKind(image) === 'image')
  return first?.url ? assetUrl(first.url) : ''
}

function galleryCardMeta(file) {
  if (file.type === 'gallery') {
    const count = galleryImageList(file).length
    return {
      cover: galleryCoverUrl(file),
      badge: `${count} 项`,
      description: file.outline?.description || '暂未填写图库说明'
    }
  }
  return {
    cover: '',
    badge: file.outline ? '已识别' : fileTypeLabel(file.type),
    description: `${fileTypeLabel(file.type)} · ${file.uploader || '未知上传者'}`
  }
}

function replaceFile(file) {
  const normalized = normalizeEncyclopediaFile(file)
  const index = wikiFiles.value.findIndex((item) => item.id === normalized.id)
  if (index >= 0) wikiFiles.value.splice(index, 1, normalized)
  else wikiFiles.value.unshift(normalized)
}

function openCreateGallery() {
  galleryName.value = ''
  galleryDescription.value = ''
  galleryOpen.value = true
}

async function saveGallery() {
  const name = galleryName.value.trim()
  if (!name) {
    message.warning('请输入图库名称')
    return Promise.reject(new Error('name'))
  }
  gallerySaving.value = true
  try {
    const saved = await encyclopediaApi.createGallery(name, galleryDescription.value.trim())
    if (saved?.file) {
      replaceFile(saved.file)
      openedFileId.value = saved.file.id
    } else {
      await loadFiles()
    }
    message.success('图库已创建')
  } catch (err) {
    message.error(err?.message || '创建图库失败')
    return Promise.reject(err)
  } finally {
    gallerySaving.value = false
  }
}

function openImageUpload() {
  uploadGalleryId.value = openedFile.value?.id || ''
  selectedImages.value = []
  linkUrl.value = ''
  linkName.value = ''
  uploadDragging.value = false
  imageUploadOpen.value = true
}

function maxBytesForGalleryFile(file) {
  const name = (file?.name || '').toLowerCase()
  if (/\.(mp4|mov|webm)$/.test(name)) return MAX_VIDEO_BYTES
  if (/\.(png|jpe?g|webp)$/.test(name)) return MAX_IMAGE_BYTES
  return MAX_DOC_BYTES
}

function isAllowedGalleryFile(file) {
  const name = file?.name || ''
  const type = file?.type || ''
  if (GALLERY_FILE_NAME.test(name)) return true
  return /^(image\/(png|jpeg|webp)|video\/(mp4|quicktime|webm)|application\/pdf|application\/(acad|x-dwg|dxf)|application\/.*(word|excel|spreadsheet|powerpoint|presentation))/i.test(
    type
  )
}

function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function rememberImages(files) {
  const target = wikiFiles.value.find((item) => item.id === uploadGalleryId.value)
  const room = MAX_GALLERY_ITEMS - galleryImageList(target).length - selectedImages.value.length
  if (room <= 0) {
    message.warning(`一个图库最多 ${MAX_GALLERY_ITEMS} 项素材`)
    return
  }
  const incoming = Array.from(files || [])
  const accepted = []
  let skippedType = false
  let skippedSize = false
  for (const file of incoming) {
    if (!isAllowedGalleryFile(file)) {
      skippedType = true
      continue
    }
    const limit = maxBytesForGalleryFile(file)
    if (file.size > limit) {
      skippedSize = true
      continue
    }
    accepted.push(file)
    if (accepted.length >= room) break
  }
  if (skippedSize) message.warning('部分文件超过大小限制（图片 100MB、视频 80MB、文档 300MB）')
  if (!accepted.length) {
    if (skippedType) message.warning('支持图片、视频、PDF、Excel、Word、PPT、CAD（dwg/dxf）')
    return
  }
  if (
    accepted.length <
    incoming.filter((file) => isAllowedGalleryFile(file) && file.size <= maxBytesForGalleryFile(file)).length
  ) {
    message.warning(`一个图库最多 ${MAX_GALLERY_ITEMS} 项，已保留可上传的部分`)
  }
  selectedImages.value = [...selectedImages.value, ...accepted]
}

function onImagePicked(event) {
  rememberImages(event.target.files)
  event.target.value = ''
}

function chooseImages() {
  imageInputRef.value?.click()
}

function readFileEntry(entry) {
  return new Promise((resolve) => {
    if (entry.isFile) {
      entry.file((file) => resolve(file ? [file] : []), () => resolve([]))
      return
    }
    if (!entry.isDirectory) {
      resolve([])
      return
    }
    const reader = entry.createReader()
    const collected = []
    const readBatch = () => {
      reader.readEntries((batch) => {
        if (!batch.length) {
          Promise.all(collected.map(readFileEntry)).then((groups) => resolve(groups.flat()))
          return
        }
        collected.push(...batch)
        readBatch()
      }, () => resolve([]))
    }
    readBatch()
  })
}

async function onImageDrop(event) {
  uploadDragging.value = false
  const items = [...(event.dataTransfer?.items || [])]
  const entries = items.map((item) => item.webkitGetAsEntry?.()).filter(Boolean)
  const files = entries.length
    ? (await Promise.all(entries.map(readFileEntry))).flat()
    : [...(event.dataTransfer?.files || [])]
  rememberImages(files)
}

function removeSelectedImage(index) {
  selectedImages.value = selectedImages.value.filter((_, itemIndex) => itemIndex !== index)
}

async function submitImages() {
  if (!uploadGalleryId.value) {
    message.warning('请选择图库')
    return Promise.reject(new Error('gallery'))
  }
  if (!selectedImages.value.length) {
    message.warning('请选择文件')
    return Promise.reject(new Error('files'))
  }
  uploadingImages.value = true
  try {
    const saved = await encyclopediaApi.uploadGalleryImages(uploadGalleryId.value, selectedImages.value)
    if (saved?.file) replaceFile(saved.file)
    else await loadFiles()
    selectedImages.value = []
    message.success('素材已上传')
  } catch (err) {
    message.error(err?.message || '上传失败')
    return Promise.reject(err)
  } finally {
    uploadingImages.value = false
  }
}

async function submitGalleryLink() {
  if (!uploadGalleryId.value) {
    message.warning('请选择图库')
    return Promise.reject(new Error('gallery'))
  }
  const url = linkUrl.value.trim()
  if (!url) {
    message.warning('请输入链接地址')
    return Promise.reject(new Error('url'))
  }
  linkSaving.value = true
  try {
    const saved = await encyclopediaApi.addGalleryLink(uploadGalleryId.value, {
      url,
      name: linkName.value.trim()
    })
    if (saved?.file) replaceFile(saved.file)
    else await loadFiles()
    linkUrl.value = ''
    linkName.value = ''
    message.success('链接已添加')
  } catch (err) {
    message.error(err?.message || '添加链接失败')
    return Promise.reject(err)
  } finally {
    linkSaving.value = false
  }
}

function openGalleryItem(item) {
  previewImage.value = item
}

function openGalleryItemExternal(item) {
  const href = assetUrl(item?.url)
  if (href) window.open(href, '_blank', 'noopener,noreferrer')
}

function imageSelected(url) {
  return selectedImageUrls.value.includes(url)
}

function toggleImageSelect(url) {
  selectedImageUrls.value = imageSelected(url)
    ? selectedImageUrls.value.filter((item) => item !== url)
    : [...selectedImageUrls.value, url]
}

async function copyShareUrl(url) {
  try {
    await copyTextToClipboard(url)
    message.success('链接已复制')
  } catch {
    message.warning('复制失败，请手动选择链接')
  }
}

async function deleteGalleryImageRecord(image) {
  if (!openedFile.value?.id || !image?.url) return
  const saved = await encyclopediaApi.deleteGalleryImage(openedFile.value.id, image.url)
  if (saved?.file) replaceFile(saved.file)
  else await loadFiles()
  selectedImageUrls.value = selectedImageUrls.value.filter((url) => url !== image.url)
  if (previewImage.value?.url === image.url) closePreview()
}

function removeGalleryImage(image) {
  Modal.confirm({
    title: '删除素材',
    content: `确认删除「${image.name || galleryItemLabel(image)}」？`,
    okType: 'danger',
    onOk: async () => {
      await deleteGalleryImageRecord(image)
      message.success('已删除')
    }
  })
}

function removeSelectedGalleryImages() {
  const picked = galleryImages.value.filter((img) => imageSelected(img.url))
  if (!picked.length) {
    message.warning('请先勾选要删除的素材')
    return
  }
  Modal.confirm({
    title: '删除所选素材',
    content: `确认删除选中的 ${picked.length} 项？`,
    okType: 'danger',
    onOk: async () => {
      for (const image of picked) {
        await deleteGalleryImageRecord(image)
      }
      message.success(`已删除 ${picked.length} 项`)
    }
  })
}

const SHAREABLE_GALLERY_KINDS = new Set(['image', 'video', 'pdf'])

async function shareGalleryImages() {
  const sheets = galleryImages.value
    .filter((image) => image.url && imageSelected(image.url) && SHAREABLE_GALLERY_KINDS.has(galleryItemKind(image)))
    .map((image) => ({
      title: image.name || galleryItemLabel(image),
      url: String(image.url).split('?')[0],
      kind: galleryItemKind(image)
    }))
  if (!sheets.length) {
    message.warning('请选择要分享的图片、视频或 PDF')
    return
  }
  sharingImages.value = true
  try {
    const saved = await encyclopediaApi.createShare({
      title: openedFile.value?.name || '鸿扬百科',
      parts: [],
      sheets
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
    sharingImages.value = false
  }
}

function openFile(row) {
  openedFileId.value = row.id
}

watch(openedFileId, () => {
  selectedImageUrls.value = []
})

function resetPreviewView() {
  previewScale.value = 1
  previewOffset.value = { x: 0, y: 0 }
  previewDragging.value = false
  previewDragOrigin.value = null
}

watch(previewImage, () => {
  resetPreviewView()
})

function closePreview() {
  previewImage.value = null
  resetPreviewView()
}

function onPreviewWheel(event) {
  event.preventDefault()
  const delta = event.deltaY > 0 ? -PREVIEW_SCALE_STEP : PREVIEW_SCALE_STEP
  previewScale.value = Math.min(
    PREVIEW_SCALE_MAX,
    Math.max(PREVIEW_SCALE_MIN, Number((previewScale.value + delta).toFixed(2)))
  )
}

function onPreviewPointerDown(event) {
  if (event.button !== 0) return
  previewDragging.value = true
  previewDragOrigin.value = {
    x: event.clientX,
    y: event.clientY,
    ox: previewOffset.value.x,
    oy: previewOffset.value.y
  }
  event.currentTarget.setPointerCapture?.(event.pointerId)
}

function onPreviewPointerMove(event) {
  if (!previewDragging.value || !previewDragOrigin.value) return
  previewOffset.value = {
    x: previewDragOrigin.value.ox + (event.clientX - previewDragOrigin.value.x),
    y: previewDragOrigin.value.oy + (event.clientY - previewDragOrigin.value.y)
  }
}

function onPreviewPointerUp(event) {
  if (!previewDragging.value) return
  previewDragging.value = false
  previewDragOrigin.value = null
  event.currentTarget.releasePointerCapture?.(event.pointerId)
}

function removeFile(row) {
  Modal.confirm({
    title: row.type === 'gallery' ? '删除图库' : '删除文件',
    content: `确认删除「${row.name}」？`,
    okType: 'danger',
    onOk: async () => {
      await encyclopediaApi.deleteFile(row.id)
      wikiFiles.value = wikiFiles.value.filter((item) => item.id !== row.id)
      if (openedFileId.value === row.id) openedFileId.value = null
      message.success('已删除')
    }
  })
}

onMounted(loadFiles)
</script>

<template>
  <div class="encyclopedia-shell">
  <EncyclopediaOutlineView v-if="openedFile && openedFile.type !== 'gallery'" :file="openedFile" @back="openedFileId = null" />
  <div v-else-if="openedFile" class="admin-platform-page">
    <PageHeader :title="openedFile.name" show-border>
      <template #actions>
        <a-button @click="openedFileId = null">返回</a-button>
        <a-button class="lucide-icon-btn" @click="openImageUpload">
          <Upload :size="15" />上传素材
        </a-button>
        <a-button
          v-if="selectedImageUrls.length"
          danger
          @click="removeSelectedGalleryImages"
        >
          删除所选
        </a-button>
        <a-button type="primary" :loading="sharingImages" @click="shareGalleryImages">分享</a-button>
      </template>
    </PageHeader>
    <div class="page-body">
      <p v-if="openedFile.outline?.description" class="gallery-desc">{{ openedFile.outline.description }}</p>
      <div v-if="galleryImages.length" class="image-grid">
        <div
          v-for="image in galleryImages"
          :key="image.url"
          class="image-card"
          :class="{ selected: imageSelected(image.url), 'is-file': galleryItemKind(image) !== 'image' }"
          @click="openGalleryItem(image)"
        >
          <img v-if="galleryItemKind(image) === 'image'" :src="assetUrl(image.url)" :alt="image.name">
          <video
            v-else-if="galleryItemKind(image) === 'video'"
            :src="assetUrl(image.url)"
            muted
            preload="metadata"
            class="gallery-thumb-video"
          />
          <div v-else class="gallery-file-thumb">
            <img
              v-if="isGalleryFileIconKind(galleryItemKind(image))"
              class="gallery-doc-icon"
              :src="galleryDocumentIconUrl(image)"
              :alt="galleryItemLabel(image)"
            >
            <Link2 v-else-if="galleryItemKind(image) === 'link'" :size="36" />
            <span>{{ galleryItemLabel(image) }}</span>
          </div>
          <div class="image-card-meta">
            <span class="image-name" :title="image.name">{{ image.name }}</span>
            <button
              v-if="galleryItemKind(image) !== 'image'"
              type="button"
              class="image-del-link"
              @click.stop="openGalleryItemExternal(image)"
            >
              打开
            </button>
            <button type="button" class="image-del-link" @click.stop="removeGalleryImage(image)">
              删除
            </button>
          </div>
          <button
            type="button"
            class="image-check"
            :class="{ on: imageSelected(image.url) }"
            :aria-label="imageSelected(image.url) ? '取消选择图片' : '选择图片'"
            @click.stop="toggleImageSelect(image.url)"
          >
            <Check v-if="imageSelected(image.url)" :size="12" />
          </button>
          <button
            type="button"
            class="image-delete"
            aria-label="删除图片"
            title="删除"
            @click.stop="removeGalleryImage(image)"
          >
            <Trash2 :size="12" />
          </button>
        </div>
      </div>
      <a-empty v-else description="图库还没有素材">
        <a-button type="primary" class="lucide-icon-btn" @click="openImageUpload">
          <Upload :size="15" />上传素材
        </a-button>
      </a-empty>
    </div>
  </div>
  <div v-else class="admin-platform-page">
    <PageHeader title="鸿扬百科" show-border>
      <template #actions>
        <a-button type="primary" class="lucide-icon-btn" @click="openCreateGallery">
          <FolderPlus :size="15" />新建图库
        </a-button>
      </template>
    </PageHeader>

    <div class="page-body">
      <div class="wiki-files">
        <div class="wiki-files-toolbar">
          <a-input v-model:value="fileKeyword" allow-clear placeholder="搜索图库名称" class="search">
            <template #prefix><Search :size="16" /></template>
          </a-input>
          <span class="stat">共 {{ galleryCards.length }} 项</span>
        </div>
        <div v-if="galleryCards.length" class="gallery-grid">
          <article v-for="card in galleryCards" :key="card.file.id" class="gallery-card">
            <button type="button" class="gallery-open" @click="openFile(card.file)">
              <span class="gallery-cover">
                <img v-if="card.cover" :src="card.cover" alt="">
                <span v-else class="folder-art">
                  <Folder v-if="card.file.type === 'gallery'" :size="44" />
                  <FileText v-else :size="44" />
                  <i></i>
                </span>
                <em>{{ card.badge }}</em>
              </span>
              <span class="gallery-copy">
                <strong :title="card.file.name">{{ card.file.name }}</strong>
                <small>{{ card.description }}</small>
              </span>
            </button>
            <div class="gallery-actions">
              <button
                type="button"
                class="danger"
                :aria-label="`删除 ${card.file.name}`"
                title="删除"
                @click="removeFile(card.file)"
              >
                <Trash2 :size="15" />
              </button>
            </div>
          </article>
        </div>
        <a-empty v-else :description="wikiFiles.length ? '没有匹配的图库' : '还没有图库'">
          <a-button v-if="!wikiFiles.length" type="primary" class="lucide-icon-btn" @click="openCreateGallery">
            <FolderPlus :size="15" />新建第一个图库
          </a-button>
        </a-empty>
      </div>
    </div>

    <a-modal
      v-model:open="galleryOpen"
      title="新建图库"
      ok-text="保存"
      cancel-text="取消"
      :confirm-loading="gallerySaving"
      @ok="saveGallery"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label required">图库名称</span>
          <a-input v-model:value="galleryName" maxlength="80" placeholder="例如：春季新品素材" />
        </label>
        <label class="upload-field">
          <span class="upload-label">说明</span>
          <a-textarea
            v-model:value="galleryDescription"
            :rows="4"
            maxlength="255"
            show-count
            placeholder="说明图库收纳的图片范围，方便团队快速判断"
          />
        </label>
      </div>
    </a-modal>
  </div>
  <a-modal
    v-model:open="imageUploadOpen"
    title="上传素材"
    ok-text="开始上传"
    cancel-text="取消"
    :confirm-loading="uploadingImages"
    @ok="submitImages"
  >
    <div class="upload-form">
      <input
        ref="imageInputRef"
        type="file"
        multiple
        :accept="GALLERY_INPUT_ACCEPT"
        class="hidden-input"
        @change="onImagePicked"
      >
      <div
        class="upload-drop"
        :class="{ dragging: uploadDragging }"
        role="button"
        tabindex="0"
        @click="chooseImages"
        @keydown.enter.prevent="chooseImages"
        @dragenter.prevent="uploadDragging = true"
        @dragover.prevent="uploadDragging = true"
        @dragleave="uploadDragging = false"
        @drop.prevent="onImageDrop"
      >
        <Upload :size="22" />
        <span>{{ selectedImages.length ? `已选择 ${selectedImages.length} 个文件，共 ${formatSize(selectedImageBytes)}` : '点击或拖拽上传文件' }}</span>
        <small>图片 / 视频 / PDF / Excel / Word / PPT / CAD；图片≤100MB、视频≤80MB、文档与 CAD≤300MB；每库最多 50 项</small>
        <button type="button" class="upload-folder-action" @click.stop="chooseImages">
          <Upload :size="14" />选择文件
        </button>
      </div>
      <ul v-if="selectedImages.length" class="upload-file-list">
        <li v-for="(file, index) in selectedImages" :key="`${file.name}:${file.size}:${index}`">
          <span :title="file.name">{{ file.name }}</span>
          <small>{{ formatSize(file.size) }}</small>
          <button type="button" title="移除" @click="removeSelectedImage(index)"><X :size="14" /></button>
        </li>
      </ul>
      <label class="upload-field">
        <span class="upload-label required">图库</span>
        <a-select v-model:value="uploadGalleryId" :options="galleryChoices" placeholder="请选择图库" class="full-width" />
      </label>
      <h4 class="upload-section-title">添加链接</h4>
      <label class="upload-field">
        <span class="upload-label required">链接地址</span>
        <a-input v-model:value="linkUrl" placeholder="https://..." />
      </label>
      <label class="upload-field">
        <span class="upload-label">显示名称</span>
        <a-input v-model:value="linkName" maxlength="80" placeholder="可选，不填则用链接前缀" />
      </label>
      <a-button type="dashed" block :loading="linkSaving" @click="submitGalleryLink">保存链接到当前图库</a-button>
    </div>
  </a-modal>
  <a-modal
    :open="Boolean(previewImage)"
    :title="previewImage?.name"
    :footer="null"
    width="min(960px, 94vw)"
    destroy-on-close
    @cancel="closePreview"
  >
    <div v-if="previewImage && galleryItemKind(previewImage) === 'image'" class="preview-stage" @wheel.prevent="onPreviewWheel">
      <div
        class="preview-viewport"
        :class="{ dragging: previewDragging }"
        @pointerdown="onPreviewPointerDown"
        @pointermove="onPreviewPointerMove"
        @pointerup="onPreviewPointerUp"
        @pointercancel="onPreviewPointerUp"
      >
        <img
          class="large-preview"
          :src="assetUrl(previewImage.url)"
          :alt="previewImage.name"
          draggable="false"
          :style="previewTransformStyle"
        >
      </div>
      <p class="preview-hint">滚轮缩放 · 拖动平移 · 当前 {{ Math.round(previewScale * 100) }}%</p>
    </div>
    <video
      v-else-if="previewImage && galleryItemKind(previewImage) === 'video'"
      class="gallery-preview-video"
      :src="assetUrl(previewImage.url)"
      controls
      playsinline
    />
    <iframe
      v-else-if="previewImage && galleryItemKind(previewImage) === 'pdf'"
      class="gallery-preview-iframe"
      :src="galleryDocumentPreviewSrc(previewImage)"
      title="PDF 预览"
    />
    <template v-else-if="previewImage && isGalleryDocumentKind(galleryItemKind(previewImage))">
      <p v-if="usesOfficeOnlinePreview(galleryItemKind(previewImage))" class="gallery-preview-hint">
        Office 在线预览；超大 PPT 可能无法加载，请用卡片「打开」下载后本地查看。
      </p>
      <iframe
        class="gallery-preview-iframe"
        :src="galleryDocumentPreviewSrc(previewImage)"
        :title="previewImage.name || '文档预览'"
      />
    </template>
    <div v-else-if="previewImage" class="gallery-preview-fallback">
      <p>{{ galleryItemLabel(previewImage) }} · 暂不支持内嵌预览</p>
      <a-button type="primary" @click="openGalleryItemExternal(previewImage)">在新窗口打开</a-button>
    </div>
  </a-modal>
  </div>
</template>

<style scoped lang="less">
.encyclopedia-shell {
  width: 100%;
  min-width: 0;
  min-height: 100%;
}

.admin-platform-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  min-width: 0;
  min-height: 100%;
  background: var(--gray-0);
}

.page-body {
  padding: 16px var(--page-padding) 40px;
}

.wiki-files-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;

  .search {
    width: min(320px, 100%);
  }
}

.stat {
  margin-left: auto;
  color: var(--gray-500);
  font-size: 13px;
}

.gallery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 18px;
}

.gallery-card {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--gray-150);
  border-radius: 14px;
  background: var(--gray-0);
  transition: transform .18s, box-shadow .18s, border-color .18s;

  &:hover {
    transform: translateY(-2px);
    border-color: var(--color-primary);
    box-shadow: 0 8px 24px rgb(20 35 70 / 10%);
  }
}

.gallery-open {
  display: block;
  width: 100%;
  padding: 0;
  text-align: left;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.gallery-cover {
  position: relative;
  display: grid;
  place-items: center;
  width: 100%;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  background: radial-gradient(circle at 25% 20%, var(--main-20), transparent 48%), linear-gradient(145deg, var(--gray-25), var(--gray-100));
  color: var(--color-primary);

  &::after {
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, transparent 60%, rgb(15 25 45 / 10%));
    content: '';
    pointer-events: none;
  }

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: top center;
    transition: transform .25s;
  }

  em {
    position: absolute;
    z-index: 1;
    right: 12px;
    bottom: 12px;
    padding: 4px 9px;
    border-radius: 14px;
    background: rgb(15 25 45 / 66%);
    color: white;
    font-size: 12px;
    font-style: normal;
    backdrop-filter: blur(4px);
  }
}

.gallery-card:hover .gallery-cover img {
  transform: scale(1.035);
}

.folder-art {
  position: relative;
  display: grid;
  place-items: center;
  width: 84px;
  height: 72px;
  border-radius: 20px;
  background: var(--gray-0);
  box-shadow: 0 12px 28px rgb(30 55 95 / 12%);

  i {
    position: absolute;
    right: 13px;
    bottom: 12px;
    width: 22px;
    height: 5px;
    border-radius: 3px;
    background: var(--main-100);
  }
}

.gallery-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 78px;
  padding: 11px 76px 11px 14px;

  strong {
    overflow: hidden;
    font-size: 16px;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--color-text);
  }

  small {
    overflow: hidden;
    color: var(--color-text-secondary);
    line-height: 1.45;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.gallery-actions {
  position: absolute;
  right: 10px;
  bottom: 10px;
  display: flex;
  gap: 3px;

  button {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border: 0;
    border-radius: 7px;
    background: var(--gray-25);
    color: var(--color-text-secondary);
    cursor: pointer;

    &:hover {
      background: var(--main-20);
      color: var(--color-primary);
    }

    &.danger:hover {
      color: var(--color-error-700);
    }
  }
}

.gallery-desc {
  margin: 0 0 16px;
  color: var(--gray-600);
  line-height: 1.7;
}

.image-grid {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 16px;
}

.image-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  border: 1px solid var(--gray-150);
  border-radius: 10px;
  background: var(--gray-0);
  overflow: hidden;
  cursor: pointer;
  text-align: left;

  &.selected {
    border-color: var(--main-color);
  }

  img,
  .gallery-thumb-video {
    width: 100%;
    aspect-ratio: 3 / 4;
    height: auto;
    object-fit: cover;
    object-position: top center;
    background: var(--gray-50);
  }

  &.is-file .gallery-file-thumb {
    aspect-ratio: 3 / 4;
    height: auto;
    min-height: 200px;
  }
}

.gallery-file-thumb {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  aspect-ratio: 3 / 4;
  min-height: 200px;
  padding: 12px;
  color: var(--gray-600);
  background: var(--gray-50);
  font-size: 13px;
}

.gallery-doc-icon {
  width: 48px;
  height: 48px;
  object-fit: contain;
}

.upload-section-title {
  margin: 8px 0 0;
  color: var(--gray-800);
  font-size: 14px;
  font-weight: 600;
}

.gallery-preview-video,
.gallery-preview-iframe {
  width: 100%;
  max-height: min(72vh, 760px);
  border: none;
  border-radius: 8px;
  background: var(--gray-25);
}

.gallery-preview-iframe {
  min-height: min(72vh, 760px);
}

.gallery-preview-fallback {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 32px 16px;
  color: var(--gray-600);
}

.image-card-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px 10px;
}

.image-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--gray-900);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.image-del-link {
  flex-shrink: 0;
  padding: 0;
  border: none;
  background: none;
  color: var(--color-error-600);
  font-size: 13px;
  cursor: pointer;

  &:hover {
    color: var(--color-error-700);
    text-decoration: underline;
  }
}

.image-delete {
  position: absolute;
  top: 8px;
  left: 8px;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: none;
  border-radius: 4px;
  background: color-mix(in srgb, var(--gray-1000) 45%, transparent);
  color: var(--gray-0);
  cursor: pointer;

  &:hover {
    background: var(--color-error-600);
  }
}

.image-check {
  position: absolute;
  top: 8px;
  right: 8px;
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  padding: 0;
  border: 1px solid var(--gray-300);
  border-radius: 2px;
  background: var(--gray-0);
  color: var(--gray-0);
  cursor: pointer;

  &.on {
    border-color: var(--main-color);
    background: var(--main-color);
  }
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

.upload-label {
  font-size: 14px;
  color: var(--gray-900);

  &.required::before {
    margin-right: 2px;
    color: var(--color-error-600);
    content: '*';
  }
}

.full-width {
  width: 100%;
}

.hidden-input {
  display: none;
}

.upload-drop {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 28px 16px;
  border: 1px dashed var(--gray-300);
  border-radius: 8px;
  background: var(--gray-25);
  color: var(--gray-700);
  text-align: center;
  cursor: pointer;

  small {
    color: var(--gray-500);
    line-height: 1.6;
  }

  &.dragging {
    border-color: var(--main-500);
    background: var(--main-20);
    color: var(--main-700);
  }
}

.upload-folder-action {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  padding: 6px 12px;
  border: 1px solid var(--gray-300);
  border-radius: 8px;
  background: var(--gray-0);
  color: var(--gray-900);
  cursor: pointer;
}

.upload-file-list {
  display: flex;
  flex-direction: column;
  max-height: 180px;
  margin: 0;
  padding: 0;
  overflow: auto;
  border: 1px solid var(--gray-150);
  border-radius: 8px;
  list-style: none;

  li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    align-items: center;
    gap: 8px;
    padding: 8px 10px;
    border-bottom: 1px solid var(--gray-100);
  }

  li:last-child {
    border-bottom: 0;
  }

  span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    color: var(--gray-500);
  }

  button {
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    padding: 0;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--gray-600);
    cursor: pointer;
  }
}

.preview-stage {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  user-select: none;
}

.preview-viewport {
  display: grid;
  place-items: center;
  width: 100%;
  height: min(68vh, 720px);
  overflow: hidden;
  border-radius: 8px;
  background: var(--gray-25);
  touch-action: none;
  cursor: grab;

  &.dragging {
    cursor: grabbing;
  }
}

.large-preview {
  display: block;
  max-width: 100%;
  max-height: min(68vh, 720px);
  object-fit: contain;
  transform-origin: center center;
  will-change: transform;
  pointer-events: none;
}

.preview-hint {
  margin: 0;
  color: var(--gray-500);
  font-size: 12px;
}

.gallery-preview-hint {
  margin: 0 0 10px;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.45;
}

@media (max-width: 720px) {
  .gallery-grid {
    grid-template-columns: 1fr;
  }
}
</style>
