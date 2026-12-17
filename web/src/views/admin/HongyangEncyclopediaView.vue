<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Check, FileText, FolderPlus, Images, Plus, Search, Sparkles, Trash2, Upload, X } from 'lucide-vue-next'
import PageHeader from '@/components/shared/PageHeader.vue'
import { WIKI_CATEGORIES, WIKI_HOT_QUESTIONS } from '@/data/adminPlatformSeed'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { assetUrl } from '@/utils/assetUrl'
import EncyclopediaOutlineView from '@/views/admin/EncyclopediaOutlineView.vue'

const FILE_TYPE_OPTIONS = [
  { value: 'gallery', label: '图库' },
  { value: 'word', label: 'Word 文档' },
  { value: 'pdf', label: 'PDF 文档' },
  { value: 'ppt', label: 'PPT 演示' },
  { value: 'image', label: '图片' },
  { value: 'video', label: '视频' }
]
const IMAGE_NAME = /\.(png|jpe?g|webp)$/i
const MAX_IMAGE_BYTES = 100 * 1024 * 1024
const MAX_GALLERY_IMAGES = 50

const tabs = ['资料文件', '百科首页', '词条库', 'AI 问答', '我的收藏']
const activeTab = ref('资料文件')
const keyword = ref('')
const category = ref()
const stateFilter = ref()
const wiki = ref([])
const favorites = ref(new Set())
const question = ref('')
const answer = ref('')
const detailId = ref(null)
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
const previewImage = ref(null)
const selectedImageUrls = ref([])
const sharingImages = ref(false)
const openedFileId = ref(null)

const filteredFiles = computed(() => {
  const q = fileKeyword.value.trim().toLowerCase()
  if (!q) return wikiFiles.value
  return wikiFiles.value.filter((f) => f.name.toLowerCase().includes(q))
})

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

const filtered = computed(() => {
  let list = [...wiki.value]
  if (category.value) list = list.filter((row) => row.category === category.value)
  if (stateFilter.value) list = list.filter((row) => row.state === stateFilter.value)
  const q = keyword.value.trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      [row.title, row.summary, row.tags.join(' '), row.author].join(' ').toLowerCase().includes(q)
    )
  }
  if (activeTab.value === '我的收藏') {
    list = list.filter((row) => favorites.value.has(row.id))
  }
  return list
})

const detail = computed(() => wiki.value.find((row) => row.id === detailId.value) || null)
const openedFile = computed(() => wikiFiles.value.find((row) => row.id === openedFileId.value) || null)
const hotList = computed(() => [...wiki.value].sort((a, b) => b.views - a.views).slice(0, 5))

async function loadFiles() {
  try {
    const data = await encyclopediaApi.listFiles()
    wikiFiles.value = Array.isArray(data?.files) ? data.files : []
  } catch (err) {
    message.error(err?.message || '加载百科文件失败')
    wikiFiles.value = []
  }
}

function load() {
  wiki.value = adminPlatformStore.loadWiki()
  favorites.value = adminPlatformStore.loadWikiFavorites()
  loadFiles()
}

function fileTypeLabel(type) {
  return FILE_TYPE_OPTIONS.find((o) => o.value === type)?.label || type
}

function fileTypeClass(type) {
  return `file-icon--${type}`
}

function galleryImageList(file) {
  const images = file?.outline?.images
  return Array.isArray(images) ? images : []
}

function replaceFile(file) {
  const index = wikiFiles.value.findIndex((item) => item.id === file.id)
  if (index >= 0) wikiFiles.value.splice(index, 1, file)
  else wikiFiles.value.unshift(file)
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
  uploadDragging.value = false
  imageUploadOpen.value = true
}

function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function rememberImages(files) {
  const target = wikiFiles.value.find((item) => item.id === uploadGalleryId.value)
  const room = MAX_GALLERY_IMAGES - galleryImageList(target).length - selectedImages.value.length
  if (room <= 0) {
    message.warning('一个图库最多 50 张图片')
    return
  }
  const incoming = Array.from(files || [])
  const accepted = []
  let skippedType = false
  let skippedSize = false
  for (const file of incoming) {
    const imageType = /^image\/(png|jpeg|webp)$/i.test(file.type || '')
    if (!IMAGE_NAME.test(file.name || '') && !imageType) {
      skippedType = true
      continue
    }
    if (file.size > MAX_IMAGE_BYTES) {
      skippedSize = true
      continue
    }
    accepted.push(file)
    if (accepted.length >= room) break
  }
  if (skippedSize) message.warning('单张图片不能超过 100MB')
  if (!accepted.length) {
    if (skippedType) message.warning('请选择 PNG、JPG 或 WebP')
    return
  }
  if (accepted.length < incoming.filter((file) => (IMAGE_NAME.test(file.name || '') || /^image\/(png|jpeg|webp)$/i.test(file.type || '')) && file.size <= MAX_IMAGE_BYTES).length) {
    message.warning('一个图库最多 50 张图片，已保留可上传的部分')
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
    message.warning('请选择图片')
    return Promise.reject(new Error('files'))
  }
  uploadingImages.value = true
  try {
    const saved = await encyclopediaApi.uploadGalleryImages(uploadGalleryId.value, selectedImages.value)
    if (saved?.file) replaceFile(saved.file)
    else await loadFiles()
    selectedImages.value = []
    message.success('图片已上传')
  } catch (err) {
    message.error(err?.message || '上传图片失败')
    return Promise.reject(err)
  } finally {
    uploadingImages.value = false
  }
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
  if (previewImage.value?.url === image.url) previewImage.value = null
}

function removeGalleryImage(image) {
  Modal.confirm({
    title: '删除图片',
    content: `确认删除「${image.name || '图片'}」？`,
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
    message.warning('请先勾选要删除的图片')
    return
  }
  Modal.confirm({
    title: '删除所选图片',
    content: `确认删除选中的 ${picked.length} 张图片？`,
    okType: 'danger',
    onOk: async () => {
      for (const image of picked) {
        await deleteGalleryImageRecord(image)
      }
      message.success(`已删除 ${picked.length} 张图片`)
    }
  })
}

async function shareGalleryImages() {
  const sheets = galleryImages.value
    .filter((image) => image.url && imageSelected(image.url))
    .map((image) => ({ title: image.name || '图片', url: String(image.url).split('?')[0] }))
  if (!sheets.length) {
    message.warning('请选择要分享的图片')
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

function toggleFavorite(id) {
  if (favorites.value.has(id)) favorites.value.delete(id)
  else favorites.value.add(id)
  adminPlatformStore.saveWikiFavorites(favorites.value)
  const row = wiki.value.find((item) => item.id === id)
  if (row) row.favorite = favorites.value.has(id)
  adminPlatformStore.saveWiki(wiki.value)
}

function openDetail(id) {
  detailId.value = id
  activeTab.value = '词条库'
}

function askAi() {
  const q = question.value.trim()
  if (!q) {
    message.warning('请输入要咨询的问题')
    return
  }
  const hit = wiki.value.find((row) =>
    [row.title, row.summary, ...row.tags].some((text) => text.includes(q) || q.includes(text.slice(0, 4)))
  )
  if (hit) {
    answer.value = `结合鸿扬百科词条《${hit.title}》：${hit.summary}`
  } else {
    answer.value =
      '我已检索鸿扬百科知识库，暂未找到完全匹配的条目。你可以换个说法，或从「词条库」新增词条，把一线经验沉淀进企业知识库。'
  }
  message.success('已生成演示答案（未调用大模型）')
}

onMounted(load)
</script>

<template>
  <div class="encyclopedia-shell">
  <EncyclopediaOutlineView v-if="openedFile && openedFile.type !== 'gallery'" :file="openedFile" @back="openedFileId = null" />
  <div v-else-if="openedFile" class="admin-platform-page">
    <PageHeader :title="openedFile.name" show-border>
      <template #actions>
        <a-button @click="openedFileId = null">返回</a-button>
        <a-button @click="openImageUpload">
          <template #icon><Upload :size="16" /></template>
          上传图片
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
          :class="{ selected: imageSelected(image.url) }"
          @click="previewImage = image"
        >
          <img :src="assetUrl(image.url)" :alt="image.name">
          <div class="image-card-meta">
            <span class="image-name" :title="image.name">{{ image.name }}</span>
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
      <a-empty v-else description="图库还没有图片">
        <a-button type="primary" @click="openImageUpload">上传图片</a-button>
      </a-empty>
    </div>
  </div>
  <div v-else class="admin-platform-page">
    <PageHeader title="鸿扬百科" show-border>
      <template #actions>
        <a-button v-if="activeTab === '资料文件'" type="primary" @click="openCreateGallery">
          <template #icon><FolderPlus :size="16" /></template>
          新建图库
        </a-button>
        <a-button
          v-else-if="activeTab !== 'AI 问答'"
          type="primary"
          @click="message.info('词条表单将对接知识库 API')"
        >
          <template #icon><Plus :size="16" /></template>
          新增词条
        </a-button>
      </template>
    </PageHeader>

    <div class="page-body">
      <div class="mod-tabs">
        <button
          v-for="tab in tabs"
          :key="tab"
          type="button"
          class="mod-tab"
          :class="{ active: activeTab === tab }"
          @click="activeTab = tab; detailId = null"
        >
          {{ tab }}
        </button>
        <span class="stat">
          <template v-if="activeTab === '资料文件'">共 {{ filteredFiles.length }} 项</template>
          <template v-else>共 {{ wiki.length }} 篇 · {{ favorites.size }} 收藏</template>
        </span>
      </div>

      <div v-if="activeTab === '资料文件'" class="wiki-files">
        <div class="wiki-files-toolbar">
          <a-input v-model:value="fileKeyword" allow-clear placeholder="输入搜索关键词" class="search">
            <template #prefix><Search :size="16" /></template>
          </a-input>
        </div>
        <div v-if="filteredFiles.length" class="file-grid">
          <div v-for="file in filteredFiles" :key="file.id" class="file-card" @click="openFile(file)">
            <div class="file-icon" :class="fileTypeClass(file.type)">
              <Images v-if="file.type === 'gallery'" :size="28" />
              <FileText v-else :size="28" />
            </div>
            <div class="file-name" :title="file.name">{{ file.name }}</div>
            <div class="file-meta">{{ fileTypeLabel(file.type) }} · {{ file.uploader }}</div>
            <div v-if="file.type === 'gallery'" class="file-ready">{{ galleryImageList(file).length }} 张图片</div>
            <div v-else-if="file.outline" class="file-ready">已识别</div>
            <a-button type="link" size="small" danger class="file-del" @click.stop="removeFile(file)">删除</a-button>
          </div>
        </div>
        <a-empty v-else :description="wikiFiles.length ? '没有匹配的文件' : '还没有图库'" />
      </div>

      <div v-else-if="activeTab === '百科首页'" class="wiki-home">
        <div class="wiki-hero">
          <h2>鸿扬百科 · 企业知识中枢</h2>
          <p>把行业知识、施工标准与一线话术沉淀为可检索、可复用的企业资产</p>
          <div class="wiki-ask">
            <a-input v-model:value="question" placeholder="向 AI 提问，例如：毛坯房怎么验房？" @press-enter="askAi" />
            <a-button type="primary" @click="askAi"><Sparkles :size="15" /> AI 问问</a-button>
          </div>
          <div class="chips">
            <span class="lb">大家都在搜</span>
            <button
              v-for="chip in WIKI_HOT_QUESTIONS"
              :key="chip"
              type="button"
              class="chip"
              @click="question = chip; askAi()"
            >
              {{ chip }}
            </button>
          </div>
        </div>
        <div v-if="answer" class="wiki-answer">{{ answer }}</div>
        <div class="wiki-cats">
          <button
            v-for="cat in WIKI_CATEGORIES"
            :key="cat.name"
            type="button"
            class="wiki-cat"
            @click="category = cat.name; activeTab = '词条库'"
          >
            <span class="ic" :style="{ background: cat.color }">{{ cat.icon }}</span>
            <span class="t">{{ cat.name }}</span>
            <span class="n">{{ wiki.filter((w) => w.category === cat.name).length }} 篇</span>
          </button>
        </div>
        <div class="wiki-panel">
          <h3>热门词条 TOP 5</h3>
          <button
            v-for="(row, index) in hotList"
            :key="row.id"
            type="button"
            class="rank"
            @click="openDetail(row.id)"
          >
            <span class="i" :class="{ top: index < 3 }">{{ index + 1 }}</span>
            {{ row.title }}
            <span class="v">{{ row.views }} 阅读</span>
          </button>
        </div>
      </div>

      <div v-else-if="activeTab === 'AI 问答'" class="wiki-chat">
        <p class="chat-placeholder">
          输入问题后将在百科首页展示答案；完整对话流与引用词条可在后端对接 Agent 后启用。
        </p>
        <div class="wiki-ask wiki-ask--inline">
          <a-input v-model:value="question" placeholder="毛坯房验房要注意什么？" @press-enter="askAi" />
          <a-button type="primary" @click="askAi">发送</a-button>
        </div>
        <div v-if="answer" class="wiki-answer">{{ answer }}</div>
      </div>

      <div v-else class="wiki-list">
        <div class="toolbar">
          <a-input v-model:value="keyword" allow-clear placeholder="搜索词条名称 / 标签 / 摘要" class="search">
            <template #prefix><Search :size="16" /></template>
          </a-input>
          <a-select v-model:value="category" allow-clear placeholder="全部分类" :options="WIKI_CATEGORIES.map((c) => ({ label: c.name, value: c.name }))" />
          <a-select v-model:value="stateFilter" allow-clear placeholder="全部状态" :options="[{ label: '已发布', value: '已发布' }, { label: '草稿', value: '草稿' }]" />
        </div>

        <div v-if="detail" class="wiki-detail">
          <a-button type="link" class="back" @click="detailId = null">← 返回列表</a-button>
          <h2>{{ detail.title }}</h2>
          <p class="meta">{{ detail.category }} · {{ detail.author }} · {{ detail.updatedAt }} · {{ detail.views }} 次阅读</p>
          <p class="sum">{{ detail.summary }}</p>
          <div class="tags">
            <span v-for="tag in detail.tags" :key="tag" class="tag">{{ tag }}</span>
          </div>
        </div>

        <a-table
          v-else
          :data-source="filtered"
          row-key="id"
          :pagination="{ pageSize: 8 }"
        >
          <a-table-column title="词条名称" key="title">
            <template #default="{ record }">
              <a-button type="link" @click="openDetail(record.id)">{{ record.title }}</a-button>
            </template>
          </a-table-column>
          <a-table-column title="分类" data-index="category" key="category" :width="100" />
          <a-table-column title="标签" key="tags" :width="140">
            <template #default="{ record }">
              <span v-for="tag in record.tags.slice(0, 2)" :key="tag" class="tag">{{ tag }}</span>
            </template>
          </a-table-column>
          <a-table-column title="浏览量" data-index="views" key="views" :width="90" />
          <a-table-column title="状态" data-index="state" key="state" :width="88" />
          <a-table-column title="操作" key="ops" :width="160">
            <template #default="{ record }">
              <a-button type="link" size="small" @click="toggleFavorite(record.id)">
                {{ favorites.has(record.id) ? '取消收藏' : '收藏' }}
              </a-button>
              <a-button type="link" size="small" @click="openDetail(record.id)">查看</a-button>
            </template>
          </a-table-column>
        </a-table>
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
    title="上传图片"
    ok-text="开始上传"
    cancel-text="取消"
    :confirm-loading="uploadingImages"
    @ok="submitImages"
  >
    <div class="upload-form">
      <input ref="imageInputRef" type="file" multiple accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" class="hidden-input" @change="onImagePicked">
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
        <span>{{ selectedImages.length ? `已选择 ${selectedImages.length} 个文件，共 ${formatSize(selectedImageBytes)}` : '点击选择图片，或将图片拖到此处' }}</span>
        <small>可一次多选 PNG、JPG、WebP；单张不超过 100 MB；一个图库最多 50 张</small>
        <button type="button" class="upload-folder-action" @click.stop="chooseImages">
          <Upload :size="14" />选择图片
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
        <span class="upload-label required">分类</span>
        <a-select v-model:value="uploadGalleryId" :options="galleryChoices" placeholder="请选择图库" class="full-width" />
      </label>
    </div>
  </a-modal>
  <a-modal :open="Boolean(previewImage)" :title="previewImage?.name" :footer="null" width="min(900px, 92vw)" @cancel="previewImage = null">
    <img v-if="previewImage" class="large-preview" :src="assetUrl(previewImage.url)" :alt="previewImage.name">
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

.mod-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}

.mod-tab {
  padding: 6px 14px;
  border: 1px solid var(--gray-150);
  border-radius: 8px;
  background: var(--gray-0);
  color: var(--gray-700);
  cursor: pointer;

  &.active {
    border-color: color-mix(in srgb, var(--main-color) 35%, var(--gray-150));
    color: var(--main-700);
    background: color-mix(in srgb, var(--main-color) 6%, var(--main-1));
    font-weight: 600;
  }
}

.stat {
  margin-left: auto;
  color: var(--gray-500);
  font-size: 13px;
}

.wiki-hero {
  padding: 20px;
  border: 1px solid var(--gray-100);
  border-radius: 12px;
  background: linear-gradient(135deg, var(--main-10), var(--gray-0));

  h2 {
    margin: 0 0 8px;
    font-size: 20px;
  }

  p {
    margin: 0 0 16px;
    color: var(--gray-600);
  }
}

.wiki-ask {
  display: flex;
  gap: 8px;
  max-width: 560px;

  &--inline {
    margin-top: 12px;
  }
}

.chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;

  .lb {
    color: var(--gray-500);
    font-size: 13px;
  }
}

.chip {
  padding: 4px 10px;
  border: 1px solid var(--gray-150);
  border-radius: 999px;
  background: var(--gray-0);
  color: var(--gray-700);
  font-size: 13px;
  cursor: pointer;
}

.wiki-answer {
  margin: 16px 0;
  padding: 14px 16px;
  border-radius: 10px;
  background: var(--main-10);
  color: var(--gray-900);
  line-height: 1.6;
}

.wiki-cats {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
  margin: 16px 0;
}

.wiki-cat {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 14px;
  border: 1px solid var(--gray-100);
  border-radius: 10px;
  background: var(--gray-0);
  text-align: left;
  cursor: pointer;

  .ic {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border-radius: 8px;
    font-weight: 600;
  }

  .t {
    font-weight: 600;
    color: var(--gray-1000);
  }

  .n {
    color: var(--gray-500);
    font-size: 12px;
  }
}

.wiki-panel {
  padding: 16px;
  border: 1px solid var(--gray-100);
  border-radius: 10px;

  h3 {
    margin: 0 0 12px;
    font-size: 15px;
  }
}

.rank {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 0;
  border: 0;
  border-bottom: 1px solid var(--gray-50);
  background: transparent;
  text-align: left;
  cursor: pointer;

  .i {
    width: 22px;
    color: var(--gray-500);
    font-weight: 600;

    &.top {
      color: var(--main-700);
    }
  }

  .v {
    margin-left: auto;
    color: var(--gray-500);
    font-size: 12px;
  }
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;

  .search {
    width: min(320px, 100%);
  }
}

.tag {
  display: inline-block;
  margin-right: 6px;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--gray-50);
  color: var(--gray-700);
  font-size: 12px;
}

.wiki-detail {
  padding: 8px 0 20px;

  .back {
    padding-left: 0;
  }

  h2 {
    margin: 8px 0;
  }

  .meta {
    color: var(--gray-500);
    font-size: 13px;
  }

  .sum {
    line-height: 1.7;
  }
}

.chat-placeholder {
  color: var(--gray-500);
  font-size: 13px;
}

.wiki-files-toolbar {
  margin-bottom: 16px;

  .search {
    width: 100%;
  }
}

.file-grid {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 20px 16px;
}

.file-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  cursor: pointer;
  gap: 8px;
  text-align: center;
}

.file-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 88px;
  border-radius: 8px;
  color: var(--gray-0);

  &--word {
    background: linear-gradient(160deg, var(--main-500), var(--main-700));
  }

  &--pdf {
    background: linear-gradient(160deg, var(--color-error-500), var(--color-error-700));
  }

  &--ppt {
    background: linear-gradient(160deg, var(--color-warning-500), #d48806);
  }

  &--image {
    background: linear-gradient(160deg, var(--color-success-500), #389e0d);
  }

  &--video {
    background: linear-gradient(160deg, #722ed1, #531dab);
  }

  &--gallery {
    background: linear-gradient(160deg, var(--main-500), var(--main-700));
  }
}

.file-name {
  width: 100%;
  overflow: hidden;
  font-size: 13px;
  color: var(--gray-900);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-meta {
  font-size: 12px;
  color: var(--gray-500);
}

.file-ready {
  color: var(--main-700);
  font-size: 12px;
}

.file-del {
  height: auto;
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

  img {
    width: 100%;
    height: 140px;
    object-fit: cover;
    background: var(--gray-50);
  }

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

.large-preview {
  display: block;
  max-width: 100%;
  max-height: 72vh;
  margin: 0 auto;
  object-fit: contain;
}
</style>