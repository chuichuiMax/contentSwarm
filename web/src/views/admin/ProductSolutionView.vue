<script setup>
import { computed, onMounted, ref } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Plus, Search, Upload, X } from 'lucide-vue-next'
import PageHeader from '@/components/shared/PageHeader.vue'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle } from '@/utils/adminPlatformBundleSync'
import { PLAN_FILE_ACCEPT, openPlanFiles, planFileLabel, takePlanFile } from '@/utils/planFiles'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const keyword = ref('')
const estate = ref()
const rows = ref([])
const uploadOpen = ref(false)
const uploadEstate = ref(undefined)
/** @type {import('vue').Ref<({ id: string, name: string, kind: 'image' | 'video' } | null)[]>} */
const uploadSlots = ref([null, null])
const fileInput0 = ref(null)
const fileInput1 = ref(null)
const fileInputRefs = [fileInput0, fileInput1]
const buildings = ref([])
const uploading = ref(false)

const buildingOptions = computed(() =>
  buildings.value.map((building) => ({ label: building.name, value: building.name }))
)

const estateOptions = computed(() => {
  const names = [...buildings.value.map((building) => building.name), ...rows.value.map((row) => row.estate)]
  return [...new Set(names.filter(Boolean))].map((name) => ({ label: name, value: name }))
})

const buildingMeta = computed(() => {
  const map = new Map()
  for (const building of buildings.value) map.set(building.name, building)
  return map
})

const filtered = computed(() => {
  let list = [...rows.value]
  if (estate.value) list = list.filter((row) => row.estate === estate.value)
  const q = keyword.value.trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      [row.estate, row.fileName, row.layout, row.uploader].join(' ').toLowerCase().includes(q)
    )
  }
  return list
})

function load() {
  rows.value = adminPlatformStore.loadPlans()
}

async function loadBuildings() {
  try {
    const data = await estateBuildingApi.listBuildings()
    buildings.value = Array.isArray(data?.buildings) ? data.buildings : []
  } catch (err) {
    message.error(err?.message || '加载楼盘失败')
    buildings.value = []
  }
}

function persist() {
  adminPlatformStore.savePlans(rows.value)
}

function openUpload() {
  const selected = buildings.value.some((building) => building.name === estate.value) ? estate.value : undefined
  uploadEstate.value = selected
  uploadSlots.value = [null, null]
  uploadOpen.value = true
  loadBuildings()
}

function closeUpload() {
  uploadOpen.value = false
  uploadSlots.value = [null, null]
}

function pickFile(slotIndex) {
  if (uploadSlots.value[slotIndex]) return
  fileInputRefs[slotIndex].value?.click()
}

function onFileSelected(event, slotIndex) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const entry = takePlanFile(file)
  if (!entry) {
    message.warning('仅支持 Word、Excel、PDF')
    return
  }
  uploadSlots.value[slotIndex] = entry
}

function removeSlot(index) {
  uploadSlots.value[index] = null
}

async function submitUpload() {
  if (uploading.value) return
  if (!uploadEstate.value) {
    message.warning('请选择楼盘名称')
    return
  }
  const pickedFiles = uploadSlots.value.filter(Boolean)
  if (!pickedFiles.length) {
    message.warning('请上传 Word、Excel 或 PDF')
    return
  }
  uploading.value = true
  try {
    const uploaded = []
    for (const item of pickedFiles) {
      const saved = await estateBuildingApi.uploadPlanFile(item.file)
      uploaded.push({ name: saved.name || item.name, url: saved.url, kind: item.kind })
    }
    const meta = buildingMeta.value.get(uploadEstate.value)
    const id = rows.value.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0) + 1
    const uploader = userStore.user?.name || userStore.user?.username || '当前用户'
    rows.value.unshift({
      id,
      estate: uploadEstate.value,
      buildingId: meta?.id || '',
      province: meta?.province || '湖南省',
      city: meta?.city || '长沙市',
      district: meta?.district || '—',
      layout: '—',
      fileName: planFileLabel(uploaded),
      files: uploaded,
      fileUrl: uploaded[0].url,
      fileKinds: uploaded.map((item) => item.kind),
      state: '上传成功',
      uploader,
      uploadedAt: new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
    })
    persist()
    closeUpload()
    message.success('上传成功')
  } catch (err) {
    message.error(err?.message || '上传失败')
  } finally {
    uploading.value = false
  }
}

function viewPlan(record) {
  if (!openPlanFiles(record)) message.info('这条方案没有上传文件')
}

function remove(row) {
  Modal.confirm({
    title: '删除方案',
    content: `确认删除「${row.fileName}」？`,
    okType: 'danger',
    onOk: () => {
      rows.value = rows.value.filter((item) => item.id !== row.id)
      persist()
      message.success('已删除')
    }
  })
}

function stateColor(state) {
  return state === '上传成功' ? 'success' : 'error'
}

onMounted(async () => {
  await ensureAdminPlatformBundle()
  load()
  loadBuildings()
})
</script>

<template>
  <div class="admin-platform-page">
    <PageHeader title="整体产品方案" show-border>
      <template #actions>
        <a-button type="primary" @click="openUpload">
          <template #icon><Upload :size="16" /></template>
          上传方案
        </a-button>
      </template>
    </PageHeader>

    <div class="page-body">
      <div class="toolbar">
        <a-input v-model:value="keyword" allow-clear placeholder="搜索楼盘 / 文件名称" class="search">
          <template #prefix><Search :size="16" /></template>
        </a-input>
        <a-select
          v-model:value="estate"
          allow-clear
          show-search
          placeholder="全部关联楼盘"
          :options="estateOptions"
          class="estate"
        />
        <span class="hint">原型字段：关联楼盘、户型、PPT 文件、上传状态</span>
      </div>

      <a-table
        :data-source="filtered"
        row-key="id"
        :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
        :scroll="{ x: 1100 }"
      >
        <a-table-column title="序号" key="id" :width="64">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="关联楼盘" data-index="estate" key="estate" :width="140" />
        <a-table-column title="省" data-index="province" key="province" :width="88" />
        <a-table-column title="市" data-index="city" key="city" :width="88" />
        <a-table-column title="区/县" data-index="district" key="district" :width="100" />
        <a-table-column title="户型" data-index="layout" key="layout" :width="80" />
        <a-table-column title="文件名称" data-index="fileName" key="fileName" />
        <a-table-column title="状态" key="state" :width="100">
          <template #default="{ record }">
            <a-tag :color="stateColor(record.state)">{{ record.state }}</a-tag>
          </template>
        </a-table-column>
        <a-table-column title="上传人" data-index="uploader" key="uploader" :width="100" />
        <a-table-column title="上传时间" data-index="uploadedAt" key="uploadedAt" :width="170" />
        <a-table-column title="操作" key="action" fixed="right" :width="100">
          <template #default="{ record }">
            <a-button type="link" size="small" @click="viewPlan(record)">查看</a-button>
            <a-button type="link" size="small" danger @click="remove(record)">删除</a-button>
          </template>
        </a-table-column>
      </a-table>
    </div>

    <a-modal
      v-model:open="uploadOpen"
      title="上传整体产品方案"
      :footer="null"
      width="560px"
      destroy-on-close
      @cancel="closeUpload"
    >
      <div class="upload-form">
        <label class="upload-field">
          <span class="upload-label">楼盘名称</span>
          <a-select
            v-model:value="uploadEstate"
            show-search
            allow-clear
            placeholder="请输入楼盘推广名"
            :options="buildingOptions"
            class="estate-select"
          />
        </label>
        <div class="upload-field">
          <span class="upload-label required">上传 (Word / Excel / PDF)</span>
          <div class="upload-slots">
            <button
              v-for="index in 2"
              :key="index"
              type="button"
              class="upload-slot"
              :class="{ filled: uploadSlots[index - 1] }"
              @click="pickFile(index - 1)"
            >
              <template v-if="uploadSlots[index - 1]">
                <span class="slot-name" :title="uploadSlots[index - 1].name">{{ uploadSlots[index - 1].name }}</span>
                <span
                  class="slot-remove"
                  role="button"
                  tabindex="0"
                  @click.stop="removeSlot(index - 1)"
                >
                  <X :size="14" />
                </span>
              </template>
              <Plus v-else :size="28" class="slot-plus" />
            </button>
          </div>
          <input
            ref="fileInput0"
            type="file"
            :accept="PLAN_FILE_ACCEPT"
            class="hidden-input"
            @change="onFileSelected($event, 0)"
          >
          <input
            ref="fileInput1"
            type="file"
            :accept="PLAN_FILE_ACCEPT"
            class="hidden-input"
            @change="onFileSelected($event, 1)"
          >
          <p class="upload-hint">支持格式：Word (.doc/.docx) · Excel (.xls/.xlsx) · PDF (.pdf)</p>
        </div>
      </div>
      <div class="upload-modal-footer">
        <button type="button" class="footer-btn footer-btn--cancel" @click="closeUpload">取消</button>
        <button type="button" class="footer-btn footer-btn--ok" :disabled="uploading" @click="submitUpload">
          {{ uploading ? '上传中' : '确定' }}
        </button>
      </div>
    </a-modal>
  </div>
</template>

<style scoped lang="less">
.admin-platform-page {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  background: var(--gray-0);
}

.page-body {
  padding: 16px var(--page-padding) 40px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;

  .search {
    width: min(320px, 100%);
  }

  .estate {
    min-width: 180px;
  }

  .hint {
    margin-left: auto;
    color: var(--gray-500);
    font-size: 13px;
  }
}

.upload-form {
  display: flex;
  flex-direction: column;
  gap: 22px;
  padding: 8px 0 4px;
}

.upload-field {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.upload-hint {
  margin: 0;
  color: var(--gray-500);
  font-size: 13px;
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

.estate-select {
  width: 100%;
}

.upload-slots {
  display: flex;
  gap: 16px;
}

.upload-slot {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96px;
  height: 96px;
  padding: 8px;
  border: 1px dashed var(--gray-300);
  border-radius: 4px;
  background: var(--gray-0);
  color: var(--gray-400);
  cursor: pointer;
  transition:
    border-color 0.2s ease,
    color 0.2s ease;

  &:hover {
    border-color: var(--main-400);
    color: var(--main-500);
  }

  &.filled {
    border-style: solid;
    border-color: var(--gray-200);
    cursor: default;

    &:hover {
      border-color: var(--gray-200);
      color: var(--gray-400);
    }
  }
}

.slot-plus {
  stroke-width: 1.25;
}

.slot-name {
  display: -webkit-box;
  overflow: hidden;
  max-width: 100%;
  font-size: 11px;
  line-height: 1.35;
  text-align: center;
  color: var(--gray-700);
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
}

.slot-remove {
  position: absolute;
  top: 4px;
  right: 4px;
  display: flex;
  padding: 2px;
  border-radius: 4px;
  color: var(--gray-500);
  cursor: pointer;

  &:hover {
    background: var(--gray-50);
    color: var(--color-error-600);
  }
}

.hidden-input {
  display: none;
}

.upload-modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 28px;
  padding-top: 8px;
}

.footer-btn {
  min-width: 88px;
  height: 36px;
  padding: 0 20px;
  border-radius: 4px;
  font-size: 14px;
  cursor: pointer;
}

.footer-btn--cancel {
  border: 1px solid var(--color-error-500);
  background: var(--gray-0);
  color: var(--color-error-700);
}

.footer-btn--ok {
  border: 1px solid var(--color-error-500);
  background: var(--color-error-500);
  color: #fff;
}
</style>