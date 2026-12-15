<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { estateBuildingApi } from '@/apis/estate_building_api'
import ModalTitleShare from '@/components/admin/ModalTitleShare.vue'
import { copyTextToClipboard } from '@/utils/clipboard'
import { buildDesignerShareUrl } from '@/utils/estateShareLinks'
import { message } from 'ant-design-vue'

const route = useRoute()
const loading = ref(true)
const profile = ref(null)

const pageTitle = computed(() => profile.value?.title || String(route.query.name || '设计师'))

function experienceText(item) {
  if (item?.experience_years) return `${item.experience_years}年`
  if (item?.cynx) return `${item.cynx}年起`
  return ''
}

function caseSubtitle(item) {
  const area = String(item?.ztmianji || '').trim()
  const parts = [item?.loupan, item?.huxing, area ? `${area}㎡` : '', item?.fengge]
    .map((part) => String(part || '').trim())
    .filter(Boolean)
  if (parts.length) return parts.join(' - ')
  return String(item?.subtitle || item?.desc || '').trim()
}

async function load() {
  const name = String(route.query.name || '').trim()
  if (!name) {
    profile.value = null
    loading.value = false
    return
  }
  loading.value = true
  try {
    const data = await estateBuildingApi.getDesignerInfoPublic({
      name,
      store: String(route.query.store || '').trim()
    })
    profile.value = data?.designer || null
    document.title = pageTitle.value
  } catch {
    profile.value = null
  } finally {
    loading.value = false
  }
}

async function shareLink() {
  const url = buildDesignerShareUrl(
    { name: route.query.name, store: route.query.store },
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
  <div class="designer-share-page">
    <header class="share-header">
      <ModalTitleShare :title="pageTitle" @share="shareLink" />
    </header>
    <a-spin :spinning="loading" class="share-body">
      <div v-if="profile" class="designer-profile">
        <div class="profile-main">
          <img v-if="profile.thumb" :src="profile.thumb" :alt="profile.title" class="profile-thumb" />
          <div class="profile-body">
            <h1 class="profile-name">
              <span>{{ profile.title }}</span>
              <small v-if="profile.level_name">{{ profile.level_name }}</small>
            </h1>
            <ul class="profile-meta">
              <li v-if="profile.school"><span>毕业院校：</span>{{ profile.school }}</li>
              <li v-if="experienceText(profile)"><span>从业时间：</span>{{ experienceText(profile) }}</li>
              <li v-if="profile.fengge"><span>擅长风格：</span>{{ profile.fengge }}</li>
              <li v-if="profile.store_name"><span>所属门店：</span>{{ profile.store_name }}</li>
              <li v-if="profile.sjln"><span>设计理念：</span>{{ profile.sjln }}</li>
            </ul>
            <div v-if="profile.content" class="profile-content" v-html="profile.content" />
          </div>
        </div>
        <section class="profile-cases">
          <h2>精选案例</h2>
          <div v-if="profile.cases?.length" class="case-grid">
            <a
              v-for="(item, index) in profile.cases"
              :key="item.id ?? item.url ?? index"
              class="case-card"
              :href="item.url || profile.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <img v-if="item.thumb || item.image" :src="item.thumb || item.image" :alt="item.title || '案例封面'" loading="lazy" />
              <div class="case-copy">
                <strong>{{ item.title }}</strong>
                <small v-if="caseSubtitle(item)">{{ caseSubtitle(item) }}</small>
              </div>
            </a>
          </div>
          <p v-else class="empty-tip">官网暂未返回案例列表</p>
        </section>
      </div>
      <p v-else-if="!loading" class="empty-tip">暂无设计师资料</p>
    </a-spin>
  </div>
</template>

<style scoped lang="less">
.designer-share-page {
  min-height: 100vh;
  background: var(--gray-25);
  padding: 16px;
}

.share-header {
  max-width: 960px;
  margin: 0 auto 12px;
  padding: 12px 16px;
  background: var(--gray-0);
  border-radius: 8px;
  box-shadow: 0 1px 4px rgb(15 23 42 / 6%);
}

.share-body {
  display: block;
  max-width: 960px;
  margin: 0 auto;
  padding: 20px;
  background: var(--gray-0);
  border-radius: 8px;
}

.designer-profile {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.profile-main {
  display: grid;
  grid-template-columns: 240px 1fr;
  gap: 20px;
}

.profile-thumb {
  width: 100%;
  aspect-ratio: 1;
  object-fit: cover;
  background: var(--gray-100);
}

.profile-name {
  margin: 0 0 12px;
  font-size: 22px;

  small {
    margin-left: 8px;
    font-size: 14px;
    color: var(--gray-500);
    font-weight: normal;
  }

  span {
    color: var(--error-500);
  }
}

.profile-meta {
  margin: 0;
  padding: 0;
  list-style: none;
  line-height: 1.9;

  span {
    font-weight: 500;
  }
}

.profile-content {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px dashed var(--gray-200);
}

.profile-cases h2 {
  margin: 0 0 16px;
  font-size: 18px;
  border-bottom: 2px solid var(--error-500);
  display: inline-block;
  padding-bottom: 6px;
}

.case-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 16px;
}

.case-card {
  display: block;
  color: inherit;
  text-decoration: none;
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 4px 16px rgb(15 23 42 / 8%);

  img {
    width: 100%;
    aspect-ratio: 4/3;
    object-fit: cover;
    display: block;
  }

  .case-copy {
    padding: 12px;

    strong {
      display: block;
      font-size: 15px;
    }

    small {
      color: var(--gray-500);
      font-size: 12px;
    }
  }
}

.empty-tip {
  text-align: center;
  color: var(--gray-500);
  padding: 24px;
}
</style>