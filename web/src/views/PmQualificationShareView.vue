<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { estateBuildingApi } from '@/apis/estate_building_api'
import ModalTitleShare from '@/components/admin/ModalTitleShare.vue'
import ImageTapPreview from '@/components/shared/ImageTapPreview.vue'
import { useImageTapPreview } from '@/composables/useImageTapPreview'
import { copyTextToClipboard } from '@/utils/clipboard'
import { assetUrl } from '@/utils/assetUrl'
import { buildPmQualificationShareUrl } from '@/utils/estateShareLinks'
import { message } from 'ant-design-vue'

const route = useRoute()
const loading = ref(true)
const displayName = ref('')
const images = ref([])
const { previewOpen, previewSrc, previewAlt, openImagePreview } = useImageTapPreview()

const pageTitle = computed(() => {
  const name = displayName.value || String(route.query.title || '').trim()
  return name ? `${name} · 家装施工交付工程师证书` : '项目经理资质'
})

async function load() {
  const employeeId = String(route.query.employeeId || '').trim()
  if (!employeeId) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const data = await estateBuildingApi.getPmQualificationPublic(employeeId)
    displayName.value = data?.name || String(route.query.title || '').trim()
    const rows = Array.isArray(data?.images) ? data.images : []
    images.value = rows.map((url) => assetUrl(url)).filter(Boolean)
    document.title = pageTitle.value
  } catch {
    images.value = []
  } finally {
    loading.value = false
  }
}

async function shareLink() {
  const url = buildPmQualificationShareUrl(
    {
      employeeId: route.query.employeeId,
      title: displayName.value || route.query.title
    },
    window.location.origin
  )
  if (!url) return
  try {
    await copyTextToClipboard(url)
    message.success('分享链接已复制')
  } catch {
    message.warning('复制失败，请手动复制地址栏链接')
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="pm-share-page">
    <header class="share-header">
      <ModalTitleShare :title="pageTitle" @share="shareLink" />
    </header>
    <a-spin :spinning="loading" class="share-body">
      <div v-if="images.length" class="pm-qual-gallery">
        <img
          v-for="(src, index) in images"
          :key="index"
          :src="src"
          alt="项目经理资质证书"
          class="previewable"
          @click="openImagePreview(src, pageTitle)"
        />
      </div>
      <p v-else-if="!loading" class="empty-tip">暂无项目经理资质证书</p>
    </a-spin>
    <ImageTapPreview v-model:open="previewOpen" :src="previewSrc" :alt="previewAlt" />
  </div>
</template>

<style scoped lang="less">
.pm-share-page {
  min-height: 100vh;
  background: var(--gray-25);
  padding: 16px;
}

.share-header {
  max-width: 720px;
  margin: 0 auto 12px;
  padding: 12px 16px;
  background: var(--gray-0);
  border-radius: 8px;
}

.share-body {
  display: block;
  max-width: 720px;
  margin: 0 auto;
  padding: 16px;
  background: var(--gray-0);
  border-radius: 8px;
}

.pm-qual-gallery {
  display: flex;
  flex-direction: column;
  gap: 12px;

  img {
    width: 100%;
    border-radius: 8px;
    cursor: zoom-in;
    background: var(--gray-50);
  }
}

.empty-tip {
  text-align: center;
  color: var(--gray-500);
  padding: 24px;
}
</style>