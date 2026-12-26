<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { Plus, RefreshCw, Search } from 'lucide-vue-next'
import PageHeader from '@/components/shared/PageHeader.vue'
import DesignerProfileModal from '@/components/admin/DesignerProfileModal.vue'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { assetUrl } from '@/utils/assetUrl'
import { isRosterScoped, loadEstateRosterAccess } from '@/utils/estateRosterAccess'
import { formatDoorNo } from '@/utils/doorNoMask'

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const keyword = ref('')
const cityFilter = ref(undefined)
const districtFilter = ref(undefined)
const typeFilter = ref(undefined)
const attrFilter = ref(undefined)
const linkageFilter = ref('')
const rows = ref([])
const listTotal = ref(0)
const listPage = ref(1)
const pageSize = ref(10)

const ALIAS_COLUMN_WIDTH = 240
const PROPERTY_COLUMN_WIDTH = 260
const TABLE_SCROLL_X =
  2800 - 120 - 100 + ALIAS_COLUMN_WIDTH + PROPERTY_COLUMN_WIDTH

const toolbarRef = ref(null)
const tableStickyOffset = ref(64)

function tableScrollContainer() {
  return document.getElementById('app-router-view') || window
}

function syncTableStickyOffset() {
  tableStickyOffset.value = Math.max(48, toolbarRef.value?.offsetHeight ?? 64)
}

const tableSticky = computed(() => ({
  offsetHeader: tableStickyOffset.value,
  getContainer: tableScrollContainer
}))

const LINKAGE_FILTER_OPTIONS = [
  { label: '全部', value: '' },
  { label: '已关联', value: 'linked' },
  { label: '房天下未匹配', value: 'fang_unmatched' },
  { label: 'ERP未匹配', value: 'erp_unmatched' }
]

const CITY_OPTIONS = [
  '长沙市',
  '张家界',
  '岳阳市',
  '株洲市',
  '湘潭市',
  '衡阳市',
  '邵阳市',
  '郴州市',
  '常德市',
  '益阳市',
  '娄底市',
  '怀化市',
  '永州市',
  '湘西'
]

const DISTRICT_OPTIONS = [
  '芙蓉区',
  '天心区',
  '岳麓区',
  '开福区',
  '雨花区',
  '望城区',
  '长沙县',
  '浏阳市',
  '宁乡市',
  '永定区',
  '武陵源区',
  '慈利县',
  '桑植县'
]
const formOpen = ref(false)
const householdOpen = ref(false)
const householdBuilding = ref(null)
const householdPhase = ref('设计')
const householdLoading = ref(false)
const householdProjects = ref([])
const designerProfileOpen = ref(false)
const designerProfileQuery = ref(null)
const managerQualOpen = ref(false)
const managerQualTitle = ref('')
const managerQualImages = ref([])
const rosterAccess = ref(null)
const rosterScoped = computed(() => isRosterScoped(rosterAccess.value))

const HOUSEHOLD_PHASES = ['设计', '在建', '竣工']
const BUILDING_ATTRS = ['重点楼盘', '现盘', '期盘']
const BUILDING_ATTR_FILTERS = ['重点楼盘', '普通楼盘', '现盘', '期盘']
const KEY_BUILDING_ATTR = '重点楼盘'
const NORMAL_BUILDING_ATTR = '普通楼盘'
const BUILDING_TYPES = ['毛坯', '精装']
const form = reactive({
  name: '',
  alias: '',
  code: '',
  source: 'ERP',
  province: '湖南省',
  city: '长沙市',
  district: '',
  address: '',
  attr: '重点楼盘',
  type: '毛坯',
  company: '',
  creator: '',
  developer: '',
  propertyCompany: '暂无资料',
  pricePerSqm: '8500',
  designUnits: 0,
  buildingUnits: 0,
  completedUnits: 0
})

function buildListParams() {
  const params = {}
  const tab = linkageFilter.value
  if (tab) params.link_tab = tab
  const kw = keyword.value.trim()
  if (kw) params.keyword = kw
  if (cityFilter.value) params.city = cityFilter.value
  if (districtFilter.value) params.district = districtFilter.value
  if (typeFilter.value) params.type = typeFilter.value
  if (attrFilter.value) params.attr = attrFilter.value
  params.page = listPage.value
  params.page_size = pageSize.value
  return params
}

function onSearchOrRefresh() {
  listPage.value = 1
  load()
}

function onTablePageChange(page, size) {
  listPage.value = page
  pageSize.value = size
  load()
}

async function load() {
  loading.value = true
  try {
    const data = await estateBuildingApi.listBuildings(buildListParams())
    rows.value = Array.isArray(data?.buildings) ? data.buildings : []
    listTotal.value = Number(data?.total ?? rows.value.length)
  } catch (err) {
    message.error(err?.message || '加载楼盘失败')
    rows.value = []
    listTotal.value = 0
  } finally {
    loading.value = false
  }
}

watch([linkageFilter, cityFilter, districtFilter, typeFilter, attrFilter], () => {
  listPage.value = 1
  load()
})

function openDetail(row) {
  router.push({ name: 'AdminPlatformBuildingDetail', params: { id: String(row.id) } })
}

function businessHouseholdUnits(record) {
  if (record == null) return 0
  if (typeof record.totalUnits === 'number' && !Number.isNaN(record.totalUnits)) {
    return record.totalUnits
  }
  const design = Number(record.designUnits) || 0
  const building = Number(record.buildingUnits) || 0
  const completed = Number(record.completedUnits) || 0
  return design + building + completed
}

function estateHouseholdsText(record) {
  const fromApi = String(record?.estateHouseholdsDisplay || '').trim()
  if (fromApi) return fromApi
  const text = String(record?.detailProfile?.households || '').trim()
  return text || '—'
}

function householdUnitsDisplay(record) {
  return `${estateHouseholdsText(record)}/${businessHouseholdUnits(record)}`
}

const householdCounts = computed(() => {
  const row = householdBuilding.value
  if (!row) return { 设计: 0, 在建: 0, 竣工: 0 }
  return {
    设计: row.designUnits ?? 0,
    在建: row.buildingUnits ?? 0,
    竣工: row.completedUnits ?? 0
  }
})

function householdProjectTitle(item) {
  const raw = String(item?.title || item?.address || '').trim()
  return formatDoorNo(raw, { maskEnabled: true })
}

const householdCards = computed(() =>
  householdProjects.value.map((item) => ({
    id: item.id,
    title: householdProjectTitle(item),
    viewable: Boolean(item?.viewable),
    cityShowroom: Boolean(item?.cityShowroom),
    designer: item.designer,
    manager: item.manager,
    showManager: item.showManager
  }))
)

async function loadHouseholdProjects() {
  const row = householdBuilding.value
  if (!row?.id || !householdOpen.value) {
    householdProjects.value = []
    return
  }
  householdLoading.value = true
  try {
    const data = await estateBuildingApi.listBuildingProjects(row.id, { phase: householdPhase.value })
    householdProjects.value = Array.isArray(data?.projects) ? data.projects : []
  } catch (err) {
    householdProjects.value = []
    message.error(err?.message || '加载项目列表失败')
  } finally {
    householdLoading.value = false
  }
}

function openHouseholdModal(row, phase) {
  householdBuilding.value = row
  householdPhase.value = phase
  householdOpen.value = true
  void loadHouseholdProjects()
}

function onHouseholdPhaseChange(phase) {
  householdPhase.value = phase
  void loadHouseholdProjects()
}

function closeHouseholdModal() {
  householdOpen.value = false
  householdBuilding.value = null
}

function openDesignerProfile(person) {
  if (!person?.designerApiName) {
    message.warning('未找到设计师姓名')
    return
  }
  designerProfileQuery.value = {
    name: person.designerApiName,
    store: person.designerApiStore || person.store || ''
  }
  designerProfileOpen.value = true
}

function onDesignerWorks(card) {
  openDesignerProfile(card.designer)
}

function managerQualUrls(person) {
  const rows = person?.pmQualificationImages
  return Array.isArray(rows) ? rows.filter((url) => typeof url === 'string' && url.trim()) : []
}

function onManagerQual(card) {
  const manager = card.manager
  const images = managerQualUrls(manager)
  if (!images.length) {
    message.info(manager?.name ? `${manager.name} 暂无项目经理资质证书` : '暂无项目经理资质证书')
    return
  }
  managerQualTitle.value = `${manager.name} · 家装施工交付工程师证书`
  managerQualImages.value = images.map((url) => assetUrl(url))
  managerQualOpen.value = true
}

function formatStaffLine(person) {
  if (!person?.name) return '—'
  const parts = [person.name, person.store, person.phone].filter(Boolean)
  return parts.join('·')
}

async function toggleEnabled(row, checked) {
  try {
    await estateBuildingApi.patchBuilding(row.id, { enabled: checked })
    row.enabled = checked
    message.success(checked ? '楼盘已启用' : '楼盘已停用')
  } catch (err) {
    message.error(err?.message || '更新楼盘状态失败')
  }
}

function openCreate() {
  Object.assign(form, {
    name: '',
    alias: '',
    code: `L43${Date.now().toString().slice(-8)}`,
    source: 'ERP',
    province: '湖南省',
    city: '长沙市',
    district: '',
    address: '',
    attr: '重点楼盘',
    type: '毛坯',
    company: '',
    creator: '',
    developer: '',
    propertyCompany: '暂无资料',
    pricePerSqm: '8500',
    designUnits: 0,
    buildingUnits: 0,
    completedUnits: 0
  })
  formOpen.value = true
}

async function submitForm() {
  if (!form.name.trim()) {
    message.warning('请输入楼盘名称')
    return Promise.reject(new Error('请输入楼盘名称'))
  }
  saving.value = true
  try {
    const designUnits = Number(form.designUnits) || 0
    await estateBuildingApi.createBuilding({
      name: form.name.trim(),
      alias: form.alias.trim(),
      code: form.code.trim() || undefined,
      source: form.source,
      province: form.province,
      city: form.city,
      district: form.district.trim(),
      address: form.address.trim(),
      attr: form.attr,
      type: form.type,
      company: form.company.trim(),
      creator: form.creator.trim(),
      developer: form.developer.trim(),
      propertyCompany: form.propertyCompany.trim() || '暂无资料',
      pricePerSqm: String(form.pricePerSqm || '').trim() || '8500',
      designUnits,
      buildingUnits: Number(form.buildingUnits) || designUnits,
      completedUnits: Number(form.completedUnits) || designUnits,
      enabled: true
    })
    formOpen.value = false
    message.success('楼盘已保存')
    await load()
  } catch (err) {
    message.error(err?.message || '保存楼盘失败')
    throw err
  } finally {
    saving.value = false
  }
}

function isKeyBuilding(row) {
  return String(row?.attr || '').trim() === KEY_BUILDING_ATTR
}

function toggleKeyAttr(row) {
  const key = isKeyBuilding(row)
  const nextAttr = key ? NORMAL_BUILDING_ATTR : KEY_BUILDING_ATTR
  Modal.confirm({
    title: key ? '取消重点' : '设为重点',
    content: key
      ? `将「${row.name}」改为普通楼盘？`
      : `将「${row.name}」设为重点楼盘？`,
    okText: key ? '取消重点' : '设为重点',
    onOk: async () => {
      const data = await estateBuildingApi.patchBuilding(row.id, { attr: nextAttr })
      const updated = data?.building
      if (updated?.attr) row.attr = updated.attr
      else row.attr = nextAttr
      message.success(key ? '已取消重点' : '已设为重点楼盘')
    }
  })
}

function remove(row) {
  Modal.confirm({
    title: '删除楼盘',
    content: `确认删除「${row.name}」？`,
    okType: 'danger',
    onOk: async () => {
      await estateBuildingApi.deleteBuilding(row.id)
      message.success('已删除')
      await load()
    }
  })
}

function formatPrice(value) {
  const n = String(value ?? '').replace(/[^\d.]/g, '')
  return n ? `${n}元/㎡` : '—'
}

function showEstateManagerPhone(record) {
  const name = String(record?.estateManagerName || '').trim()
  if (!name) return
  const phone = String(record?.estateManagerPhone || '').trim()
  if (!phone) {
    Modal.info({ title: `楼盘经理 · ${name}`, content: '未在花名册中匹配到手机号' })
    return
  }
  Modal.info({ title: `楼盘经理 · ${name}`, content: phone })
}

function formatCreatedAt(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const pad = (part) => String(part).padStart(2, '0')
  return `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

async function initPage() {
  try {
    rosterAccess.value = await loadEstateRosterAccess()
  } catch {
    rosterAccess.value = null
  }
  await load()
}

onMounted(() => {
  initPage()
  syncTableStickyOffset()
  window.addEventListener('resize', syncTableStickyOffset)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncTableStickyOffset)
})

watch([keyword, cityFilter, districtFilter, typeFilter, attrFilter, linkageFilter], () => {
  requestAnimationFrame(syncTableStickyOffset)
})
</script>

<template>
  <div class="admin-platform-page">
    <PageHeader title="楼盘管理" show-border>
      <template #actions>
        <a-button v-if="!rosterScoped" type="primary" @click="openCreate">
          <template #icon><Plus :size="16" /></template>
          新增楼盘
        </a-button>
      </template>
    </PageHeader>

    <div class="page-body">
      <div ref="toolbarRef" class="toolbar toolbar-sticky">
        <a-input
          v-model:value="keyword"
          allow-clear
          placeholder="搜索楼盘名称 / 开发商 / 地址"
          class="search"
          @press-enter="onSearchOrRefresh"
        >
          <template #prefix><Search :size="16" /></template>
        </a-input>
        <a-select
          v-model:value="linkageFilter"
          class="toolbar-filter"
          :options="LINKAGE_FILTER_OPTIONS"
        />
        <a-select
          v-model:value="cityFilter"
          allow-clear
          placeholder="所属区域"
          class="toolbar-filter"
          :options="CITY_OPTIONS.map((c) => ({ label: c, value: c }))"
        />
        <a-select
          v-model:value="districtFilter"
          allow-clear
          placeholder="所属区县"
          class="toolbar-filter"
          :options="DISTRICT_OPTIONS.map((d) => ({ label: d, value: d }))"
        />
        <a-select
          v-model:value="typeFilter"
          allow-clear
          placeholder="楼盘类型"
          class="toolbar-filter"
          :options="BUILDING_TYPES.map((t) => ({ label: t, value: t }))"
        />
        <a-select
          v-model:value="attrFilter"
          allow-clear
          placeholder="楼盘属性"
          class="toolbar-filter"
          :options="BUILDING_ATTR_FILTERS.map((a) => ({ label: a, value: a }))"
        />
        <a-button @click="onSearchOrRefresh"><RefreshCw :size="15" /> 刷新</a-button>
        <span class="hint">共 {{ listTotal }} 条 · 数据已落库</span>
      </div>

      <a-table
        class="building-list-table"
        :data-source="rows"
        :loading="loading"
        row-key="id"
        :sticky="tableSticky"
        :pagination="{
          current: listPage,
          pageSize,
          total: listTotal,
          showSizeChanger: true,
          pageSizeOptions: ['10', '20', '50'],
          showTotal: (t) => `共 ${t} 条`,
          onChange: onTablePageChange
        }"
        :scroll="{ x: TABLE_SCROLL_X }"
      >
        <a-table-column title="序号" key="seq" :width="64" fixed="left">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="楼盘编码" data-index="code" key="code" :width="136" fixed="left" />
        <a-table-column title="楼盘名称" data-index="name" key="name" :width="140" fixed="left">
          <template #default="{ record }">
            <a-button type="link" class="link-name" @click="openDetail(record)">{{ record.name }}</a-button>
          </template>
        </a-table-column>
        <a-table-column
          title="楼盘别名"
          data-index="alias"
          key="alias"
          :width="ALIAS_COLUMN_WIDTH"
          fixed="left"
          class-name="col-wrap-text"
        >
          <template #default="{ record }">
            <a-tooltip v-if="record.alias" :title="record.alias" placement="topLeft">
              <span class="cell-wrap-text">{{ record.alias }}</span>
            </a-tooltip>
            <span v-else class="muted">—</span>
          </template>
        </a-table-column>
        <a-table-column title="状态" key="enabled" :width="72" fixed="left">
          <template #default="{ record }">
            <a-switch size="small" :checked="record.enabled" @change="(v) => toggleEnabled(record, v)" />
          </template>
        </a-table-column>
        <a-table-column title="楼盘属性" data-index="attr" key="attr" :width="110">
          <template #default="{ record }">{{ record.attr || '—' }}</template>
        </a-table-column>
        <a-table-column title="楼盘经理" key="estateManager" :width="120">
          <template #default="{ record }">
            <a-button
              v-if="record.estateManagerName"
              type="link"
              class="link-name"
              @click="showEstateManagerPhone(record)"
            >{{ record.estateManagerName }}</a-button>
            <span v-else class="muted">—</span>
          </template>
        </a-table-column>
        <a-table-column title="楼盘类型" data-index="type" key="type" :width="96">
          <template #default="{ record }">{{ record.type || '—' }}</template>
        </a-table-column>
        <a-table-column title="创建时间" key="createdAt" :width="168">
          <template #default="{ record }">{{ formatCreatedAt(record.createdAt) }}</template>
        </a-table-column>
        <a-table-column title="楼盘总户数/业务总户数" key="householdUnits" :width="168">
          <template #default="{ record }">{{ householdUnitsDisplay(record) }}</template>
        </a-table-column>
        <a-table-column title="设计(户数)" key="designUnits" :width="100">
          <template #default="{ record }">
            <a-button type="link" class="unit-link" @click="openHouseholdModal(record, '设计')">
              {{ record.designUnits }}
            </a-button>
          </template>
        </a-table-column>
        <a-table-column title="在建(户数)" key="buildingUnits" :width="100">
          <template #default="{ record }">
            <a-button type="link" class="unit-link" @click="openHouseholdModal(record, '在建')">
              {{ record.buildingUnits }}
            </a-button>
          </template>
        </a-table-column>
        <a-table-column title="竣工(户数)" key="completedUnits" :width="100">
          <template #default="{ record }">
            <a-button type="link" class="unit-link" @click="openHouseholdModal(record, '竣工')">
              {{ record.completedUnits }}
            </a-button>
          </template>
        </a-table-column>
        <a-table-column title="开发商" data-index="developer" key="developer" :width="200" ellipsis />
        <a-table-column
          title="物业名称"
          data-index="propertyCompany"
          key="propertyCompany"
          :width="PROPERTY_COLUMN_WIDTH"
          class-name="col-wrap-text"
        >
          <template #default="{ record }">
            <a-tooltip
              v-if="record.propertyCompany && record.propertyCompany !== '暂无资料'"
              :title="record.propertyCompany"
              placement="topLeft"
            >
              <span class="cell-wrap-text">{{ record.propertyCompany }}</span>
            </a-tooltip>
            <span v-else class="muted">—</span>
          </template>
        </a-table-column>
        <a-table-column title="当前售价/㎡" key="pricePerSqm" :width="120">
          <template #default="{ record }">{{ formatPrice(record.pricePerSqm) }}</template>
        </a-table-column>
        <a-table-column title="省" data-index="province" key="province" :width="88" />
        <a-table-column title="市" data-index="city" key="city" :width="88" />
        <a-table-column title="区/县" data-index="district" key="district" :width="96" />
        <a-table-column title="详细地址" data-index="address" key="address" :width="240" ellipsis />
        <a-table-column title="数据来源" key="linkageLabel" :width="120">
          <template #default="{ record }">{{ record.linkageLabel || record.source || '—' }}</template>
        </a-table-column>
        <a-table-column title="所属门店" data-index="company" key="company" :width="112" />
        <a-table-column title="操作" key="action" fixed="right" :width="200">
          <template #default="{ record }">
            <a-button type="link" size="small" @click="openDetail(record)">详情</a-button>
            <a-button v-if="!rosterScoped" type="link" size="small" danger @click="remove(record)">
              删除
            </a-button>
            <a-button
              type="link"
              size="small"
              :class="isKeyBuilding(record) ? 'action-key-cancel' : 'action-key-set'"
              @click="toggleKeyAttr(record)"
            >{{ isKeyBuilding(record) ? '取消重点' : '设为重点' }}</a-button>
          </template>
        </a-table-column>
      </a-table>
    </div>

    <a-modal
      v-model:open="householdOpen"
      :title="householdBuilding?.name || '户数明细'"
      width="560px"
      destroy-on-close
      :footer="null"
      class="household-modal"
      @cancel="closeHouseholdModal"
    >
      <div class="household-tabs">
        <button
          v-for="phase in HOUSEHOLD_PHASES"
          :key="phase"
          type="button"
          class="household-tab"
          :class="{ active: householdPhase === phase }"
          @click="onHouseholdPhaseChange(phase)"
        >
          {{ phase }}({{ householdCounts[phase] }})
        </button>
      </div>
      <a-spin :spinning="householdLoading">
      <div class="household-list">
        <article
          v-for="card in householdCards"
          :key="card.id"
          class="household-card"
          :class="{ 'has-manager': card.showManager }"
        >
          <h4 class="household-card-title">
            <span>{{ card.title }}</span>
            <span v-if="card.cityShowroom" class="household-city-showroom-tag">【城市实景样板间】</span>
            <span v-if="card.viewable" class="household-viewable-tag">【可带看】</span>
          </h4>
          <p class="household-sep" />
          <p class="household-line">
            设计师：
            <a class="designer-link" @click.prevent="openDesignerProfile(card.designer)">
              {{ formatStaffLine(card.designer) }}
            </a>
          </p>
          <p v-if="card.showManager" class="household-line">
            项目经理：
            <a class="designer-link" @click.prevent="message.info(`联系 ${formatStaffLine(card.manager)}`)">
              {{ formatStaffLine(card.manager) }}
            </a>
          </p>
          <div class="card-actions">
            <a-button type="primary" size="small" @click="onDesignerWorks(card)">设计师作品</a-button>
            <a-button
              v-if="card.showManager"
              type="primary"
              size="small"
              :disabled="!managerQualUrls(card.manager).length"
              @click="onManagerQual(card)"
            >
              项目经理资质
            </a-button>
          </div>
        </article>
        <p v-if="!householdCards.length && !householdLoading" class="household-empty">暂无{{ householdPhase }}项目</p>
      </div>
      </a-spin>
      <div class="household-footer">
        <a-button class="household-cancel" @click="closeHouseholdModal">取消</a-button>
        <a-button type="primary" danger @click="closeHouseholdModal">确定</a-button>
      </div>
    </a-modal>

    <DesignerProfileModal v-model:open="designerProfileOpen" :query="designerProfileQuery" />

    <a-modal
      v-model:open="managerQualOpen"
      :title="managerQualTitle || '项目经理资质'"
      width="720px"
      :footer="null"
      destroy-on-close
    >
      <div class="pm-qual-gallery">
        <img v-for="(src, index) in managerQualImages" :key="index" :src="src" alt="项目经理资质证书" />
      </div>
    </a-modal>

    <a-modal
      v-model:open="formOpen"
      title="新增楼盘"
      ok-text="保存"
      width="640px"
      :confirm-loading="saving"
      @ok="submitForm"
    >
      <a-form layout="vertical" class="form-grid">
        <a-form-item label="楼盘名称" required><a-input v-model:value="form.name" maxlength="80" /></a-form-item>
        <a-form-item label="楼盘别名"><a-input v-model:value="form.alias" maxlength="80" placeholder="选填" /></a-form-item>
        <a-form-item label="楼盘编码"><a-input v-model:value="form.code" maxlength="32" /></a-form-item>
        <a-form-item label="楼盘属性" required>
          <a-select v-model:value="form.attr" class="full">
            <a-select-option v-for="item in BUILDING_ATTRS" :key="item" :value="item">{{ item }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="楼盘类型" required>
          <a-select v-model:value="form.type" class="full">
            <a-select-option v-for="item in BUILDING_TYPES" :key="item" :value="item">{{ item }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="开发商"><a-input v-model:value="form.developer" maxlength="80" /></a-form-item>
        <a-form-item label="设计(户数)"><a-input-number v-model:value="form.designUnits" :min="0" class="full" /></a-form-item>
        <a-form-item label="在建(户数)"><a-input-number v-model:value="form.buildingUnits" :min="0" class="full" /></a-form-item>
        <a-form-item label="竣工(户数)"><a-input-number v-model:value="form.completedUnits" :min="0" class="full" /></a-form-item>
        <a-form-item label="当前售价(元/㎡)"><a-input v-model:value="form.pricePerSqm" /></a-form-item>
        <a-form-item label="区/县"><a-input v-model:value="form.district" /></a-form-item>
        <a-form-item label="所属门店"><a-input v-model:value="form.company" /></a-form-item>
        <a-form-item label="详细地址" class="span-2"><a-textarea v-model:value="form.address" :rows="2" /></a-form-item>
      </a-form>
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
    width: min(360px, 100%);
  }

  .toolbar-filter {
    width: 148px;
  }

  .hint {
    margin-left: auto;
    color: var(--gray-500);
    font-size: 13px;
  }
}

.toolbar-sticky {
  position: sticky;
  top: 0;
  z-index: 12;
  margin-bottom: 16px;
  padding: 4px 0 12px;
  background: var(--gray-0);
  box-shadow: 0 1px 0 var(--gray-100);
}

.building-list-table {
  :deep(.col-wrap-text) {
    vertical-align: top;
  }

  :deep(.cell-wrap-text) {
    display: -webkit-box;
    overflow: hidden;
    text-overflow: ellipsis;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    line-height: 1.45;
    word-break: break-all;
    white-space: normal;
  }
}

.action-key-cancel {
  color: #fa8c16 !important;
}
.action-key-set {
  color: var(--gray-700) !important;
}

.link-name,
.unit-link {
  padding: 0;
}

.muted {
  color: var(--gray-500);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;

  .span-2 {
    grid-column: span 2;
  }

  .full {
    width: 100%;
  }
}

.household-tabs {
  display: flex;
  gap: 20px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--gray-100);
}

.household-tab {
  padding: 8px 2px 10px;
  border: none;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  background: none;
  color: var(--gray-700);
  font-size: 15px;
  cursor: pointer;

  &.active {
    border-bottom-color: var(--main-color);
    color: var(--main-700);
    font-weight: 600;
  }
}

.household-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: min(420px, 52vh);
  overflow-y: auto;
}

.household-card {
  position: relative;
  padding: 14px 16px 44px;
  border: 1px solid var(--gray-100);
  border-radius: 8px;
  background: var(--gray-0);

  &.has-manager {
    padding-bottom: 52px;
  }

  h4,
  .household-card-title {
    margin: 0 0 10px;
    font-size: 15px;
    font-weight: 600;
    color: var(--gray-1000);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
}

.household-city-showroom-tag {
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-primary, #1677ff);
}

.household-viewable-tag {
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-error, #c62828);
}

.household-sep {
  height: 0;
  margin: 0 0 10px;
  border: none;
  border-top: 1px dashed var(--gray-200);
}

.household-line {
  margin: 0 0 8px;
  font-size: 14px;
  color: var(--gray-800);

  &:last-of-type {
    margin-bottom: 0;
  }
}

.designer-link {
  color: var(--main-600);
  text-decoration: underline;
  text-decoration-style: dashed;
  text-underline-offset: 3px;
  cursor: pointer;
}

.card-actions {
  position: absolute;
  right: 16px;
  bottom: 12px;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.household-empty {
  margin: 24px 0;
  color: var(--gray-500);
  text-align: center;
}

.household-footer {
  display: flex;
  justify-content: center;
  gap: 16px;
  margin-top: 20px;
  padding-top: 8px;
}

:deep(.household-cancel) {
  border-color: var(--color-error-500);
  color: var(--color-error-700);
}

.pm-qual-gallery {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 70vh;
  overflow: auto;

  img {
    width: 100%;
    border: 1px solid var(--gray-100);
    border-radius: 8px;
    background: var(--gray-0);
  }
}
</style>