<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { CheckCircle2, Folder, FolderOpen, Image as ImageIcon, Search } from 'lucide-vue-next'

import CaseGalleryStyleFilter from '@/components/material/CaseGalleryStyleFilter.vue'
import { materialLibraryApi } from '@/apis/material_library_api'
import {
  filterCaseGalleryChildren,
  isEnterpriseCaseGallery,
  materialGalleryListLabel
} from '@/utils/caseGallery'

const props = defineProps({
  open: { type: Boolean, default: false },
  selectedItemId: { type: String, default: '' },
  selectedGalleryId: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  multiple: { type: Boolean, default: false },
  maxSelection: { type: Number, default: 9 },
  excludedItemIds: { type: Array, default: () => [] },
  title: { type: String, default: '选择素材库底图' },
  description: { type: String, default: '选择一张图片作为完整封面的底图' },
  confirmText: { type: String, default: '使用这张底图' }
})

const emit = defineEmits(['update:open', 'select', 'select-batch'])

const router = useRouter()
const galleries = ref([])
const activeGalleryId = ref('')
const items = ref([])
const itemUrls = ref({})
const loadingGalleries = ref(false)
const loadingItems = ref(false)
const queryInput = ref('')
const query = ref('')
const page = ref(1)
const pageSize = 24
const total = ref(0)
const pendingItem = ref(null)
const pendingItems = ref([])
const styleDraft = ref('')
const styleApplied = ref('')
const addressDraft = ref('')
const addressApplied = ref('')
let loadVersion = 0

const activeGallery = computed(() => galleries.value.find((item) => item.id === activeGalleryId.value))
const rootGalleries = computed(() => galleries.value.filter((item) => !item.parent_id))
const activeRootId = computed(() => activeGallery.value?.parent_id || activeGallery.value?.id || '')
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const showingCaseFolders = computed(() => {
  const gallery = galleries.value.find((item) => item.id === activeGalleryId.value)
  return isEnterpriseCaseGallery(gallery) && !gallery.parent_id && galleryChildren(gallery.id).length > 0
})
const visibleCaseFolders = computed(() =>
  filterCaseGalleryChildren(galleryChildren(activeRootId.value), styleApplied.value, addressApplied.value)
)
const selectionLimit = computed(() => Math.max(0, props.maxSelection - props.excludedItemIds.length))

function isItemSelected(item) {
  return props.multiple
    ? pendingItems.value.some((entry) => entry.id === item.id)
    : pendingItem.value?.id === item.id
}

function togglePendingItem(item) {
  if (props.excludedItemIds.includes(item.id)) {
    message.warning('该图片已在参考列表中')
    return
  }
  if (!props.multiple) {
    pendingItem.value = item
    return
  }
  const index = pendingItems.value.findIndex((entry) => entry.id === item.id)
  if (index >= 0) {
    pendingItems.value.splice(index, 1)
    return
  }
  if (pendingItems.value.length >= selectionLimit.value) {
    message.warning(`最多还能选择 ${selectionLimit.value} 张`)
    return
  }
  pendingItems.value.push(item)
}

function galleryChildren(parentId) {
  return galleries.value.filter((item) => item.parent_id === parentId)
}

function releaseItemUrls(urls = itemUrls.value) {
  Object.values(urls).forEach((url) => {
    if (url) URL.revokeObjectURL(url)
  })
}

async function loadItems() {
  const version = ++loadVersion
  releaseItemUrls()
  itemUrls.value = {}
  items.value = []
  if (!activeGalleryId.value) return
  loadingItems.value = true
  try {
    const response = await materialLibraryApi.listItems({
      material_type: 'image',
      category: activeGalleryId.value,
      status: 'enabled',
      query: query.value || null,
      page: page.value,
      page_size: pageSize,
      sort: 'newest'
    })
    if (version !== loadVersion) return
    items.value = response.items || []
    total.value = response.total || 0
    const selected = items.value.find((item) => item.id === props.selectedItemId)
    if (selected && !pendingItem.value) pendingItem.value = selected
    if (version !== loadVersion) return
    loadingItems.value = false
    await Promise.all(items.value.map(async (item) => {
      try {
        const file = await materialLibraryApi.getItemThumbnail(item.id)
        if (version !== loadVersion) return
        const url = URL.createObjectURL(await file.blob())
        if (version !== loadVersion) {
          URL.revokeObjectURL(url)
          return
        }
        itemUrls.value = { ...itemUrls.value, [item.id]: url }
      } catch {
        // 单张缩略图失败时保留占位，不挡住其余图片。
      }
    }))
  } catch (error) {
    if (version === loadVersion) message.error(error.message || '素材库图片加载失败')
  } finally {
    if (version === loadVersion) loadingItems.value = false
  }
}

async function loadGalleries() {
  loadingGalleries.value = true
  try {
    const response = await materialLibraryApi.listGalleries()
    galleries.value = response.galleries || []
    activeGalleryId.value = (
      props.selectedGalleryId
      && galleries.value.some((item) => item.id === props.selectedGalleryId)
        ? props.selectedGalleryId
        : rootGalleries.value.find((item) => isEnterpriseCaseGallery(item))?.id
          || rootGalleries.value[0]?.id
          || ''
    )
    if (showingCaseFolders.value) return
    await loadItems()
  } catch (error) {
    message.error(error.message || '图片素材库加载失败')
  } finally {
    loadingGalleries.value = false
  }
}

function resetCaseFolderQuery() {
  styleDraft.value = ''
  styleApplied.value = ''
  addressDraft.value = ''
  addressApplied.value = ''
}

function searchCaseFolders() {
  styleApplied.value = styleDraft.value
  addressApplied.value = addressDraft.value.trim()
}

async function chooseGallery(galleryId) {
  if (galleryId === activeGalleryId.value && showingCaseFolders.value) return
  const gallery = galleries.value.find((item) => item.id === galleryId)
  const switchingRoot = !gallery?.parent_id && galleryId !== activeRootId.value
  activeGalleryId.value = galleryId
  if (switchingRoot) resetCaseFolderQuery()
  pendingItem.value = null
  pendingItems.value = []
  queryInput.value = ''
  query.value = ''
  page.value = 1
  if (isEnterpriseCaseGallery(gallery) && !gallery.parent_id && galleryChildren(gallery.id).length) {
    items.value = []
    total.value = 0
    return
  }
  await loadItems()
}

async function search() {
  query.value = queryInput.value.trim()
  page.value = 1
  await loadItems()
}

async function changePage(nextPage) {
  page.value = nextPage
  await loadItems()
}

function close() {
  emit('update:open', false)
}

function confirm() {
  if (props.disabled) return
  if (props.multiple) {
    if (!pendingItems.value.length) return
    emit('select-batch', [...pendingItems.value])
    close()
    return
  }
  if (!pendingItem.value) return
  emit('select', pendingItem.value)
  close()
}

async function manageMaterials() {
  close()
  await router.push('/materials/images')
}

watch(() => props.open, (open) => {
  if (!open) return
  pendingItem.value = null
  pendingItems.value = []
  queryInput.value = ''
  query.value = ''
  page.value = 1
  resetCaseFolderQuery()
  void loadGalleries()
})

onBeforeUnmount(() => {
  loadVersion += 1
  releaseItemUrls()
})
</script>

<template>
  <a-modal
    :open="open"
    :title="props.title"
    width="min(1040px, 94vw)"
    centered
    wrap-class-name="material-image-picker-modal"
    :footer="null"
    :mask-closable="!disabled"
    :bodyStyle="{
      padding: '16px',
      height: 'min(680px, calc(100vh - 140px))',
      overflow: 'hidden'
    }"
    @cancel="close"
  >
    <div class="material-picker">
      <aside class="gallery-sidebar">
        <div class="sidebar-heading"><strong>图库</strong><span>{{ rootGalleries.length }}</span></div>
        <div v-if="loadingGalleries" class="sidebar-state">正在加载…</div>
        <template v-else>
          <button
            v-for="gallery in rootGalleries"
            :key="gallery.id"
            type="button"
            class="gallery-button"
            :class="{ active: activeRootId === gallery.id }"
            @click="chooseGallery(gallery.id)"
          >
            <FolderOpen :size="16" />
            <span>{{ materialGalleryListLabel(gallery) }}</span>
          </button>
        </template>
      </aside>

      <section class="picker-content">
        <div v-if="showingCaseFolders" class="case-folder-browser">
          <div class="case-folder-toolbar">
            <CaseGalleryStyleFilter v-model="styleDraft" placeholder="请选择设计风格" />
            <input v-model="addressDraft" placeholder="请输入楼盘地址" @keyup.enter="searchCaseFolders" />
            <a-button type="primary" @click="searchCaseFolders">查询</a-button>
            <a-button type="primary" @click="resetCaseFolderQuery">重置</a-button>
          </div>
          <div v-if="visibleCaseFolders.length" class="case-folder-grid">
            <button
              v-for="gallery in visibleCaseFolders"
              :key="gallery.id"
              type="button"
              class="case-folder-card"
              :title="gallery.name"
              @click="chooseGallery(gallery.id)"
            >
              <span class="case-folder-icon"><Folder :size="20" /></span>
              <span class="case-folder-copy">
                <strong>{{ gallery.name }}</strong>
                <small>{{ gallery.count || 0 }}张图片素材</small>
              </span>
            </button>
          </div>
          <div v-else class="picker-state empty">
            <Folder :size="30" />
            <strong>没有匹配的案例文件夹</strong>
          </div>
        </div>
        <template v-else>
        <div class="picker-toolbar">
          <div>
            <strong>{{ activeGallery?.name || '素材图片' }}</strong>
            <small>{{ props.description }}</small>
          </div>
          <label class="picker-search">
            <Search :size="16" />
            <input v-model="queryInput" placeholder="搜索图片名称" @keyup.enter="search" />
            <button type="button" @click="search">搜索</button>
          </label>
        </div>

        <div v-if="loadingItems" class="picker-state">正在加载素材图片…</div>
        <div v-else-if="items.length" class="image-grid">
          <button
            v-for="item in items"
            :key="item.id"
            type="button"
            class="image-card"
            :class="{ selected: isItemSelected(item), disabled: excludedItemIds.includes(item.id) }"
            :aria-pressed="isItemSelected(item)"
            :disabled="excludedItemIds.includes(item.id)"
            @click="togglePendingItem(item)"
          >
            <span class="image-preview">
              <img v-if="itemUrls[item.id]" :src="itemUrls[item.id]" :alt="item.name" />
              <ImageIcon v-else :size="24" />
              <CheckCircle2 v-if="isItemSelected(item)" class="selected-check" :size="21" />
            </span>
            <strong :title="item.name">{{ item.visibility === 'enterprise' ? '企业共享 · ' : '' }}{{ item.name }}</strong>
            <small>{{ item.width }} × {{ item.height }}</small>
          </button>
        </div>
        <div v-else class="picker-state empty">
          <ImageIcon :size="30" />
          <strong>{{ query ? '没有找到匹配的图片' : '当前图库暂无可用图片' }}</strong>
          <span>{{ query ? '换个关键词继续搜索，或清空搜索条件。' : '可前往素材库上传图片后再选择。' }}</span>
          <a-button v-if="!query" type="link" @click="manageMaterials">前往素材库</a-button>
        </div>

        <div class="picker-footer">
          <div class="pagination">
            <a-button size="small" :disabled="page <= 1 || loadingItems" @click="changePage(page - 1)">上一页</a-button>
            <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 张</span>
            <a-button size="small" :disabled="page >= totalPages || loadingItems" @click="changePage(page + 1)">下一页</a-button>
          </div>
          <div class="footer-actions">
            <span v-if="multiple" class="selection-summary">已勾选 {{ pendingItems.length }} / {{ selectionLimit }} 张</span>
            <a-button @click="close">取消</a-button>
            <a-button
              type="primary"
              :disabled="disabled || (multiple ? !pendingItems.length : !pendingItem)"
              @click="confirm"
            >{{ props.confirmText }}</a-button>
          </div>
        </div>
        </template>
      </section>
    </div>
  </a-modal>
</template>

<style scoped lang="less">
.material-picker {
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  border: 1px solid var(--gray-150);
  border-radius: 9px;
  overflow: hidden;
  background: var(--gray-0);
}
.gallery-sidebar {
  min-height: 0;
  padding: 14px 10px;
  border-right: 1px solid var(--gray-150);
  background: var(--gray-25);
  overflow-x: hidden;
  overflow-y: auto;
}
.sidebar-heading { padding: 0 8px 10px; display: flex; align-items: center; justify-content: space-between; color: var(--color-text); }
.sidebar-heading span { color: var(--color-text-tertiary); font-size: 11px; }
.gallery-button { width: 100%; margin-bottom: 4px; padding: 9px 8px; border: 0; border-radius: 7px; display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: 7px; color: var(--color-text-secondary); background: transparent; text-align: left; cursor: pointer; }
.gallery-button span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gallery-button:hover { color: var(--main-700); background: var(--main-30); }
.gallery-button.active { color: var(--main-700); background: var(--main-50); font-weight: 650; }
.sidebar-state { padding: 12px 8px; color: var(--color-text-secondary); font-size: 12px; }
.picker-content {
  min-width: 0;
  min-height: 0;
  height: 100%;
  padding: 16px;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 14px;
  overflow: hidden;
}
.picker-content:has(.case-folder-browser) {
  display: flex;
  flex-direction: column;
}
.case-folder-browser {
  flex: 1;
  min-height: 0;
  display: grid;
  gap: 22px;
  align-content: start;
  overflow: auto;
}
.case-folder-toolbar { display: flex; align-items: center; gap: 12px; }
.case-folder-toolbar :deep(.case-style-select) { width: 180px; }
.case-folder-toolbar input { flex: 1; min-width: 0; height: 32px; padding: 0 11px; border: 1px solid var(--gray-200); border-radius: 6px; color: var(--color-text); background: var(--gray-0); outline: none; }
.case-folder-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 22px 16px; }
.case-folder-card { min-width: 0; padding: 0; border: 0; display: flex; align-items: center; gap: 10px; color: var(--color-text); background: transparent; text-align: left; cursor: pointer; }
.case-folder-icon { flex: 0 0 auto; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 10px; color: #7b88f6; background: #eef0fb; }
.case-folder-copy { min-width: 0; display: grid; gap: 2px; }
.case-folder-copy strong, .case-folder-copy small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.case-folder-copy strong { font-size: 14px; font-weight: 500; }
.case-folder-copy small { color: var(--color-text-tertiary); font-size: 12px; }
.picker-toolbar { flex: none; display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.picker-toolbar > div { min-width: 0; display: grid; gap: 2px; }
.picker-toolbar > div small { color: var(--color-text-secondary); font-size: 12px; }
.picker-search { width: min(360px, 52%); position: relative; display: grid; grid-template-columns: minmax(0, 1fr) auto; }
.picker-search svg { position: absolute; left: 10px; top: 10px; color: var(--gray-500); }
.picker-search input { min-width: 0; padding: 8px 9px 8px 33px; border: 1px solid var(--gray-200); border-right: 0; border-radius: 7px 0 0 7px; color: var(--color-text); background: var(--gray-0); outline: none; }
.picker-search button { padding: 0 12px; border: 1px solid var(--gray-200); border-radius: 0 7px 7px 0; color: var(--main-700); background: var(--gray-25); cursor: pointer; }
.image-grid {
  min-height: 0;
  align-content: start;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 11px;
  overflow: auto;
}
.image-card { min-width: 0; padding: 7px; border: 1px solid var(--gray-150); border-radius: 8px; display: grid; gap: 5px; color: var(--color-text); background: var(--gray-0); text-align: left; cursor: pointer; }
.image-card:hover { border-color: var(--main-300); }
.image-card.selected { border-color: var(--main-500); box-shadow: 0 0 0 2px var(--main-50); }
.image-card.disabled { opacity: .55; cursor: not-allowed; }
.selection-summary { color: var(--color-text-secondary); font-size: 12px; margin-right: auto; }
.image-preview { position: relative; aspect-ratio: 1 / 1; border-radius: 6px; display: grid; place-items: center; overflow: hidden; color: var(--gray-400); background: var(--gray-50); }
.image-preview img { width: 100%; height: 100%; object-fit: cover; }
.selected-check { position: absolute; top: 7px; right: 7px; color: var(--gray-0); filter: drop-shadow(0 1px 3px var(--dark-70)); }
.image-card strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.image-card small { color: var(--color-text-tertiary); font-size: 10px; }
.picker-state {
  min-height: 0;
  height: 100%;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 7px;
  overflow: auto;
  color: var(--color-text-secondary);
  text-align: center;
}
.picker-state.empty strong { color: var(--color-text); }
.picker-state.empty span { font-size: 12px; }
.picker-footer {
  flex: none;
  padding-top: 13px;
  border-top: 1px solid var(--gray-150);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.pagination, .footer-actions { display: flex; align-items: center; gap: 8px; }
.pagination span { color: var(--color-text-tertiary); font-size: 11px; }
@media (max-width: 760px) {
  .material-picker { grid-template-columns: 1fr; grid-template-rows: auto minmax(0, 1fr); }
  .gallery-sidebar { border-right: 0; border-bottom: 1px solid var(--gray-150); display: flex; gap: 6px; overflow-x: auto; overflow-y: hidden; }
  .sidebar-heading { display: none; }
  .gallery-button { min-width: 150px; margin: 0; }
  .case-folder-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .case-folder-toolbar { flex-wrap: wrap; }
  .picker-toolbar, .picker-footer { align-items: stretch; flex-direction: column; }
  .picker-search { width: 100%; }
  .image-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .footer-actions { justify-content: flex-end; }
}
</style>

<style lang="less">
.material-image-picker-modal {
  .ant-modal {
    max-width: calc(100vw - 32px);
  }
  .ant-modal-content {
    max-height: calc(100vh - 48px);
    overflow: hidden;
  }
  .ant-modal-body {
    overflow: hidden !important;
  }
}
</style>
