<script setup>
import { computed, onMounted, ref } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Search, Upload } from 'lucide-vue-next'
import PageHeader from '@/components/shared/PageHeader.vue'
import PlanFileUploadPicker from '@/components/admin/PlanFileUploadPicker.vue'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle, flushAdminPlatformBundleSync } from '@/utils/adminPlatformBundleSync'
import {
  EARLY_STAGE_PRODUCT_TAB,
  EARLY_STAGE_PRODUCT_TYPE_OPTIONS,
  earlyProductTypeLabel
} from '@/constants/earlyStageProduct'
import {
  openPlanFiles,
  planRecordIsImage,
  planRecordPreviewUrl,
  planRecordsFromUploads
} from '@/utils/planFiles'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const keyword = ref('')
const estate = ref()
const productType = ref()
const rows = ref([])
const uploadOpen = ref(false)
const uploadEstate = ref(undefined)
const uploadProductType = ref(undefined)
const uploadRemark = ref('')
const uploadFiles = ref([])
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
  if (productType.value) {
    list = list.filter((row) => earlyProductTypeLabel(row) === productType.value)
  }
  const q = keyword.value.trim().toLowerCase()
  if (q) {
    list = list.filter((row) =>
      [row.estate, row.fileName, row.layout, row.remark, earlyProductTypeLabel(row), row.uploader]
        .join(' ')
        .toLowerCase()
        .includes(q)
    )
  }
  return list
})

function load() {
  rows.value = adminPlatformStore.loadPlans()
}

async function loadBuildings() {
  try {
    const data = await estateBuildingApi.listBuildings({ page: 1, page_size: 100 })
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
  uploadProductType.value = undefined
  uploadRemark.value = ''
  uploadFiles.value = []
  uploadOpen.value = true
  loadBuildings()
}

function closeUpload() {
  uploadOpen.value = false
  uploadFiles.value = []
}

async function submitUpload() {
  if (uploading.value) return
  if (!uploadEstate.value) {
    message.warning('请选择楼盘名称')
    return
  }
  if (!uploadProductType.value) {
    message.warning('请选择产品类型')
    return
  }
  const pickedFiles = uploadFiles.value
  if (!pickedFiles.length) {
    message.warning('请上传文档、CAD 或图片')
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
    const startId = adminPlatformStore.nextPlanId()
    const uploader = userStore.user?.name || userStore.user?.username || '当前用户'
    const uploadedAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
    const newRows = planRecordsFromUploads(uploaded, {
      startId,
      estate: uploadEstate.value,
      buildingId: meta?.id || '',
      province: meta?.province || '湖南省',
      city: meta?.city || '长沙市',
      district: meta?.district || '—',
      productType: uploadProductType.value,
      remark: uploadRemark.value,
      uploader,
      uploadedAt
    })
    rows.value.unshift(...newRows)
    persist()
    await flushAdminPlatformBundleSync()
    closeUpload()
    message.success(newRows.length > 1 ? `已上传 ${newRows.length} 个文件` : '上传成功')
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
      adminPlatformStore.rememberDeletedRow('plans', row.id, row)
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
    <PageHeader :title="EARLY_STAGE_PRODUCT_TAB" show-border>
      <template #actions>
        <a-button type="primary" @click="openUpload">
          <template #icon><Upload :size="16" /></template>
          上传
        </a-button>
      </template>
    </PageHeader>

    <div class="page-body">
      <div class="toolbar">
        <a-input v-model:value="keyword" allow-clear placeholder="搜索楼盘 / 文件名称" class="search">
          <template #prefix><Search :size="16" /></template>
        </a-input>
        <a-select
          v-model:value="productType"
          allow-clear
          placeholder="请选择产品类型"
          :options="EARLY_STAGE_PRODUCT_TYPE_OPTIONS"
          class="estate"
        />
        <a-select
          v-model:value="estate"
          allow-clear
          show-search
          placeholder="全部关联楼盘"
          :options="estateOptions"
          class="estate"
        />
      </div>

      <a-table
        :data-source="filtered"
        row-key="id"
        :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
        :scroll="{ x: 960 }"
      >
        <a-table-column title="序号" key="id" :width="64">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="关联楼盘" data-index="estate" key="estate" :width="140" />
        <a-table-column title="产品类型" key="productType" :width="128">
          <template #default="{ record }">{{ earlyProductTypeLabel(record) }}</template>
        </a-table-column>
        <a-table-column title="备注" data-index="remark" key="remark" :width="160" ellipsis />
        <a-table-column title="文件名称" key="fileName" :width="220">
          <template #default="{ record }">
            <span class="plan-file-cell">
              <img
                v-if="planRecordIsImage(record)"
                :src="planRecordPreviewUrl(record)"
                class="plan-file-cell-thumb"
                alt=""
              >
              <a-button type="link" size="small" class="plan-file-link" @click="viewPlan(record)">
                {{ record.fileName }}
              </a-button>
            </span>
          </template>
        </a-table-column>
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
      :title="`上传${EARLY_STAGE_PRODUCT_TAB}`"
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
            placeholder="默认显示当前楼盘名称"
            :options="buildingOptions"
            class="estate-select"
          />
        </label>
        <label class="upload-field">
          <span class="upload-label required">产品类型</span>
          <a-select
            v-model:value="uploadProductType"
            allow-clear
            placeholder="请选择产品类型"
            :options="EARLY_STAGE_PRODUCT_TYPE_OPTIONS"
            class="estate-select"
          />
        </label>
        <div class="upload-field">
          <span class="upload-label required">上传 (文件/图片)</span>
          <PlanFileUploadPicker v-model="uploadFiles" />
        </div>
        <label class="upload-field">
          <span class="upload-label">备注</span>
          <a-textarea
            v-model:value="uploadRemark"
            :rows="3"
            :maxlength="500"
            show-count
            placeholder="请输入备注，非必填"
          />
        </label>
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
.plan-file-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
}

.plan-file-cell-thumb {
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  border: 1px solid var(--gray-200);
  border-radius: 4px;
  object-fit: cover;
  background: var(--gray-50);
}

.plan-file-link {
  max-width: 160px;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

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