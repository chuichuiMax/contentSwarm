<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Search } from 'lucide-vue-next'

import { processStandardApi } from '@/apis/process_standard_api'
import { projectStageApi } from '@/apis/project_stage_api'
import PageHeader from '@/components/shared/PageHeader.vue'

const MAX_PROJECT_STAGES = 8

const emptyForm = () => ({
  name: '',
  detail: '',
  project_stages: [],
  enabled: true
})

const loading = ref(false)
const saving = ref(false)
const togglingId = ref('')
const savingStagesId = ref('')
const savedStagesById = ref({})
const keywordInput = ref('')
const keyword = ref('')
const nameFilter = ref(undefined)
const stageFilter = ref(undefined)
const nameOptions = ref([])
const stageItems = ref([])
const page = ref(1)
const pageSize = ref(20)
const items = ref([])
const modalOpen = ref(false)
const editingId = ref('')
const form = reactive(emptyForm())

const stageConfigOpen = ref(false)
const stageLoading = ref(false)
const stageSaving = ref(false)
const stageFormOpen = ref(false)
const stageEditingId = ref('')
const stageForm = reactive({ name: '' })

const modalTitle = computed(() => (editingId.value ? '编辑工艺标准' : '新增工艺标准'))
const stageFormTitle = computed(() => (stageEditingId.value ? '编辑项目阶段' : '新增项目阶段'))
const nameSelectOptions = computed(() =>
  nameOptions.value.map((name) => ({ value: name, label: name }))
)
const projectStageOptions = computed(() =>
  stageItems.value.map((item) => ({ value: item.name, label: item.name }))
)
const canAddStage = computed(() => stageItems.value.length < MAX_PROJECT_STAGES)
const tablePagination = computed(() => ({
  current: page.value,
  pageSize: pageSize.value,
  showSizeChanger: true,
  showTotal: (total) => `共 ${total} 条`,
  pageSizeOptions: ['10', '20', '50']
}))

const loadStages = async () => {
  stageLoading.value = true
  try {
    const response = await projectStageApi.listProjectStages()
    stageItems.value = response.project_stages || []
  } catch (error) {
    message.error(error.message || '加载项目阶段失败')
  } finally {
    stageLoading.value = false
  }
}

const loadItems = async () => {
  loading.value = true
  try {
    const response = await processStandardApi.listProcessStandards({
      keyword: keyword.value,
      name: nameFilter.value,
      project_stage: stageFilter.value
    })
    items.value = response.process_standards || []
    nameOptions.value = response.names || []
    savedStagesById.value = Object.fromEntries(
      items.value.map((item) => [item.id, [...(item.project_stages || [])]])
    )
  } catch (error) {
    message.error(error.message || '加载工艺标准失败')
  } finally {
    loading.value = false
  }
}

const handleSearch = () => {
  keyword.value = keywordInput.value.trim()
  page.value = 1
  void loadItems()
}

const handleNameFilterChange = () => {
  page.value = 1
  void loadItems()
}

const handleStageFilterChange = () => {
  page.value = 1
  void loadItems()
}

const handleTableChange = (pagination) => {
  page.value = pagination.current
  pageSize.value = pagination.pageSize
}

const openCreate = () => {
  editingId.value = ''
  Object.assign(form, emptyForm())
  if (nameFilter.value) form.name = nameFilter.value
  modalOpen.value = true
}

const openEdit = (item) => {
  editingId.value = item.id
  Object.assign(form, {
    name: item.name,
    detail: item.detail,
    project_stages: [...(item.project_stages || [])],
    enabled: item.enabled
  })
  modalOpen.value = true
}

const closeModal = () => {
  modalOpen.value = false
  editingId.value = ''
  Object.assign(form, emptyForm())
}

const saveItem = async () => {
  const name = form.name.trim()
  const detail = form.detail.trim()
  if (!name) {
    message.warning('请输入工艺名称')
    return
  }
  if (!detail) {
    message.warning('请输入工艺详情')
    return
  }
  saving.value = true
  try {
    const payload = { name, detail, project_stages: form.project_stages, enabled: form.enabled }
    if (editingId.value) {
      await processStandardApi.updateProcessStandard(editingId.value, payload)
      message.success('工艺标准已更新')
    } else {
      await processStandardApi.createProcessStandard(payload)
      message.success('工艺标准已创建')
    }
    closeModal()
    await loadItems()
  } catch (error) {
    message.error(error.message || '保存工艺标准失败')
  } finally {
    saving.value = false
  }
}

const sameStages = (left, right) =>
  left.length === right.length && left.every((stage, index) => stage === right[index])

const saveStages = async (item, projectStages) => {
  const nextStages = [...(projectStages || [])]
  const previousStages = savedStagesById.value[item.id] || []
  if (sameStages(nextStages, previousStages)) return
  savingStagesId.value = item.id
  try {
    const response = await processStandardApi.updateProcessStandard(item.id, {
      project_stages: nextStages
    })
    item.project_stages = response.process_standard?.project_stages || nextStages
    savedStagesById.value = { ...savedStagesById.value, [item.id]: [...item.project_stages] }
  } catch (error) {
    message.error(error.message || '更新项目阶段失败')
    await loadItems()
  } finally {
    savingStagesId.value = ''
  }
}

const toggleEnabled = async (item, enabled) => {
  togglingId.value = item.id
  try {
    await processStandardApi.updateProcessStandard(item.id, { enabled })
    item.enabled = enabled
  } catch (error) {
    message.error(error.message || '更新状态失败')
  } finally {
    togglingId.value = ''
  }
}

const removeItem = (item) => {
  Modal.confirm({
    title: `删除工艺标准「${item.detail}」`,
    content: '删除后不可恢复。',
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    async onOk() {
      try {
        await processStandardApi.deleteProcessStandard(item.id)
        message.success('工艺标准已删除')
        await loadItems()
      } catch (error) {
        message.error(error.message || '删除工艺标准失败')
        return Promise.reject(error)
      }
    }
  })
}

const openStageConfig = async () => {
  stageConfigOpen.value = true
  await loadStages()
}

const closeStageConfig = async () => {
  stageConfigOpen.value = false
  closeStageForm()
  if (stageFilter.value && !stageItems.value.some((item) => item.name === stageFilter.value)) {
    stageFilter.value = undefined
  }
  await loadItems()
}

const openStageCreate = () => {
  if (!canAddStage.value) {
    message.warning(`项目阶段最多 ${MAX_PROJECT_STAGES} 个`)
    return
  }
  stageEditingId.value = ''
  stageForm.name = ''
  stageFormOpen.value = true
}

const openStageEdit = (item) => {
  stageEditingId.value = item.id
  stageForm.name = item.name
  stageFormOpen.value = true
}

const closeStageForm = () => {
  stageFormOpen.value = false
  stageEditingId.value = ''
  stageForm.name = ''
}

const saveStage = async () => {
  const name = stageForm.name.trim()
  if (!name) {
    message.warning('请输入项目阶段名称')
    return
  }
  stageSaving.value = true
  try {
    if (stageEditingId.value) {
      const previous = stageItems.value.find((item) => item.id === stageEditingId.value)
      await projectStageApi.updateProjectStage(stageEditingId.value, { name })
      if (previous && stageFilter.value === previous.name) stageFilter.value = name
      message.success('项目阶段已更新')
    } else {
      await projectStageApi.createProjectStage({ name })
      message.success('项目阶段已创建')
    }
    closeStageForm()
    await loadStages()
  } catch (error) {
    message.error(error.message || '保存项目阶段失败')
  } finally {
    stageSaving.value = false
  }
}

const removeStage = (item) => {
  Modal.confirm({
    title: `删除项目阶段「${item.name}」`,
    content: '删除后，已绑定该阶段的工艺名称会同步去掉这一项。',
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    async onOk() {
      try {
        await projectStageApi.deleteProjectStage(item.id)
        message.success('项目阶段已删除')
        if (stageFilter.value === item.name) stageFilter.value = undefined
        await loadStages()
      } catch (error) {
        message.error(error.message || '删除项目阶段失败')
        return Promise.reject(error)
      }
    }
  })
}

onMounted(async () => {
  await Promise.all([loadStages(), loadItems()])
})

watch([items, pageSize], () => {
  const maxPage = Math.max(1, Math.ceil(items.value.length / pageSize.value))
  if (page.value > maxPage) page.value = maxPage
})
</script>

<template>
  <div class="process-standard-view">
    <PageHeader title="工艺标准列表" :show-border="true" />

    <div class="process-standard-content">
      <div class="toolbar">
        <div class="toolbar-filters">
          <a-select
            v-model:value="nameFilter"
            class="name-filter"
            allow-clear
            placeholder="工艺名称"
            show-search
            option-filter-prop="label"
            :options="nameSelectOptions"
            @change="handleNameFilterChange"
          />
          <a-select
            v-model:value="stageFilter"
            class="name-filter"
            allow-clear
            placeholder="项目阶段"
            show-search
            option-filter-prop="label"
            :options="projectStageOptions"
            @change="handleStageFilterChange"
          />
          <a-input
            v-model:value="keywordInput"
            class="search-input"
            placeholder="输入搜索关键词"
            allow-clear
            @pressEnter="handleSearch"
            @clear="handleSearch"
          >
            <template #suffix>
              <button type="button" class="search-btn" aria-label="查询" @click="handleSearch">
                <Search :size="16" />
              </button>
            </template>
          </a-input>
        </div>
        <div class="toolbar-actions">
          <a-button class="add-btn" @click="openStageConfig">配置项目阶段</a-button>
          <a-button type="primary" class="add-btn" @click="openCreate">新增</a-button>
        </div>
      </div>

      <a-table
        class="data-table"
        :data-source="items"
        :loading="loading"
        :pagination="tablePagination"
        :bordered="true"
        :scroll="{ x: 1080 }"
        row-key="id"
        @change="handleTableChange"
      >
        <a-table-column title="序号" key="index" :width="72" align="center">
          <template #default="{ index }">{{ (page - 1) * pageSize + index + 1 }}</template>
        </a-table-column>
        <a-table-column title="工艺名称" data-index="name" key="name" :width="160" />
        <a-table-column title="工艺详情" data-index="detail" key="detail" :width="280" />
        <a-table-column title="项目阶段" key="project_stages" :width="280">
          <template #default="{ record }">
            <a-select
              class="stage-select"
              mode="multiple"
              allow-clear
              placeholder="请选择项目阶段"
              :max-tag-count="2"
              :value="record.project_stages || []"
              :options="projectStageOptions"
              :loading="savingStagesId === record.id"
              @change="
                (value) => {
                  record.project_stages = value || []
                }
              "
              @dropdownVisibleChange="
                (open) => {
                  if (!open) saveStages(record, record.project_stages)
                }
              "
            />
          </template>
        </a-table-column>
        <a-table-column title="状态" key="enabled" :width="132">
          <template #default="{ record }">
            <div class="status-cell">
              <a-switch
                size="small"
                :checked="record.enabled"
                :loading="togglingId === record.id"
                @change="(checked) => toggleEnabled(record, checked)"
              />
              <span :class="record.enabled ? 'status-on' : 'status-off'">
                {{ record.enabled ? '启用' : '禁用' }}
              </span>
            </div>
          </template>
        </a-table-column>
        <a-table-column title="操作" key="actions" :width="148" align="center">
          <template #default="{ record }">
            <div class="row-actions">
              <a-button type="link" @click="openEdit(record)">编辑</a-button>
              <a-button type="link" @click="removeItem(record)">删除</a-button>
            </div>
          </template>
        </a-table-column>
      </a-table>
    </div>

    <a-modal
      v-model:open="modalOpen"
      :title="modalTitle"
      :mask-closable="false"
      :footer="null"
      width="480px"
      @cancel="closeModal"
    >
      <a-form
        class="form"
        :model="form"
        :label-col="{ style: { width: '92px' } }"
        :wrapper-col="{ style: { flex: 1 } }"
      >
        <a-form-item label="工艺名称" required>
          <a-input v-model:value="form.name" placeholder="请输入工艺名称" allow-clear />
        </a-form-item>
        <a-form-item label="工艺详情" required>
          <a-input v-model:value="form.detail" placeholder="请输入工艺详情" allow-clear />
        </a-form-item>
        <a-form-item label="项目阶段">
          <a-select
            v-model:value="form.project_stages"
            mode="multiple"
            allow-clear
            placeholder="请选择项目阶段"
            :options="projectStageOptions"
          />
        </a-form-item>
        <a-form-item label="状态" required>
          <a-radio-group v-model:value="form.enabled">
            <a-radio :value="true">启用</a-radio>
            <a-radio :value="false">禁用</a-radio>
          </a-radio-group>
        </a-form-item>
      </a-form>
      <div class="form-footer">
        <a-button type="primary" @click="closeModal">取消</a-button>
        <a-button type="primary" :loading="saving" @click="saveItem">确定</a-button>
      </div>
    </a-modal>

    <a-modal
      v-model:open="stageConfigOpen"
      title="配置项目阶段"
      :mask-closable="false"
      :footer="null"
      width="560px"
      @cancel="closeStageConfig"
    >
      <div class="stage-config-toolbar">
        <span>最多 {{ MAX_PROJECT_STAGES }} 个项目阶段，当前 {{ stageItems.length }} 个</span>
        <a-button type="primary" :disabled="!canAddStage" @click="openStageCreate">新增</a-button>
      </div>
      <a-table
        class="stage-config-table"
        :data-source="stageItems"
        :loading="stageLoading"
        :pagination="false"
        :bordered="true"
        row-key="id"
      >
        <a-table-column title="序号" key="index" :width="72" align="center">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="项目阶段" data-index="name" key="name" />
        <a-table-column title="操作" key="actions" :width="148" align="center">
          <template #default="{ record }">
            <div class="row-actions">
              <a-button type="link" @click="openStageEdit(record)">编辑</a-button>
              <a-button type="link" @click="removeStage(record)">删除</a-button>
            </div>
          </template>
        </a-table-column>
      </a-table>
    </a-modal>

    <a-modal
      v-model:open="stageFormOpen"
      :title="stageFormTitle"
      :mask-closable="false"
      :footer="null"
      width="420px"
      @cancel="closeStageForm"
    >
      <a-form
        class="form"
        :model="stageForm"
        :label-col="{ style: { width: '92px' } }"
        :wrapper-col="{ style: { flex: 1 } }"
      >
        <a-form-item label="项目阶段" required>
          <a-input v-model:value="stageForm.name" placeholder="请输入项目阶段名称" allow-clear />
        </a-form-item>
      </a-form>
      <div class="form-footer">
        <a-button type="primary" @click="closeStageForm">取消</a-button>
        <a-button type="primary" :loading="stageSaving" @click="saveStage">确定</a-button>
      </div>
    </a-modal>
  </div>
</template>

<style scoped lang="less">
.process-standard-view {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  background: var(--gray-0);
  color: var(--gray-1000);
}

.process-standard-content {
  padding: 20px var(--page-padding) 32px;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;

  .toolbar-filters {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }

  .toolbar-actions {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .name-filter {
    width: 200px;
  }

  .search-input {
    width: 280px;

    :deep(.ant-input-affix-wrapper) {
      height: 36px;
      padding-inline: 14px;
      border-radius: 8px;
      border-color: var(--gray-200);
      background: var(--gray-0);
    }
  }

  .search-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0;
    border: none;
    background: transparent;
    color: var(--gray-500);
    cursor: pointer;
  }

  .add-btn {
    min-width: 72px;
    height: 36px;
    padding: 0 20px;
    border-radius: 8px;
  }
}

.data-table {
  :deep(.ant-table) {
    background: var(--gray-0);
  }

  :deep(.ant-table-container) {
    border-radius: 8px;
    border-color: var(--gray-150);
  }

  :deep(.ant-table-thead > tr > th) {
    padding: 12px 16px;
    background: var(--gray-10);
    color: var(--gray-700);
    font-weight: 600;
    border-color: var(--gray-150);
    text-align: center;
    white-space: nowrap;
  }

  :deep(.ant-table-tbody > tr > td) {
    padding: 12px 16px;
    color: var(--gray-900);
    border-color: var(--gray-150);
    text-align: center;
  }

  :deep(.ant-switch-checked) {
    background: var(--color-success-500);
  }

  :deep(.ant-table-pagination) {
    margin: 16px 0 0;
  }
}

.stage-select {
  width: 100%;
  min-width: 240px;
  text-align: left;
}

.status-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.status-on {
  color: var(--color-success-700);
}

.status-off {
  color: var(--gray-500);
}

.row-actions {
  display: inline-flex;
  justify-content: center;
  gap: 4px;
}

.form {
  margin-top: 8px;
}

.form-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 8px;
}

.stage-config-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  color: var(--gray-700);
}

.stage-config-table {
  :deep(.ant-table-thead > tr > th),
  :deep(.ant-table-tbody > tr > td) {
    text-align: center;
  }
}
</style>
