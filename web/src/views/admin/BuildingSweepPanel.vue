<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Download, Plus, Upload } from 'lucide-vue-next'
import {
  buildSweepEntries,
  downloadSweepWorkbook,
  filterSweepRows,
  readSweepWorkbook
} from '@/utils/buildingSweepImport'
import {
  SWEEP_COMPETITOR_OPTIONS,
  SWEEP_DECOR_OPTIONS,
  SWEEP_DEFAULT_SITUATION,
  SWEEP_LAYOUT_OPTIONS
} from '@/data/adminPlatformSeed'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle } from '@/utils/adminPlatformBundleSync'
import { useUserStore } from '@/stores/user'

const props = defineProps({
  building: { type: Object, required: true }
})

const userStore = useUserStore()
const rows = ref([])
const filterLayout = ref()
const filterDecor = ref()
const filterKeyword = ref('')
const editingId = ref(null)
const formOpen = ref(false)
const importing = ref(false)
const exporting = ref(false)
const fileInputRef = ref(null)

const layoutOptions = SWEEP_LAYOUT_OPTIONS.map((v) => ({ label: v, value: v }))
const decorOptions = SWEEP_DECOR_OPTIONS.map((v) => ({ label: v, value: v }))
const competitorOptions = SWEEP_COMPETITOR_OPTIONS.map((v) => ({ label: v, value: v }))

const form = reactive({
  customerName: '',
  layout: undefined,
  doorNo: '',
  area: '',
  decorStatus: undefined,
  situation: '',
  competitor: undefined
})

const SWEEP_DECOR_DECORATED = 'X (已装修)'

const filtered = computed(() =>
  filterSweepRows(rows.value, {
    layout: filterLayout.value,
    decor: filterDecor.value,
    keyword: filterKeyword.value
  })
)

const formModalTitle = computed(() => (editingId.value != null ? '编辑扫楼' : '新增扫楼'))

const showCompetitorField = computed(() => form.decorStatus === SWEEP_DECOR_DECORATED)

async function load() {
  await ensureAdminPlatformBundle()
  rows.value = [...adminPlatformStore.sweepsForBuilding(props.building.id, props.building.name)]
}

function persist(next) {
  const id = String(props.building.id)
  const name = String(props.building.name || '').trim()
  const all = adminPlatformStore.loadBuildingSweeps().filter((row) => {
    const sameBuilding = String(row.buildingId ?? '') === id
    const sameEstate = name && String(row.estate || '').trim() === name
    return !sameBuilding && !sameEstate
  })
  adminPlatformStore.saveBuildingSweeps([...next, ...all])
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    customerName: '',
    layout: undefined,
    doorNo: '',
    area: '',
    decorStatus: undefined,
    situation: '',
    competitor: undefined
  })
  formOpen.value = true
}

function openEdit(row) {
  editingId.value = row.id
  Object.assign(form, {
    customerName: row.customerName || '',
    layout: row.layout,
    doorNo: row.doorNo || '',
    area: row.area || '',
    decorStatus: row.decorStatus,
    situation: row.situation || SWEEP_DEFAULT_SITUATION[row.decorStatus] || '',
    competitor: row.competitor || undefined
  })
  formOpen.value = true
}

function onDecorChange(value) {
  form.decorStatus = value
  form.situation = SWEEP_DEFAULT_SITUATION[value] || ''
  if (value !== SWEEP_DECOR_DECORATED) {
    form.competitor = undefined
  }
}

function closeForm() {
  formOpen.value = false
  editingId.value = null
}

async function onFormOk() {
  if (!form.customerName.trim()) {
    message.warning('请输入客户姓名')
    return Promise.reject(new Error('validation'))
  }
  if (!form.layout || !form.doorNo.trim() || !form.area.trim()) {
    message.warning('请完整填写户型、门牌号、面积')
    return Promise.reject(new Error('validation'))
  }
  if (!form.decorStatus) {
    message.warning('请选择装修方式')
    return Promise.reject(new Error('validation'))
  }
  if (form.decorStatus === SWEEP_DECOR_DECORATED && !form.competitor) {
    message.warning('请选择竞品公司')
    return Promise.reject(new Error('validation'))
  }
  const filledAt = new Date().toLocaleString('zh-CN', { hour12: false }).replace(/\//g, '.')
  const patch = {
    buildingId: props.building.id,
    estate: props.building.name,
    layout: form.layout,
    doorNo: form.doorNo.trim(),
    customerName: form.customerName.trim(),
    area: form.area.trim(),
    decorStatus: form.decorStatus,
    situation: form.situation || SWEEP_DEFAULT_SITUATION[form.decorStatus] || '',
    competitor: form.decorStatus === SWEEP_DECOR_DECORATED ? form.competitor : '',
    filledAt
  }
  if (editingId.value != null) {
    const next = rows.value.map((row) =>
      String(row.id) === String(editingId.value) ? { ...row, ...patch, filler: row.filler } : row
    )
    rows.value = next
    persist(next)
    formOpen.value = false
    editingId.value = null
    message.success('扫楼记录已更新')
    return
  }
  const filler = userStore.username || '当前用户'
  const id = rows.value.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0) + 1
  const entry = { id, filler, ...patch }
  const next = [entry, ...rows.value]
  rows.value = next
  persist(next)
  formOpen.value = false
  message.success('扫楼记录已添加')
}

async function exportRows() {
  if (!filtered.value.length) {
    message.warning('当前没有可导出的扫楼记录')
    return
  }
  if (exporting.value) return
  exporting.value = true
  try {
    const fileName = await downloadSweepWorkbook(filtered.value, {
      buildingName: props.building?.name
    })
    message.success(`已导出 ${filtered.value.length} 条记录：${fileName}`)
  } catch (err) {
    console.error('[sweep-export]', err)
    message.error(err?.message || '导出失败')
  } finally {
    exporting.value = false
  }
}

function openImport() {
  fileInputRef.value?.click()
}

async function onImportFile(event) {
  const input = event.target
  const file = input?.files?.[0]
  if (input) input.value = ''
  if (!file) return
  if (importing.value) return
  importing.value = true
  try {
    const buffer = await file.arrayBuffer()
    const parsed = await readSweepWorkbook(buffer)
    if (!parsed.length) {
      message.warning('未识别到有效扫楼记录，请使用标准扫楼表模板（.xls/.xlsx）')
      return
    }
    const filler = userStore.username || '当前用户'
    const global = adminPlatformStore.loadBuildingSweeps()
    const entries = buildSweepEntries(parsed, {
      building: props.building,
      filler,
      existingRows: [...global, ...rows.value]
    })
    const next = [...entries, ...rows.value]
    rows.value = next
    persist(next)
    message.success(`已导入 ${entries.length} 条扫楼记录`)
  } catch (err) {
    console.error('[sweep-import]', err)
    message.error(err?.message || '导入失败，请检查文件格式')
  } finally {
    importing.value = false
  }
}

function rememberDeleted(dataset, id) {
  if (id == null || id === '') return
  const current = adminPlatformStore.loadDeletedRowIds()
  const list = Array.isArray(current[dataset]) ? current[dataset].map(String) : []
  const key = String(id)
  if (!list.includes(key)) list.push(key)
  current[dataset] = list
  adminPlatformStore.saveDeletedRowIds(current)
}

function remove(row) {
  Modal.confirm({
    title: '删除扫楼记录',
    content: `确认删除门牌号 ${row.doorNo} 的记录？`,
    okType: 'danger',
    onOk: () => {
      rememberDeleted('buildingSweeps', row.id)
      const next = rows.value.filter((item) => String(item.id) !== String(row.id))
      rows.value = next
      persist(next)
      message.success('已删除')
    }
  })
}

watch(
  () => props.building?.id,
  () => load(),
  { immediate: true }
)

function onVisibilityChange() {
  if (document.visibilityState === 'visible') load()
}

onMounted(() => {
  load()
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <section class="sweep-panel">
    <div class="section-toolbar sweep-toolbar">
      <a-select
        v-model:value="filterLayout"
        allow-clear
        placeholder="请选择户型"
        :options="layoutOptions"
        class="filter-select"
      />
      <a-select
        v-model:value="filterDecor"
        allow-clear
        placeholder="请选择装修状态"
        :options="decorOptions"
        class="filter-select"
      />
      <a-input
        v-model:value="filterKeyword"
        allow-clear
        placeholder="关键词：姓名/门牌/户型/填写人等"
        class="filter-keyword"
      />
      <a-button type="primary" class="toolbar-add" @click="openCreate">
        <template #icon><Plus :size="16" /></template>
        新增
      </a-button>
      <a-button :loading="importing" @click="openImport">
        <template #icon><Upload :size="16" /></template>
        导入
      </a-button>
      <a-button :loading="exporting" @click="exportRows">
        <template #icon><Download :size="16" /></template>
        导出
      </a-button>
      <input
        ref="fileInputRef"
        type="file"
        accept=".xls,.xlsx,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        class="sr-only"
        @change="onImportFile"
      />
    </div>

    <a-table
      :data-source="filtered"
      row-key="id"
      :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
      :scroll="{ x: 1300 }"
    >
      <a-table-column title="序号" key="idx" :width="64">
        <template #default="{ index }">{{ index + 1 }}</template>
      </a-table-column>
      <a-table-column title="关联楼盘" data-index="estate" key="estate" :width="120">
        <template #default="{ record }">
          <a-button type="link" class="link-cell">{{ record.estate }}</a-button>
        </template>
      </a-table-column>
      <a-table-column title="户型" data-index="layout" key="layout" :width="96" />
      <a-table-column title="门牌号" data-index="doorNo" key="doorNo" :width="88" />
      <a-table-column title="姓名" data-index="customerName" key="customerName" :width="88" />
      <a-table-column title="面积(㎡)" data-index="area" key="area" :width="96" />
      <a-table-column title="装修状态" data-index="decorStatus" key="decorStatus" :width="150" />
      <a-table-column title="现状" data-index="situation" key="situation" :width="100" />
      <a-table-column title="填写人" data-index="filler" key="filler" :width="88" />
      <a-table-column title="填写时间" data-index="filledAt" key="filledAt" :width="168" />
      <a-table-column title="操作" key="action" fixed="right" :width="120">
        <template #default="{ record }">
          <a-button type="link" size="small" @click="openEdit(record)">编辑</a-button>
          <a-button type="link" size="small" danger @click="remove(record)">删除</a-button>
        </template>
      </a-table-column>
    </a-table>

    <a-modal
      v-model:open="formOpen"
      :title="formModalTitle"
      width="560px"
      destroy-on-close
      ok-text="确定"
      cancel-text="取消"
      :ok-button-props="{ danger: true }"
      @cancel="closeForm"
      @ok="onFormOk"
    >
      <a-form layout="vertical" class="sweep-form">
        <a-form-item label="楼盘名称">
          <span class="static-name">{{ building.name }}</span>
        </a-form-item>
        <a-form-item label="客户姓名" required>
          <a-input v-model:value="form.customerName" placeholder="请输入客户姓名" maxlength="40" />
        </a-form-item>
        <a-form-item label="户型" required>
          <a-select
            v-model:value="form.layout"
            placeholder="请选择户型"
            :options="layoutOptions"
            class="full-width"
          />
        </a-form-item>
        <a-form-item label="门牌号" required>
          <a-input v-model:value="form.doorNo" placeholder="请输入门牌号" maxlength="20" />
        </a-form-item>
        <a-form-item label="面积(m²)" required>
          <a-input v-model:value="form.area" placeholder="请输入面积" maxlength="12" />
        </a-form-item>
        <a-form-item label="装修方式" required>
          <a-select
            v-model:value="form.decorStatus"
            placeholder="请选择装修状态"
            :options="decorOptions"
            class="full-width"
            @change="onDecorChange"
          />
        </a-form-item>
        <a-form-item label="现状" required>
          <a-input
            v-model:value="form.situation"
            placeholder="根据装修方式默认带出"
            maxlength="40"
          />
        </a-form-item>
        <a-form-item v-if="showCompetitorField" label="竞品公司" required>
          <a-select
            v-model:value="form.competitor"
            placeholder="请选择竞品公司"
            :options="competitorOptions"
            class="full-width"
          />
        </a-form-item>
      </a-form>
    </a-modal>
  </section>
</template>

<style scoped lang="less">
.section-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}

.sweep-toolbar {
  .filter-select {
    width: min(200px, 100%);
  }

  .filter-keyword {
    width: min(240px, 100%);
  }

  .toolbar-add {
    margin-left: auto;
  }
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}

.link-cell {
  padding: 0;
}

.static-name {
  font-size: 14px;
  color: var(--gray-800);
}

.sweep-form .full-width {
  width: 100%;
}

:deep(.ant-modal-footer .ant-btn-default) {
  border-color: var(--color-error-500);
  color: var(--color-error-700);
}
</style>