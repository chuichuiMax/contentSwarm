<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { encyclopediaApi } from '@/apis/encyclopedia_api'
import { assetUrl } from '@/utils/assetUrl'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const title = ref('')
const parts = ref([])
const sheets = ref([])
const sharer = ref({ name: '', role: '', phone: '' })
const openItems = ref([])

const showEncyclopediaBrand = computed(() => parts.value.length > 0)

function itemKey(partIndex, groupIndex, itemIndex) {
  return `${partIndex}-${groupIndex}-${itemIndex}`
}

function sheetPath(url) {
  return String(url || '').split('?')[0].split('#')[0]
}

function isImageSheet(url) {
  const path = sheetPath(url)
  return path.startsWith('/public/') ? /\.(png|jpe?g|webp)$/i.test(path) : /\.(png|jpe?g|webp)$/i.test(path)
}

function sheetKind(sheet) {
  const kind = String(sheet?.kind || '').toLowerCase()
  if (kind === 'image' || kind === 'video' || kind === 'pdf' || kind === 'link') return kind
  const path = sheetPath(sheet?.url)
  if (/\.(mp4|mov|webm)$/i.test(path)) return 'video'
  if (/\.pdf$/i.test(path)) return 'pdf'
  if (isImageSheet(sheet?.url)) return 'image'
  return 'link'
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
    const outline = data.outline && typeof data.outline === 'object' ? data.outline : {}
    title.value = data.title || outline.title || '鸿扬百科'
    parts.value = Array.isArray(data.parts) && data.parts.length
      ? data.parts
      : (Array.isArray(outline.parts) ? outline.parts : [])
    // 兼容旧接口只把图片放在 outline.sheets、顶层 sheets 为空的情况
    sheets.value = Array.isArray(data.sheets) && data.sheets.length
      ? data.sheets
      : (Array.isArray(outline.sheets) ? outline.sheets : [])
    sharer.value = data.sharer || outline.sharer || { name: '', role: '', phone: '' }
    document.title = title.value
  } catch (err) {
    error.value = err?.message || '分享不存在或已失效'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <main class="h5-page">
    <p v-if="loading" class="h5-state">正在打开…</p>
    <p v-else-if="error" class="h5-state">{{ error }}</p>
    <article v-else>
      <header class="h5-head">
        <p v-if="showEncyclopediaBrand">鸿扬百科</p>
        <h1>{{ title }}</h1>
      </header>
      <section v-if="sheets.length" class="h5-sheets">
        <template v-for="(sheet, index) in sheets" :key="index">
          <figure v-if="sheetKind(sheet) === 'image'">
            <img :src="assetUrl(sheet.url)" :alt="sheet.title || '材料图片'" />
            <figcaption>{{ sheet.title || '材料图片' }}</figcaption>
          </figure>
          <figure v-else-if="sheetKind(sheet) === 'video'">
            <video controls playsinline preload="metadata" :src="assetUrl(sheet.url)" />
            <figcaption>{{ sheet.title || '材料视频' }}</figcaption>
          </figure>
          <figure v-else-if="sheetKind(sheet) === 'pdf'" class="h5-pdf-sheet">
            <iframe :src="assetUrl(sheet.url)" :title="sheet.title || 'PDF'" />
            <figcaption>{{ sheet.title || 'PDF 文档' }}</figcaption>
            <p class="h5-pdf-open">
              <a :href="assetUrl(sheet.url)" target="_blank" rel="noopener noreferrer">打开 PDF</a>
            </p>
          </figure>
          <p v-else class="h5-link">
            <a :href="sheet.url" target="_blank" rel="noopener noreferrer">{{ sheet.title || sheet.url }}</a>
          </p>
        </template>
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
  </main>
</template>

<style scoped lang="less">
.h5-page {
  min-height: 100vh;
  background: #f6f7f9;
  color: #1f2329;
}

.h5-state {
  margin: 0;
  padding: 48px 20px;
  text-align: center;
  color: #646a73;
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
}

.h5-sheets {
  margin: 12px 12px 0;
  overflow: hidden;
  border-radius: 10px;
  background: #fff;

  figure {
    margin: 0;
  }

  figure + figure,
  .h5-link + figure,
  figure + .h5-link,
  .h5-link + .h5-link {
    border-top: 8px solid #f6f7f9;
  }

  .h5-link {
    margin: 0;
    padding: 16px;
    font-size: 15px;

    a {
      color: #1677ff;
      word-break: break-all;
    }
  }

  img,
  video {
    display: block;
    width: 100%;
  }

  .h5-pdf-sheet iframe {
    display: block;
    width: 100%;
    height: min(72vh, 640px);
    border: 0;
    background: #f6f7f9;
  }

  .h5-pdf-open {
    margin: 0;
    padding: 0 16px 14px;
    font-size: 14px;

    a {
      color: #1677ff;
    }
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
