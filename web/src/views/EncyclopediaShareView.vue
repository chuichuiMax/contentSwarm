<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { assetUrl } from '@/utils/assetUrl'
import ImageTapPreview from '@/components/shared/ImageTapPreview.vue'
import { useImageTapPreview } from '@/composables/useImageTapPreview'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const title = ref('')
const parts = ref([])
const sheets = ref([])
const sheetGroups = ref([])
const unitGallery = ref(null)
const sharer = ref({ name: '', role: '', phone: '' })
const hideBrand = ref(false)
const shareKind = ref('')
const openItems = ref([])
const { previewOpen, previewSrc, previewAlt, openImagePreview } = useImageTapPreview()

const isUnitGallery = computed(
  () =>
    shareKind.value === 'unit_gallery'
    || Boolean(unitGallery.value)
    || (hideBrand.value && sheetGroups.value.length > 0)
)

const unitPageTitle = computed(() => {
  const unit = unitGallery.value
  if (!unit) return title.value
  const name = unit.building_name || ''
  const area = unit.area || ''
  if (name && area) return `${name}建面${area.replace(/㎡$/, '')}㎡`
  return title.value || name
})

const heroSheet = computed(() => {
  const groups = sheetGroups.value
  const effect = groups.find((g) => g.label === '效果图')
  if (effect?.sheets?.length) return effect.sheets[0]
  for (const group of groups) {
    if (group.sheets?.length) return group.sheets[0]
  }
  return sheets.value[0] || null
})

const heroTitle = computed(() => {
  const unit = unitGallery.value
  const name = unit?.building_name || ''
  const area = unit?.area || ''
  if (name && area) return `${name} · ${area}`
  return unitPageTitle.value
})

const heroSubtitle = computed(() => {
  const unit = unitGallery.value
  if (unit?.hero_caption) return unit.hero_caption
  const layout = unit?.layout
  const hero = heroSheet.value
  const effectGroup = sheetGroups.value.find((g) => g.label === '效果图')
  const fromEffect = effectGroup?.sheets?.some((s) => s.url === hero?.url)
  const kind = fromEffect ? '实景首图' : (hero?.title || '图片')
  return layout ? `${layout} · ${kind}` : kind
})

const heroImageSrc = computed(() => (heroSheet.value ? assetUrl(heroSheet.value.url) : ''))

const displaySheetGroups = computed(() => {
  const skipUrl = heroSheet.value?.url
  if (!skipUrl) return sheetGroups.value
  return sheetGroups.value
    .map((group) => ({
      ...group,
      sheets: (group.sheets || []).filter((sheet) => sheet.url !== skipUrl)
    }))
    .filter((group) => group.sheets?.length)
})

function openHeroPreview() {
  const hero = heroSheet.value
  if (!hero) return
  openImagePreview(assetUrl(hero.url), hero.title || '封面图')
}

function sheetTypeCaption(sheet, groupLabel) {
  const typeLabel = sheet?.material_type || groupLabel || ''
  const name = (sheet?.title || '').trim()
  const generic = new Set(['图片', '材料图片'])
  if (!typeLabel) return name || '材料图片'
  if (!name || generic.has(name) || name === typeLabel) return typeLabel
  return `${typeLabel} · ${name}`
}

function itemKey(partIndex, groupIndex, itemIndex) {
  return `${partIndex}-${groupIndex}-${itemIndex}`
}

function toggleItem(partIndex, groupIndex, itemIndex) {
  const key = itemKey(partIndex, groupIndex, itemIndex)
  openItems.value = openItems.value.includes(key)
    ? openItems.value.filter((item) => item !== key)
    : [...openItems.value, key]
}

onMounted(async () => {
  try {
    const data = await encyclopediaApi.getShare(String(route.params.shareId || ''))
    title.value = data.title || '鸿扬百科'
    parts.value = data.parts || []
    sheets.value = Array.isArray(data.sheets) ? data.sheets : []
    sheetGroups.value = Array.isArray(data.sheet_groups) ? data.sheet_groups : []
    unitGallery.value = data.unit_gallery || null
    sharer.value = data.sharer || { name: '', role: '', phone: '' }
    hideBrand.value = Boolean(data.hide_brand)
    shareKind.value = data.share_kind || ''
    const unit = unitGallery.value
    if (unit?.building_name && unit?.area) {
      document.title = `${unit.building_name}建面${String(unit.area).replace(/㎡$/, '')}㎡`
    } else {
      document.title = title.value
    }
  } catch (err) {
    error.value = err?.message || '分享不存在或已失效'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <main class="h5-page" :class="{ 'h5-page--unit': isUnitGallery && !loading && !error }">
    <p v-if="loading" class="h5-state">正在打开…</p>
    <p v-else-if="error" class="h5-state">{{ error }}</p>
  <article v-else-if="isUnitGallery" class="unit-share">
    <header class="unit-top">
      <h1>{{ unitPageTitle }}</h1>
    </header>
    <section
      v-if="heroSheet"
      class="unit-hero previewable"
      role="button"
      tabindex="0"
      aria-label="点击放大查看封面图"
      @click="openHeroPreview"
      @keydown.enter.prevent="openHeroPreview"
    >
      <img :src="heroImageSrc" :alt="heroSheet.title || '封面图'" draggable="false">
      <div class="unit-hero-copy">
        <strong>{{ heroTitle }}</strong>
        <span>{{ heroSubtitle }}</span>
      </div>
    </section>
    <section v-if="unitGallery" class="unit-basic">
      <h2>基本信息</h2>
      <ul>
        <li v-if="unitGallery.building_name">
          <span>楼盘名称</span><strong>{{ unitGallery.building_name }}</strong>
        </li>
        <li v-if="unitGallery.area">
          <span>面积</span><strong>{{ unitGallery.area }}</strong>
        </li>
        <li v-if="unitGallery.layout">
          <span>户型</span><strong>{{ unitGallery.layout }}</strong>
        </li>
        <li v-if="unitGallery.folder_name">
          <span>户号</span><strong>{{ unitGallery.folder_name }}</strong>
        </li>
      </ul>
    </section>
    <section v-for="(group, groupIndex) in displaySheetGroups" :key="groupIndex" class="unit-group">
      <figure
        v-for="(sheet, index) in group.sheets"
        :key="index"
        class="unit-figure previewable"
        role="button"
        tabindex="0"
        :aria-label="`点击放大查看${group.label}`"
        @click="openImagePreview(assetUrl(sheet.url), sheetTypeCaption(sheet, group.label))"
        @keydown.enter.prevent="openImagePreview(assetUrl(sheet.url), sheetTypeCaption(sheet, group.label))"
      >
        <p class="unit-type-above">{{ group.label }}</p>
        <img
          :src="assetUrl(sheet.url)"
          :alt="sheetTypeCaption(sheet, group.label)"
          draggable="false"
        >
      </figure>
    </section>
    <footer v-if="sharer.name || sharer.phone" class="h5-sharer">
      <div class="h5-row">
        <span>{{ sharer.role || '分享人' }}</span>
        <strong>{{ sharer.name }}</strong>
      </div>
      <div v-if="sharer.phone" class="h5-row">
        <span>联系方式</span>
        <a class="h5-phone" :href="`tel:${sharer.phone}`">{{ sharer.phone }}<em>拨打</em></a>
      </div>
    </footer>
  </article>
  <article v-else>
    <header class="h5-head" :class="{ 'no-brand': hideBrand }">
      <p v-if="!hideBrand">鸿扬百科</p>
      <h1>{{ title }}</h1>
    </header>
    <section v-if="sheets.length" class="h5-sheets">
      <figure v-for="(sheet, index) in sheets" :key="index">
        <img
          :src="assetUrl(sheet.url)"
          :alt="sheet.title || '材料图片'"
          class="previewable"
          @click="openImagePreview(assetUrl(sheet.url), sheet.title)"
        />
        <figcaption>{{ sheetTypeCaption(sheet, sheet.material_type || '') }}</figcaption>
      </figure>
    </section>
    <section v-for="(part, partIndex) in parts" :key="partIndex" class="h5-part">
      <h2>{{ part.title }}</h2>
      <template v-if="part.groups?.length">
        <div v-for="(group, groupIndex) in part.groups" :key="groupIndex" class="h5-group">
          <h3>{{ group.title }}</h3>
          <p v-if="group.content" class="h5-advantage">{{ group.content }}</p>
          <div v-for="(item, itemIndex) in group.items" :key="itemIndex" class="h5-item">
            <button type="button" @click="toggleItem(partIndex, groupIndex, itemIndex)">
              {{ item.title }}
            </button>
            <p v-if="openItems.includes(itemKey(partIndex, groupIndex, itemIndex))">{{ item.content || '该条目没有正文' }}</p>
          </div>
        </div>
      </template>
      <template v-else>
        <div v-for="(item, itemIndex) in part.items" :key="itemIndex" class="h5-item">
          <button type="button" @click="toggleItem(partIndex, 0, itemIndex)">
            {{ item.title }}
          </button>
          <p v-if="openItems.includes(itemKey(partIndex, 0, itemIndex))">{{ item.content || '该条目没有正文' }}</p>
        </div>
      </template>
    </section>
    <footer v-if="sharer.name || sharer.phone" class="h5-sharer">
      <div class="h5-row">
        <span>{{ sharer.role || '分享人' }}</span>
        <strong>{{ sharer.name }}</strong>
      </div>
      <div v-if="sharer.phone" class="h5-row">
        <span>联系方式</span>
        <a class="h5-phone" :href="`tel:${sharer.phone}`">{{ sharer.phone }}<em>拨打</em></a>
      </div>
    </footer>
  </article>
    <ImageTapPreview v-model:open="previewOpen" :src="previewSrc" :alt="previewAlt" />
  </main>
</template>

<style scoped lang="less">
.h5-page {
  min-height: 100vh;
  background: #f6f7f9;
  color: #1f2329;

  &--unit {
    max-width: 480px;
    margin: 0 auto;
  }
}

:deep(.previewable) {
  cursor: zoom-in;
}

.h5-state {
  margin: 0;
  padding: 48px 20px;
  text-align: center;
  color: #646a73;
}

.unit-share {
  padding-bottom: 16px;
}

.unit-top {
  padding: 16px 16px 10px;
  background: #fff;

  h1 {
    margin: 0;
    font-size: 20px;
    line-height: 1.4;
    font-weight: 600;
  }
}

.unit-hero {
  position: relative;
  margin: 8px 12px 0;
  overflow: hidden;
  border: 0;
  padding: 0;
  border-radius: 12px;
  background: #e8eaee;
  cursor: zoom-in;
  text-align: left;
  width: calc(100% - 24px);

  img {
    display: block;
    width: 100%;
    aspect-ratio: 16 / 10;
    object-fit: cover;
    pointer-events: none;
  }
}

.unit-hero-copy {
  position: absolute;
  inset: auto 0 0 0;
  padding: 28px 14px 14px;
  background: linear-gradient(180deg, rgb(0 0 0 / 0%) 0%, rgb(0 0 0 / 62%) 100%);
  color: #fff;
  pointer-events: none;

  strong {
    display: block;
    font-size: 17px;
    line-height: 1.35;
  }

  span {
    display: block;
    margin-top: 6px;
    font-size: 13px;
    opacity: 0.92;
  }
}

.unit-basic {
  margin: 12px 12px 0;
  padding: 14px 16px;
  border-radius: 12px;
  background: #fff;

  h2 {
    margin: 0 0 12px;
    font-size: 16px;
    font-weight: 600;
  }

  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 0;
    font-size: 14px;
    color: #646a73;

    & + li {
      border-top: 1px solid #f0f1f3;
    }

    strong {
      color: #1f2329;
      font-weight: 500;
      text-align: right;
    }
  }
}

.unit-group {
  margin: 16px 12px 0;

  .unit-figure {
    margin: 0 0 16px;
    overflow: hidden;
    border: 0;
    padding: 0;
    background: transparent;
    cursor: zoom-in;
    text-align: left;
    width: 100%;
  }

  .unit-type-above {
    pointer-events: none;
    margin: 0 0 10px;
    padding: 0 4px;
    font-size: 18px;
    font-weight: 600;
    line-height: 1.35;
    color: #1f2329;
  }

  img {
    display: block;
    width: 100%;
    border-radius: 12px;
    background: #fff;
    pointer-events: none;
  }
}

.h5-head {
  padding: 28px 20px 8px;
  background: #fff;

  p {
    margin: 0 0 8px;
    color: #3370ff;
    font-size: 13px;
  }

  h1 {
    margin: 0;
    font-size: 22px;
    line-height: 1.4;
  }

  &.no-brand {
    padding-top: 20px;
  }
}

.h5-sheets {
  margin: 12px 12px 0;
  overflow: hidden;
  border-radius: 10px;
  background: #fff;

  figure {
    margin: 0;
  }

  figure + figure {
    border-top: 8px solid #f6f7f9;
  }

  img {
    display: block;
    width: 100%;
  }

  figcaption {
    padding: 10px 16px 14px;
    color: #4e5969;
    font-size: 13px;
  }
}

.h5-part {
  margin: 12px 12px 0;
  overflow: hidden;
  border-radius: 10px;
  background: #fff;

  h2 {
    margin: 0;
    padding: 14px 16px;
    border-bottom: 1px solid #eef0f3;
    font-size: 16px;
  }
}

.h5-group {
  border-top: 1px solid #f4f5f7;

  h3 {
    margin: 0;
    padding: 14px 16px 6px;
    font-size: 15px;
  }
}

.h5-advantage {
  margin: 0;
  padding: 0 16px 10px;
  color: #4e5969;
  font-size: 13px;
  line-height: 1.7;
}

.h5-item {
  border-top: 1px solid #f4f5f7;

  button {
    width: 100%;
    padding: 14px 16px;
    border: 0;
    background: transparent;
    color: #1f2329;
    font-size: 15px;
    text-align: left;
  }

  p {
    margin: 0;
    padding: 0 16px 14px;
    color: #4e5969;
    font-size: 14px;
    line-height: 1.7;
    white-space: pre-wrap;
  }
}

.h5-sharer {
  margin: 12px;
  overflow: hidden;
  border-radius: 10px;
  background: #fff;
}

.h5-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px;
  font-size: 16px;

  & + & {
    border-top: 1px solid #f4f5f7;
  }
}

.h5-phone {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: #3370ff;
  text-decoration: none;

  em {
    padding: 2px 10px;
    border: 1px solid #3370ff;
    border-radius: 14px;
    font-style: normal;
    font-size: 13px;
  }
}
</style>