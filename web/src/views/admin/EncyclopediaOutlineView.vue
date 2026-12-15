<script setup>
import { computed, ref } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { copyTextToClipboard } from '@/utils/clipboard'
import { assetUrl } from '@/utils/assetUrl'
import { ArrowLeft, Check, ChevronDown, ChevronUp } from 'lucide-vue-next'

const props = defineProps({
  file: { type: Object, required: true }
})
const emit = defineEmits(['back'])

const keyword = ref('')
const activeSheet = ref(0)
const sheetImageOpen = ref(true)
const openParts = ref([])
const openGroups = ref([])
const openItems = ref([])
const selectedIds = ref([])
const selectedSheetKeys = ref([])
const sharing = ref(false)

const outline = computed(() => props.file.outline || null)
const pageTitle = computed(() => outline.value?.title || props.file.name.replace(/\.[^.]+$/, ''))
const sheetTabs = computed(() => {
  const sheets = outline.value?.sheets
  if (Array.isArray(sheets) && sheets.length) {
    return sheets.map((sheet) => ({ title: sheet.title || '未命名', url: sheet.url || '' }))
  }
  return (outline.value?.parts || []).map((part) => ({
    title: String(part.title || '').replace(/^第\d+部分[:：]/, '') || '未命名',
    url: ''
  }))
})
const activeSheetUrl = computed(() => assetUrl(sheetTabs.value[activeSheet.value]?.url || ''))
const hasSheetImages = computed(() => sheetTabs.value.some((sheet) => sheet.url))

function partGroups(part) {
  if (part.groups?.length) {
    return part.groups.map((group, groupIndex) => ({
      ...group,
      groupIndex,
      items: group.items || []
    }))
  }
  return [
    {
      title: '',
      content: '',
      groupIndex: 0,
      items: part.items || []
    }
  ]
}

function matchesSheet(part, tabTitle) {
  if (!tabTitle) return true
  const key = tabTitle.replace(/^第\d+部分[:：]/, '').replace(/\s/g, '')
  const name = String(part.title || '').replace(/^第\d+部分[:：]/, '').replace(/\s/g, '')
  return name.includes(key) || key.includes(name)
}

const visibleParts = computed(() => {
  const tabTitle = sheetTabs.value[activeSheet.value]?.title || ''
  const indexed = (outline.value?.parts || []).map((part, index) => ({ part, index }))
  const matched = indexed.filter(({ part }) => matchesSheet(part, tabTitle))
  const parts = matched.length ? matched : indexed
  const q = keyword.value.trim().toLowerCase()
  return parts
    .map(({ part, index: partIndex }) => {
      const groups = partGroups(part)
        .map((group) => {
          const items = (group.items || [])
            .map((item, itemIndex) => ({ ...item, itemIndex }))
            .filter((item) => {
              if (!q) return true
              return [part.title, group.title, group.content, item.title, item.content].join(' ').toLowerCase().includes(q)
            })
          return { ...group, items }
        })
        .filter((group) => group.items.length)
      return { ...part, partIndex, groups }
    })
    .filter((part) => part.groups.length)
})

function selectSheet(index) {
  activeSheet.value = index
  sheetImageOpen.value = true
}

function toggleSheetImage() {
  sheetImageOpen.value = !sheetImageOpen.value
}

function sheetKey(index) {
  const sheet = sheetTabs.value[index]
  return sheet?.url || `sheet-${index}`
}

function isSheetSelected(index) {
  return selectedSheetKeys.value.includes(sheetKey(index))
}

function toggleSheetSelect(index) {
  const key = sheetKey(index)
  selectedSheetKeys.value = selectedSheetKeys.value.includes(key)
    ? selectedSheetKeys.value.filter((item) => item !== key)
    : [...selectedSheetKeys.value, key]
}

function selectedSheets() {
  return sheetTabs.value
    .filter((sheet, index) => sheet.url && selectedSheetKeys.value.includes(sheetKey(index)))
    .map((sheet) => ({ title: sheet.title, url: sheet.url.split('?')[0] }))
}

function partKey(index) {
  return `p-${index}`
}

function groupKey(partIndex, groupIndex) {
  return `g-${partIndex}-${groupIndex}`
}

function itemKey(partIndex, groupIndex, itemIndex) {
  return `i-${partIndex}-${groupIndex}-${itemIndex}`
}

function isPartOpen(index) {
  return openParts.value.includes(partKey(index))
}

function togglePart(index) {
  const key = partKey(index)
  openParts.value = openParts.value.includes(key)
    ? openParts.value.filter((item) => item !== key)
    : [...openParts.value, key]
}

function isGroupOpen(partIndex, groupIndex) {
  return openGroups.value.includes(groupKey(partIndex, groupIndex))
}

function toggleGroup(partIndex, groupIndex) {
  const key = groupKey(partIndex, groupIndex)
  openGroups.value = openGroups.value.includes(key)
    ? openGroups.value.filter((item) => item !== key)
    : [...openGroups.value, key]
}

function isItemOpen(partIndex, groupIndex, itemIndex) {
  return openItems.value.includes(itemKey(partIndex, groupIndex, itemIndex))
}

function toggleItem(partIndex, groupIndex, itemIndex) {
  const key = itemKey(partIndex, groupIndex, itemIndex)
  openItems.value = openItems.value.includes(key)
    ? openItems.value.filter((item) => item !== key)
    : [...openItems.value, key]
}

function toggleSelect(id) {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id]
}

function groupItemIds(partIndex, group) {
  return (group.items || []).map((item, itemIndex) => itemKey(partIndex, group.groupIndex, item.itemIndex ?? itemIndex))
}

function partItemIds(part, fallbackIndex) {
  const partIndex = part.partIndex ?? fallbackIndex
  return (part.groups || []).flatMap((group) => groupItemIds(partIndex, group))
}

function checkState(ids) {
  const picked = ids.filter((id) => selectedIds.value.includes(id)).length
  if (!ids.length || picked === 0) return 'none'
  return picked === ids.length ? 'all' : 'some'
}

function toggleIds(ids, state) {
  if (state === 'all') {
    const drop = new Set(ids)
    selectedIds.value = selectedIds.value.filter((id) => !drop.has(id))
    return
  }
  selectedIds.value = [...new Set([...selectedIds.value, ...ids])]
}

function partCheckState(part, fallbackIndex) {
  return checkState(partItemIds(part, fallbackIndex))
}

function togglePartSelect(part, fallbackIndex) {
  const ids = partItemIds(part, fallbackIndex)
  toggleIds(ids, partCheckState(part, fallbackIndex))
}

function groupCheckState(partIndex, group) {
  return checkState(groupItemIds(partIndex, group))
}

function toggleGroupSelect(partIndex, group) {
  toggleIds(groupItemIds(partIndex, group), groupCheckState(partIndex, group))
}

if (outline.value?.parts) {
  openParts.value = outline.value.parts.map((_, index) => partKey(index))
  openGroups.value = outline.value.parts.flatMap((part, partIndex) =>
    (part.groups || []).map((_, groupIndex) => groupKey(partIndex, groupIndex))
  )
}

function selectedParts() {
  const parts = []
  visibleParts.value.forEach((part, index) => {
    const partIndex = part.partIndex ?? index
    const groups = []
    const flatItems = []
    part.groups.forEach((group) => {
      const items = group.items
        .filter((item) => selectedIds.value.includes(itemKey(partIndex, group.groupIndex, item.itemIndex)))
        .map((item) => ({ title: item.title, content: item.content || '' }))
      if (!items.length) return
      if (group.title) groups.push({ title: group.title, content: group.content || '', items })
      else flatItems.push(...items)
    })
    if (groups.length) parts.push({ title: part.title, groups })
    else if (flatItems.length) parts.push({ title: part.title, items: flatItems })
  })
  return parts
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
  const parts = selectedParts()
  const sheets = selectedSheets()
  if (!parts.length && !sheets.length) {
    message.warning('请选择要分享的条目或图片')
    return
  }
  sharing.value = true
  try {
    const saved = await encyclopediaApi.createShare({ title: pageTitle.value, parts, sheets })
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
</script>

<template>
  <div class="admin-platform-page">
    <div class="outline-head">
      <a-breadcrumb>
        <a-breadcrumb-item>工作区</a-breadcrumb-item>
        <a-breadcrumb-item>
          <a-button type="link" class="crumb-link" @click="emit('back')">鸿扬百科</a-button>
        </a-breadcrumb-item>
        <a-breadcrumb-item>鸿扬百科详情</a-breadcrumb-item>
      </a-breadcrumb>
      <div class="outline-toolbar">
        <a-button type="link" class="back-link" @click="emit('back')">
          <ArrowLeft :size="16" />返回
        </a-button>
        <h1>{{ pageTitle }}</h1>
        <a-button type="primary" :loading="sharing" @click="shareSelected">分享</a-button>
      </div>
    </div>

    <div class="page-body">
      <div v-if="sheetTabs.length" class="sheet-tabs">
        <button
          v-for="(sheet, index) in sheetTabs"
          :key="`${sheet.title}-${index}`"
          type="button"
          class="sheet-tab"
          :class="{ active: activeSheet === index }"
          @click="selectSheet(index)"
        >
          {{ sheet.title }}
        </button>
      </div>
      <div v-if="activeSheetUrl" class="sheet-panel">
        <div class="sheet-head">
          <button type="button" class="sheet-toggle" :aria-expanded="sheetImageOpen" @click="toggleSheetImage">
            <span>材料图片</span>
          </button>
          <button
            type="button"
            class="item-box"
            :class="{ on: isSheetSelected(activeSheet) }"
            :aria-label="isSheetSelected(activeSheet) ? '取消选择材料图片' : '选择材料图片'"
            @click="toggleSheetSelect(activeSheet)"
          >
            <Check v-if="isSheetSelected(activeSheet)" :size="12" />
          </button>
          <button type="button" class="part-chevron" :aria-label="sheetImageOpen ? '收起' : '展开'" @click="toggleSheetImage">
            <ChevronUp v-if="sheetImageOpen" :size="16" />
            <ChevronDown v-else :size="16" />
          </button>
        </div>
        <img
          v-if="sheetImageOpen"
          :src="activeSheetUrl"
          class="sheet-image"
          :alt="sheetTabs[activeSheet]?.title || ''"
        />
      </div>
      <template v-if="!hasSheetImages">
      <a-input v-model:value="keyword" allow-clear placeholder="输入搜索关键词" class="search" />
      <div v-if="outline" class="part-list">
        <section v-for="(part, partIndex) in visibleParts" :key="part.partIndex ?? partIndex" class="part-card">
          <div class="part-head">
            <button type="button" class="part-title" @click="togglePart(part.partIndex ?? partIndex)">
              {{ part.title }}
              <Check :size="16" class="part-check" />
            </button>
            <button
              type="button"
              class="item-box"
              :class="{
                on: partCheckState(part, partIndex) === 'all',
                partial: partCheckState(part, partIndex) === 'some'
              }"
              :aria-label="partCheckState(part, partIndex) === 'all' ? `取消全选${part.title}` : `全选${part.title}`"
              @click="togglePartSelect(part, partIndex)"
            >
              <Check v-if="partCheckState(part, partIndex) === 'all'" :size="12" />
              <span v-else-if="partCheckState(part, partIndex) === 'some'" class="partial-mark" />
            </button>
            <button type="button" class="part-chevron" :aria-label="isPartOpen(part.partIndex ?? partIndex) ? '收起' : '展开'" @click="togglePart(part.partIndex ?? partIndex)">
              <ChevronUp v-if="isPartOpen(part.partIndex ?? partIndex)" :size="16" />
              <ChevronDown v-else :size="16" />
            </button>
          </div>
          <div v-if="isPartOpen(part.partIndex ?? partIndex)" class="part-items">
            <div v-for="group in part.groups" :key="groupKey(part.partIndex, group.groupIndex)" class="group-block">
              <div v-if="group.title" class="group-head">
                <button type="button" class="group-title" @click="toggleGroup(part.partIndex, group.groupIndex)">
                  {{ group.title }}
                </button>
                <button
                  type="button"
                  class="item-box"
                  :class="{
                    on: groupCheckState(part.partIndex, group) === 'all',
                    partial: groupCheckState(part.partIndex, group) === 'some'
                  }"
                  :aria-label="groupCheckState(part.partIndex, group) === 'all' ? `取消全选${group.title}` : `全选${group.title}`"
                  @click="toggleGroupSelect(part.partIndex, group)"
                >
                  <Check v-if="groupCheckState(part.partIndex, group) === 'all'" :size="12" />
                  <span v-else-if="groupCheckState(part.partIndex, group) === 'some'" class="partial-mark" />
                </button>
                <button
                  type="button"
                  class="part-chevron"
                  :aria-label="isGroupOpen(part.partIndex, group.groupIndex) ? '收起' : '展开'"
                  @click="toggleGroup(part.partIndex, group.groupIndex)"
                >
                  <ChevronUp v-if="isGroupOpen(part.partIndex, group.groupIndex)" :size="16" />
                  <ChevronDown v-else :size="16" />
                </button>
              </div>
              <p v-if="group.title && group.content && isGroupOpen(part.partIndex, group.groupIndex)" class="item-content group-content">
                {{ group.content }}
              </p>
              <div v-if="!group.title || isGroupOpen(part.partIndex, group.groupIndex)" :class="{ nested: !!group.title }">
                <div
                  v-for="item in group.items"
                  :key="itemKey(part.partIndex, group.groupIndex, item.itemIndex)"
                  class="item-block"
                >
                  <div class="item-row">
                    <button
                      type="button"
                      class="item-title"
                      @click="toggleItem(part.partIndex, group.groupIndex, item.itemIndex)"
                    >
                      {{ item.title }}
                    </button>
                    <button
                      type="button"
                      class="item-box"
                      :class="{ on: selectedIds.includes(itemKey(part.partIndex, group.groupIndex, item.itemIndex)) }"
                      :aria-label="selectedIds.includes(itemKey(part.partIndex, group.groupIndex, item.itemIndex)) ? '取消选择' : '选择条目'"
                      @click="toggleSelect(itemKey(part.partIndex, group.groupIndex, item.itemIndex))"
                    >
                      <Check v-if="selectedIds.includes(itemKey(part.partIndex, group.groupIndex, item.itemIndex))" :size="12" />
                    </button>
                    <ChevronDown
                      :size="16"
                      class="item-chevron"
                      :class="{ open: isItemOpen(part.partIndex, group.groupIndex, item.itemIndex) }"
                      @click="toggleItem(part.partIndex, group.groupIndex, item.itemIndex)"
                    />
                  </div>
                  <p v-if="isItemOpen(part.partIndex, group.groupIndex, item.itemIndex)" class="item-content">
                    {{ item.content || '该条目没有正文' }}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>
        <a-empty v-if="!visibleParts.length" description="没有匹配的段落" />
      </div>
      <a-empty v-else description="该文件还没有识别结果，请重新上传" />
      </template>
    </div>
  </div>
</template>

<style scoped lang="less">
.admin-platform-page {
  min-height: 100%;
  background: var(--gray-0);
}

.outline-head {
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

.outline-toolbar {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  margin-top: 12px;

  h1 {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    text-align: center;
  }

  .ant-btn-primary {
    justify-self: end;
  }
}

.page-body {
  padding: 20px var(--page-padding) 40px;
}

.sheet-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.sheet-tab {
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

.sheet-panel {
  width: min(960px, 100%);
  margin-bottom: 20px;
  overflow: hidden;
  border: 1px solid var(--gray-150);
  border-radius: 4px;
  background: var(--gray-0);
}

.sheet-head {
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
}

.sheet-toggle {
  padding: 12px 0;
  border: none;
  background: none;
  color: var(--gray-1000);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}

.sheet-image {
  display: block;
  width: 100%;
  border-top: 1px solid var(--gray-150);
}

.search {
  width: min(320px, 100%);
  margin-bottom: 20px;
}

.part-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.part-card {
  overflow: hidden;
  border: 1px solid var(--gray-150);
  border-radius: 4px;
  background: var(--gray-0);
}

.part-head {
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
  background: var(--gray-0);
}

.part-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 14px 0;
  border: none;
  background: none;
  color: var(--gray-1000);
  font-size: 15px;
  text-align: left;
  cursor: pointer;
}

.part-chevron {
  display: inline-flex;
  padding: 0;
  border: none;
  background: none;
  color: var(--gray-700);
  cursor: pointer;
}

.part-check {
  color: var(--main-color);
}

.part-items {
  border-top: 1px solid var(--gray-100);
}

.group-head {
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: center;
  gap: 12px;
  padding: 0 16px 0 32px;
  border-top: 1px solid var(--gray-50);
}

.group-title {
  padding: 14px 0;
  border: none;
  background: none;
  color: var(--gray-1000);
  font-size: 14px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}

.group-content {
  padding-left: 32px;
}

.nested .item-row {
  padding-left: 48px;
}

.item-row {
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
  border-top: 1px solid var(--gray-50);
}

.item-title {
  padding: 14px 0;
  border: none;
  background: none;
  color: var(--gray-900);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}

.item-box {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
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

  &.partial {
    border-color: var(--main-color);
  }
}

.partial-mark {
  width: 8px;
  height: 2px;
  background: var(--main-color);
}

.item-chevron {
  color: var(--gray-500);
  cursor: pointer;

  &.open {
    transform: rotate(180deg);
  }
}

.item-content {
  margin: 0;
  padding: 0 16px 14px 0;
  color: var(--gray-700);
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.nested .item-content {
  padding-left: 48px;
}

.item-content.group-content {
  padding-left: 32px;
}
</style>
