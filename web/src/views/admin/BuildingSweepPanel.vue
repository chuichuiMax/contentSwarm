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
import { SWEEP_DECOR_OPTIONS, SWEEP_LAYOUT_OPTIONS } from '@/data/adminPlatformSeed'
import {
  SWEEP_DECOR_SIMPLE_OPTIONS,
  SWEEP_DECOR_SIMPLE_UNDECORATED,
  SWEEP_SITUATION_OPTIONS,
  rowToSweepForm,
  sweepFormShowsSituation,
  sweepSituationForSave,
  validateSweepFormFields
} from '@/utils/buildingSweepForm'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle } from '@/utils/adminPlatformBundleSync'
import { useUserStore } from '@/stores/user'
import { createSweepBlock, blockTitleLine } from '@/utils/buildingSweepBlocks'
import {
  defaultDoorNoForGridCell,
  findSweepForGridCell,
  formatSweepBlockTime
} from '@/utils/buildingSweepGrid'
import BuildingSweepGridView from '@/views/admin/BuildingSweepGridView.vue'

const props = defineProps({
  building: { type: Object, required: true }
})

const userStore = useUserStore()
const rows = ref([])
const blocks = ref([])
const activeBlock = ref(null)
const viewKind = ref('dynamics')
const blockFormOpen = ref(false)
const blockSaving = ref(false)
const gridCellContext = ref(null)
const filterLayout = ref()
const filterDecor = ref()
const filterKeyword = ref('')
const editingId = ref(null)
const formOpen = ref(false)
const importing = ref(false)
const exporting = ref(false)
const fileInputRef = ref(null)

const layoutOptions = SWEEP_LAYOUT_OPTIONS.map((v) => ({ label: v, value: v }))
const decorFilterOptions = SWEEP_DECOR_OPTIONS.map((v) => ({ label: v, value: v }))
const decorFormOptions = SWEEP_DECOR_SIMPLE_OPTIONS.map((v) => ({ label: v, value: v }))
const situationOptions = SWEEP_SITUATION_OPTIONS.map((v) => ({ label: v, value: v }))

const form = reactive({
  customerName: '',
  layout: undefined,
  doorNo: '',
  area: '',
  decorStatus: undefined,
  situation: undefined,
  situationOther: ''
})

const blockForm = reactive({
  buildingNo: '',
  unitNo: '',
  floorCount: '',
  unitsPerFloor: '',
  remark: ''
})

const filtered = computed(() =>
  filterSweepRows(rows.value, {
    layout: filterLayout.value,
    decor: filterDecor.value,
    keyword: filterKeyword.value
  })
)

const formModalTitle = computed(() => (editingId.value != null ? '编辑房源动态' : '新增房源动态'))

const doorNoLocked = computed(() => gridCellContext.value != null)
const showSituationField = computed(() => sweepFormShowsSituation(form.decorStatus))
const showSituationOtherField = computed(
  () => showSituationField.value && form.situation === '其他'
)

async function load() {
  await ensureAdminPlatformBundle()
  rows.value = [...adminPlatformStore.sweepsForBuilding(props.building.id, props.building.name)]
  blocks.value = [...adminPlatformStore.sweepBlocksForBuilding(props.building.id, props.building.name)]
}

function persistBlocks(next) {
  const id = String(props.building.id)
  const name = String(props.building.name || '').trim()
  const all = adminPlatformStore.loadBuildingSweepBlocks().filter((row) => {
    const sameBuilding = String(row.buildingId ?? '') === id
    const sameEstate = name && String(row.estate || '').trim() === name
    return !sameBuilding && !sameEstate
  })
  adminPlatformStore.saveBuildingSweepBlocks([...next, ...all])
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

function resetSweepForm() {
  Object.assign(form, {
    customerName: '',
    layout: undefined,
    doorNo: '',
    area: '',
    decorStatus: SWEEP_DECOR_SIMPLE_UNDECORATED,
    situation: undefined,
    situationOther: ''
  })
}

function openBlockCreate() {
  Object.assign(blockForm, {
    buildingNo: '',
    unitNo: '',
    floorCount: '',
    unitsPerFloor: '',
    remark: ''
  })
  blockFormOpen.value = true
}

function openBlockDetail(block) {
  activeBlock.value = block
}

function backToBlockList() {
  activeBlock.value = null
  gridCellContext.value = null
}

function onGridCellClick({ floor, slot, sweep }) {
  if (!activeBlock.value) return
  gridCellContext.value = {
    blockId: activeBlock.value.id,
    floor,
    slot
  }
  if (sweep) {
    openEdit(sweep)
    return
  }
  editingId.value = null
  resetSweepForm()
  form.doorNo = defaultDoorNoForGridCell(floor, slot)
  formOpen.value = true
}

async function onBlockFormOk() {
  if (blockSaving.value) return Promise.reject(new Error('busy'))
  blockSaving.value = true
  const { error, row } = createSweepBlock(
    props.building,
    {
      ...blockForm,
      existingRows: adminPlatformStore.loadBuildingSweepBlocks()
    },
    userStore.username || '当前用户'
  )
  blockSaving.value = false
  if (error) {
    message.warning(error)
    return Promise.reject(new Error('validation'))
  }
  const next = [row, ...blocks.value]
  blocks.value = next
  persistBlocks(next)
  blockFormOpen.value = false
  message.success('楼栋已添加')
}

function removeBlock(block) {
  Modal.confirm({
    title: '删除楼栋',
    content: `确认删除 ${blockTitleLine(block)}？关联网格数据保留在记录列表中。`,
    okType: 'danger',
    onOk: () => {
      rememberDeleted('buildingSweepBlocks', block.id)
      const next = blocks.value.filter((item) => String(item.id) !== String(block.id))
      blocks.value = next
      persistBlocks(next)
      if (activeBlock.value && String(activeBlock.value.id) === String(block.id)) {
        activeBlock.value = null
      }
      message.success('已删除')
    }
  })
}

function openEdit(row) {
  editingId.value = row.id
  Object.assign(form, rowToSweepForm(row))
  formOpen.value = true
}

function onDecorChange(value) {
  form.decorStatus = value
  if (!sweepFormShowsSituation(value)) {
    form.situation = undefined
    form.situationOther = ''
  }
}

function onSituationChange(value) {
  form.situation = value
  if (value !== '其他') {
    form.situationOther = ''
  }
}

function closeForm() {
  formOpen.value = false
  editingId.value = null
  gridCellContext.value = null
}

async function onFormOk() {
  const validationError = validateSweepFormFields(form)
  if (validationError) {
    message.warning(validationError)
    return Promise.reject(new Error('validation'))
  }
  const filledAt = formatSweepBlockTime()
  const patch = {
    buildingId: props.building.id,
    estate: props.building.name,
    layout: form.layout,
    doorNo: form.doorNo.trim(),
    customerName: form.customerName.trim(),
    area: form.area.trim(),
    decorStatus: form.decorStatus,
    situation: sweepSituationForSave(form),
    competitor: '',
    filledAt
  }
  if (gridCellContext.value) {
    patch.blockId = gridCellContext.value.blockId
    patch.floor = gridCellContext.value.floor
    patch.slot = gridCellContext.value.slot
    const byCell = findSweepForGridCell(
      rows.value,
      gridCellContext.value.blockId,
      gridCellContext.value.floor,
      gridCellContext.value.slot
    )
    if (byCell && editingId.value == null) {
      editingId.value = byCell.id
    }
  }
  if (editingId.value != null) {
    const next = rows.value.map((row) =>
      String(row.id) === String(editingId.value) ? { ...row, ...patch, filler: row.filler } : row
    )
    rows.value = next
    persist(next)
    formOpen.value = false
    editingId.value = null
    message.success('房源动态已更新')
    return
  }
  const filler = userStore.username || '当前用户'
  const id = rows.value.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0) + 1
  const entry = { id, filler, ...patch }
  const next = [entry, ...rows.value]
  rows.value = next
  persist(next)
  formOpen.value = false
  message.success('房源动态已添加')
}

async function exportRows() {
  if (!filtered.value.length) {
    message.warning('当前没有可导出的房源动态')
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
    title: '删除房源动态',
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
    <div class="sweep-view-switch">
      <a-radio-group v-model:value="viewKind" button-style="solid">
        <a-radio-button value="dynamics">房源动态</a-radio-button>
        <a-radio-button value="records">房源动态记录</a-radio-button>
      </a-radio-group>
    </div>

    <template v-if="viewKind === 'dynamics'">
      <div v-if="activeBlock" class="grid-breadcrumb">
        <a-button type="link" class="back-link" @click="backToBlockList">← 返回楼栋列表</a-button>
        <span class="grid-block-title">{{ blockTitleLine(activeBlock) }}</span>
      </div>

      <div v-if="!activeBlock" class="section-toolbar sweep-toolbar">
        <a-button type="primary" class="toolbar-add" @click="openBlockCreate">
          <template #icon><Plus :size="16" /></template>
          新增
        </a-button>
      </div>

      <a-table
        v-if="!activeBlock"
        :data-source="blocks"
        row-key="id"
        :pagination="{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }"
      >
        <a-table-column title="序号" key="idx" :width="64">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="楼盘" data-index="estate" key="estate" :width="140" />
        <a-table-column title="楼栋" key="buildingNo" :width="96">
          <template #default="{ record }">
            <a-button type="link" class="link-cell" @click="openBlockDetail(record)">
              {{ record.buildingNo }}
            </a-button>
          </template>
        </a-table-column>
        <a-table-column title="单元" data-index="unitNo" key="unitNo" :width="96">
          <template #default="{ text }">{{ text || '—' }}</template>
        </a-table-column>
        <a-table-column title="楼层" key="floorCount" :width="88">
          <template #default="{ record }">
            {{ record.floorCountDisplay || `${record.floorCount}楼层` }}
          </template>
        </a-table-column>
        <a-table-column title="单层户数" data-index="unitsPerFloor" key="unitsPerFloor" :width="96" />
        <a-table-column title="备注" data-index="remark" key="remark" :width="120" ellipsis />
        <a-table-column title="创建人" data-index="createdBy" key="createdBy" :width="88" />
        <a-table-column title="填写时间" data-index="filledAt" key="filledAt" :width="168" />
        <a-table-column title="操作" key="action" fixed="right" :width="88">
          <template #default="{ record }">
            <a-button type="link" size="small" danger @click="removeBlock(record)">删除</a-button>
          </template>
        </a-table-column>
      </a-table>

      <BuildingSweepGridView
        v-else
        :block="activeBlock"
        :sweeps="rows"
        @cell-click="onGridCellClick"
      />
    </template>

    <template v-else>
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
        :options="decorFilterOptions"
        class="filter-select"
      />
      <a-input
        v-model:value="filterKeyword"
        allow-clear
        placeholder="关键词：姓名/门牌/户型/填写人等"
        class="filter-keyword"
      />
      <a-button :loading="importing" class="toolbar-add" @click="openImport">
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
    </template>

    <a-modal
      v-model:open="blockFormOpen"
      title="新增楼栋"
      width="480px"
      destroy-on-close
      ok-text="确定"
      cancel-text="取消"
      :ok-button-props="{ danger: true }"
      :confirm-loading="blockSaving"
      @ok="onBlockFormOk"
    >
      <a-form layout="vertical" class="sweep-form">
        <a-form-item label="楼盘名称">
          <span class="static-name">{{ building.name }}</span>
        </a-form-item>
        <a-form-item label="楼栋" required>
          <a-input v-model:value="blockForm.buildingNo" placeholder="请输入楼栋号，如：1栋" maxlength="20" />
        </a-form-item>
        <a-form-item label="单元">
          <a-input v-model:value="blockForm.unitNo" placeholder="请输入单元号，如 1单元" maxlength="20" />
        </a-form-item>
        <a-form-item label="楼层" required>
          <a-input v-model:value="blockForm.floorCount" placeholder="请输入楼层，如 31层" maxlength="12" />
        </a-form-item>
        <a-form-item label="单层户数" required>
          <a-input v-model:value="blockForm.unitsPerFloor" placeholder="请输入户数，如 4户" maxlength="12" />
        </a-form-item>
        <a-form-item label="备注">
          <a-textarea
            v-model:value="blockForm.remark"
            placeholder="特殊说明"
            :maxlength="200"
            :auto-size="{ minRows: 2, maxRows: 4 }"
          />
        </a-form-item>
      </a-form>
    </a-modal>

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
          <span v-if="doorNoLocked" class="static-name">{{ form.doorNo }}</span>
          <a-input
            v-else
            v-model:value="form.doorNo"
            placeholder="请输入门牌号"
            maxlength="20"
          />
        </a-form-item>
        <a-form-item label="面积(m²)" required>
          <a-input v-model:value="form.area" placeholder="请输入面积" maxlength="12" />
        </a-form-item>
        <a-form-item label="装修方式" required>
          <a-select
            v-model:value="form.decorStatus"
            placeholder="请选择装修方式"
            :options="decorFormOptions"
            class="full-width"
            @change="onDecorChange"
          />
          <div class="field-hint">
            选择「已装修」后需继续选择现状；「未装修」无需下一级选择
          </div>
        </a-form-item>
        <a-form-item v-if="showSituationField" label="现状" required>
          <a-select
            v-model:value="form.situation"
            placeholder="请选择现状"
            :options="situationOptions"
            class="full-width"
            @change="onSituationChange"
          />
          <div v-if="form.situation === '其他'" class="field-hint">选择「其他」后需填写名称</div>
        </a-form-item>
        <a-form-item v-if="showSituationOtherField" label="现状名称" required>
          <a-input
            v-model:value="form.situationOther"
            placeholder="请输入名称"
            maxlength="40"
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

.sweep-view-switch {
  margin-bottom: 12px;
}

.grid-breadcrumb {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}

.back-link {
  padding: 0;
}

.grid-block-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--gray-800);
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

.sweep-form .field-hint {
  margin-top: 6px;
  font-size: 12px;
  color: var(--gray-500);
  line-height: 1.4;
}

:deep(.ant-modal-footer .ant-btn-default) {
  border-color: var(--color-error-500);
  color: var(--color-error-700);
}
</style>