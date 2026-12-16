<script setup>
import { ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { estateBuildingApi } from '@/apis/estate_building_api'

const props = defineProps({
  open: { type: Boolean, default: false },
  query: { type: Object, default: null }
})

const emit = defineEmits(['update:open'])

const loading = ref(false)
const profile = ref(null)

async function load() {
  const q = props.query
  if (!q?.name) {
    profile.value = null
    return
  }
  loading.value = true
  try {
    const data = await estateBuildingApi.getDesignerInfo({
      name: q.name,
      store: q.store || ''
    })
    profile.value = data?.designer || null
  } catch (err) {
    profile.value = null
    message.error(err?.message || '加载设计师资料失败')
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.open, props.query?.name, props.query?.store],
  ([open]) => {
    if (open) void load()
    else profile.value = null
  }
)

function close() {
  emit('update:open', false)
}

function experienceText(item) {
  if (item?.experience_years) return `${item.experience_years}年`
  if (item?.cynx) return `${item.cynx}年起`
  return ''
}

function caseTitle(item) {
  return item?.loupan || item?.title || '案例'
}

function caseSubtitle(item) {
  if (item?.subtitle) return item.subtitle
  const parts = []
  const loupan = caseTitle(item)
  if (loupan) parts.push(loupan)
  if (item?.huxing) parts.push(item.huxing)
  if (item?.ztmianji) parts.push(`${item.ztmianji}m²`)
  if (item?.fengge) parts.push(item.fengge)
  return parts.join(' - ')
}

function caseThumb(item) {
  return item?.thumb || item?.image || item?.pics?.[0]?.url || ''
}

function caseKey(item, index) {
  return item?.id != null ? String(item.id) : `case-${index}`
}
</script>

<template>
  <a-modal
    :open="open"
    :title="profile?.title || query?.name || '设计师'"
    width="920px"
    :footer="null"
    destroy-on-close
    class="designer-profile-modal"
    @cancel="close"
  >
    <a-spin :spinning="loading">
      <div v-if="profile" class="designer-profile">
        <div class="profile-main">
          <img v-if="profile.thumb" :src="profile.thumb" :alt="profile.title" class="profile-thumb" />
          <div class="profile-body">
            <h3 class="profile-name">
              <span>{{ profile.title }}</span>
              <small v-if="profile.level_name">{{ profile.level_name }}</small>
            </h3>
            <ul class="profile-meta">
              <li v-if="profile.school"><span>毕业院校：</span>{{ profile.school }}</li>
              <li v-if="experienceText(profile)"><span>从业时间：</span>{{ experienceText(profile) }}</li>
              <li v-if="profile.fengge"><span>擅长风格：</span>{{ profile.fengge }}</li>
              <li v-if="profile.store_name"><span>所属门店：</span>{{ profile.store_name }}</li>
              <li v-if="profile.sjln"><span>设计理念：</span>{{ profile.sjln }}</li>
            </ul>
            <div
              v-if="profile.content"
              class="profile-content"
              v-html="profile.content"
            />
          </div>
        </div>

        <section class="profile-cases">
          <h4>精选案例</h4>
          <div v-if="profile.cases?.length" class="case-grid">
            <a
              v-for="(item, index) in profile.cases"
              :key="caseKey(item, index)"
              class="case-card"
              :href="item.url || profile.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <img v-if="caseThumb(item)" :src="caseThumb(item)" :alt="caseTitle(item)" loading="lazy" />
              <div class="case-copy">
                <div class="case-title-row">
                  <strong>{{ caseTitle(item) }}</strong>
                  <span class="case-arrow" aria-hidden="true">→</span>
                </div>
                <small>{{ caseSubtitle(item) }}</small>
              </div>
            </a>
          </div>
          <div v-else class="case-fallback">
            <p>官网接口暂未返回案例列表，可到设计师主页查看精选案例。</p>
            <a v-if="profile.url" :href="profile.url" target="_blank" rel="noopener noreferrer">打开官网设计师页</a>
          </div>
        </section>
      </div>
      <p v-else-if="!loading" class="empty-tip">暂无设计师资料</p>
    </a-spin>
  </a-modal>
</template>

<style scoped lang="less">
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
  line-height: 1.3;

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
  color: var(--gray-700);

  span {
    color: var(--gray-900);
    font-weight: 500;
  }
}

.profile-content {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px dashed var(--gray-200);
  color: var(--gray-700);
  line-height: 1.7;
}

.profile-cases h4 {
  margin: 0 0 16px;
  font-size: 18px;
  font-weight: 600;
  border-bottom: 2px solid var(--error-500);
  display: inline-block;
  padding-bottom: 6px;
}

.case-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.case-card {
  display: block;
  color: inherit;
  background: var(--gray-0);
  border: 1px solid var(--gray-150);
  border-radius: 8px;
  overflow: hidden;
  text-decoration: none;

  img {
    width: 100%;
    aspect-ratio: 4/3;
    object-fit: cover;
    display: block;
  }

  .case-copy {
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;

    .case-title-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }

    strong {
      font-size: 15px;
      color: var(--gray-900);
      font-weight: 600;
    }

    .case-arrow {
      flex-shrink: 0;
      color: var(--gray-400);
      font-size: 16px;
      line-height: 1;
    }

    small {
      color: var(--gray-500);
      line-height: 1.45;
      font-size: 13px;
    }
  }
}

.case-fallback {
  padding: 20px;
  background: var(--gray-25);
  border-radius: 8px;
  color: var(--gray-600);
}

.empty-tip {
  text-align: center;
  color: var(--gray-500);
  padding: 24px 0;
}
</style>