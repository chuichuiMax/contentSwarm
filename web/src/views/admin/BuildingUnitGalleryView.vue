<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { ArrowLeft } from 'lucide-vue-next'
import { estateBuildingApi } from '@/apis/estate_building_api'
import { adminPlatformStore } from '@/utils/adminPlatformStore'
import { ensureAdminPlatformBundle } from '@/utils/adminPlatformBundleSync'
import { useUserStore } from '@/stores/user'
import BuildingUnitFolderView from '@/views/admin/BuildingUnitFolderView.vue'
import { UNIT_GALLERY_MATERIAL_TABS } from '@/constants/unitGalleryMaterialTabs'
import { normalizeUnitGalleryViewScheme } from '@/constants/unitGallerySchemes'
import { ensureUnitGalleryFolder } from '@/utils/unitGalleryFolder'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const building = ref(null)
const folders = ref([])
const keyword = ref('')
const createOpen = ref(false)
const editingFolderId = ref('')
const form = reactive({
  buildingNo: '',
  roomNo: '',
  area: '',
  remark: ''
})

const buildingId = computed(() => String(route.params.id || ''))
const unitId = computed(() => String(route.query.unit || ''))
const showFolderList = computed(() => !unitId.value)

function floorPlanUnit(id) {
  const key = String(id || '')
  if (!key) return null
  const plans = building.value?.floorPlans
  if (Array.isArray(plans)) {
    const hit = plans.find((unit) => String(unit.id) === key)
    if (hit) return hit
  }
  return adminPlatformStore.unitsForBuilding(buildingId.value).find((unit) => String(unit.id) === key) || null
}

const currentUnit = computed(() => (unitId.value ? floorPlanUnit(unitId.value) : null))

function queryMaterialTab() {
  const tab = String(route.query.tab || '').trim()
  return UNIT_GALLERY_MATERIAL_TABS.includes(tab) ? tab : '平面图'
}

const materialTab = computed(() => queryMaterialTab())
const materialScheme = computed(() => normalizeUnitGalleryViewScheme(route.query.scheme))

const activeFolder = computed(() => {
  const folderId = String(route.query.folder || '')
  if (!folderId) return null
  return folders.value.find((row) => String(row.id) === folderId) || null
})

const filteredFolders = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return folders.value
  return folders.value.filter((row) =>
    [
      row.name,
      row.remark,
      row.buildingNo,
      row.roomNo,
      row.area,
      row.createdBy,
      formatGalleryCreatedAt(row.createdAt)
    ]
      .join(' ')
      .toLowerCase()
      .includes(q)
  )
})

function loadFolders() {
  folders.value = adminPlatformStore.unitGalleriesForBuilding(buildingId.value, unitId.value)
}

function galleryLocation(extra = {}) {
  const query = {}
  if (unitId.value) query.unit = unitId.value
  if (unitId.value && !extra.tab && route.query.tab) query.tab = materialTab.value
  if (unitId.value && !extra.scheme && route.query.scheme) query.scheme = materialScheme.value
  return {
    name: 'AdminPlatformBuildingUnitGallery',
    params: { id: buildingId.value },
    query: { ...query, ...extra }
  }
}

async function loadBuilding() {
  await ensureAdminPlatformBundle()
  try {
    const data = await estateBuildingApi.getBuilding(buildingId.value)
    building.value = data?.building ?? null
  } catch (err) {
    message.error(err?.message || '加载楼盘失败')
    building.value = null
  }
  if (!building.value) {
    message.error('未找到该楼盘')
    router.replace({ name: 'AdminPlatformBuildings' })
    return
  }
  if (unitId.value) {
    const unit = floorPlanUnit(unitId.value) || { id: unitId.value }
    ensureUnitGalleryFolder(adminPlatformStore, {
      buildingId: buildingId.value,
      unit,
      username: userStore.username || '当前用户',
      estateName: building.value?.name
    })
  }
  loadFolders()

  const folderId = String(route.query.folder || '')
  if (unitId.value) {
    const defaultFolder =
      folders.value[0] ||
      ensureUnitGalleryFolder(adminPlatformStore, {
        buildingId: buildingId.value,
        unit: floorPlanUnit(unitId.value) || { id: unitId.value },
        username: userStore.username || '当前用户',
        estateName: building.value?.name
      })
    const targetFolderId = folderId || (defaultFolder ? String(defaultFolder.id) : '')
    if (targetFolderId) {
      const nextQuery = {
        folder: targetFolderId,
        tab: materialTab.value,
        scheme: materialScheme.value
      }
      if (
        folderId !== targetFolderId ||
        String(route.query.tab || '') !== nextQuery.tab ||
        normalizeUnitGalleryViewScheme(route.query.scheme) !== nextQuery.scheme
      ) {
        router.replace(galleryLocation(nextQuery))
      }
    }
    return
  }

  if (folderId && !folders.value.some((row) => String(row.id) === folderId)) {
    message.warning('未找到该户型图库')
    router.replace(galleryLocation())
  }
}

function goBack() {
  router.push({
    name: 'AdminPlatformBuildingDetail',
    params: { id: buildingId.value },
    query: { tab: '户型' }
  })
}

function resetForm() {
  form.buildingNo = ''
  form.roomNo = ''
  form.area = ''
  form.remark = ''
}

function closeFolderModal() {
  createOpen.value = false
  editingFolderId.value = ''
}

function openFolder(folder) {
  router.push(galleryLocation({ folder: folder.id }))
}

function closeFolder() {
  if (unitId.value) {
    goBack()
    return
  }
  router.push(galleryLocation())
}

function openCreate() {
  if (!unitId.value) {
    message.warning('请从具体户型进入后再新建图库')
    return
  }
  editingFolderId.value = ''
  resetForm()
  createOpen.value = true
}

function openEdit(folder) {
  if (!folder) return
  editingFolderId.value = String(folder.id)
  form.buildingNo = String(folder.buildingNo || '').trim()
  form.roomNo = String(folder.roomNo || '').trim()
  form.area = String(folder.area || '').trim()
  form.remark = String(folder.remark || '').trim()
  createOpen.value = true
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

function removeFolder(folder) {
  if (!folder) return
  Modal.confirm({
    title: '删除户型图库',
    content: `确认删除「${folder.name}」？文件夹内的图片与链接将从列表移除。`,
    okType: 'danger',
    onOk: () => {
      const fid = String(folder.id)
      const galleries = adminPlatformStore.loadUnitGalleries().filter((row) => String(row.id) !== fid)
      if (!adminPlatformStore.saveUnitGalleries(galleries)) {
        message.error('删除失败')
        return
      }
      rememberDeleted('unitGalleries', fid)

      const tombstones = adminPlatformStore.loadDeletedRowIds()
      const images = adminPlatformStore.loadUnitGalleryImages()
      const removedImageIds = images
        .filter((row) => String(row.folderId) === fid)
        .map((row) => String(row.id))
      adminPlatformStore.saveUnitGalleryImages(images.filter((row) => String(row.folderId) !== fid))

      const links = adminPlatformStore.loadUnitGalleryLinks()
      const removedLinkIds = links
        .filter((row) => String(row.folderId) === fid)
        .map((row) => String(row.id))
      adminPlatformStore.saveUnitGalleryLinks(links.filter((row) => String(row.folderId) !== fid))

      const blockedImages = new Set([...(tombstones.unitGalleryImages || []), ...removedImageIds])
      const blockedLinks = new Set([...(tombstones.unitGalleryLinks || []), ...removedLinkIds])
      adminPlatformStore.saveDeletedRowIds({
        ...tombstones,
        unitGalleries: [...new Set([...(tombstones.unitGalleries || []), fid])],
        unitGalleryImages: [...blockedImages],
        unitGalleryLinks: [...blockedLinks]
      })

      if (String(route.query.folder || '') === fid) {
        router.replace(galleryLocation())
      }
      loadFolders()
      message.success('已删除')
    }
  })
}

function folderName(buildingNo, roomNo, area) {
  return `${buildingNo}栋${roomNo}室·${area}㎡`
}

function galleryLinkLabel(folder) {
  if (!folder) return '—'
  const buildingNo = String(folder.buildingNo || '').trim()
  const roomNo = String(folder.roomNo || '').trim()
  const area = String(folder.area || '').trim()
  if (buildingNo && roomNo && area) return `${buildingNo}栋${roomNo}室·${area}㎡`
  return folder.name || '—'
}

function galleryBuildingLabel(folder) {
  const buildingNo = String(folder?.buildingNo || '').trim()
  return buildingNo ? `${buildingNo}栋` : '—'
}

function galleryRoomLabel(folder) {
  const roomNo = String(folder?.roomNo || '').trim()
  return roomNo ? `${roomNo}室` : '—'
}

function formatGalleryCreatedAt(raw) {
  const text = String(raw || '').trim()
  if (!text) return '—'
  const d = new Date(text.includes('T') ? text : text.replace(/\./g, '-'))
  if (Number.isNaN(d.getTime())) return text
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}.${pad(d.getMonth() + 1)}.${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function submitSave() {
  const buildingNo = form.buildingNo.trim()
  const roomNo = form.roomNo.trim()
  const areaText = form.area.trim().replace(/㎡$/, '')
  const areaValue = Number(areaText)
  if (!buildingNo || !roomNo) {
    message.warning('请填写栋和室')
    return
  }
  if (!areaText || !Number.isFinite(areaValue) || areaValue <= 0) {
    message.warning('请填写面积')
    return
  }
  const area = String(areaValue)
  const name = folderName(buildingNo, roomNo, area)
  const all = adminPlatformStore.loadUnitGalleries()
  const editId = editingFolderId.value
  const duplicated = all.some(
    (row) =>
      String(row.id) !== editId &&
      String(row.buildingId) === buildingId.value &&
      String(row.unitId || '') === unitId.value &&
      row.name === name
  )
  if (duplicated) {
    message.warning('该户型图库已存在')
    return
  }
  if (editId) {
    const index = all.findIndex((row) => String(row.id) === editId)
    if (index < 0) {
      message.error('未找到该户型图库')
      return
    }
    const prev = all[index]
    all[index] = {
      ...prev,
      buildingNo,
      roomNo,
      area,
      name,
      remark: form.remark.trim()
    }
    if (!adminPlatformStore.saveUnitGalleries(all)) {
      message.error('保存失败，请稍后重试')
      return
    }
    createOpen.value = false
    editingFolderId.value = ''
    loadFolders()
    message.success('户型图库已更新')
    return
  }
  if (!unitId.value) {
    message.warning('请从具体户型进入后再新建图库')
    return
  }
  all.unshift({
    id: `ug-${Date.now()}`,
    buildingId: buildingId.value,
    buildingNo,
    roomNo,
    area,
    name,
    unitId: unitId.value,
    remark: form.remark.trim(),
    createdBy: userStore.username || '当前用户',
    createdAt: new Date().toISOString()
  })
  if (!adminPlatformStore.saveUnitGalleries(all)) {
    message.error('保存失败，请稍后重试')
    return
  }
  loadFolders()
  createOpen.value = false
  message.success('户型图库已创建')
}

watch(
  () => [route.params.id, route.query.unit, route.query.folder, route.query.tab, route.query.scheme],
  loadBuilding
)

onMounted(loadBuilding)
</script>

<template>
  <BuildingUnitFolderView
    v-if="building && activeFolder"
    :building="building"
    :folder="activeFolder"
    :initial-tab="materialTab"
    :initial-scheme="materialScheme"
    :unit-material-mode="Boolean(unitId)"
    @back="closeFolder"
    @tab-change="(tab) => router.replace(galleryLocation({ folder: activeFolder.id, tab }))"
    @scheme-change="(scheme) => router.replace(galleryLocation({ folder: activeFolder.id, scheme }))"
  />
  <div v-else-if="building && showFolderList" class="admin-platform-page">
    <div class="gallery-head">
      <a-breadcrumb>
        <a-breadcrumb-item>工作区</a-breadcrumb-item>
        <a-breadcrumb-item>
          <a-button type="link" class="crumb-link" @click="goBack">楼盘管理 - 户型 - 图库</a-button>
        </a-breadcrumb-item>
        <a-breadcrumb-item>{{ building.name }}</a-breadcrumb-item>
      </a-breadcrumb>
      <div class="gallery-title-row">
        <a-button type="link" class="back-link" @click="goBack">
          <ArrowLeft :size="16" />返回
        </a-button>
        <h1>{{ building.name }}</h1>
        <a-button type="primary" @click="openCreate">新建户型图库</a-button>
      </div>
    </div>

    <div class="page-body">
      <a-input
        v-model:value="keyword"
        allow-clear
        placeholder="输入搜索关键词"
        class="search"
      />
      <a-table
        :data-source="filteredFolders"
        row-key="id"
        :pagination="{ pageSize: 10, showTotal: (total) => `共 ${total} 条` }"
        :locale="{ emptyText: keyword.trim() ? '没有匹配的户型图库' : '还没有户型图库' }"
      >
        <a-table-column title="序号" key="idx" :width="72">
          <template #default="{ index }">{{ index + 1 }}</template>
        </a-table-column>
        <a-table-column title="图库名称" key="name" :width="200">
          <template #default="{ record }">
            <a-button
              type="link"
              class="gallery-name-link"
              :title="record.remark || galleryLinkLabel(record)"
              @click="openFolder(record)"
            >
              {{ galleryLinkLabel(record) }}
            </a-button>
          </template>
        </a-table-column>
        <a-table-column title="楼栋" key="buildingNo" :width="96">
          <template #default="{ record }">{{ galleryBuildingLabel(record) }}</template>
        </a-table-column>
        <a-table-column title="门牌号" key="roomNo" :width="96">
          <template #default="{ record }">{{ galleryRoomLabel(record) }}</template>
        </a-table-column>
        <a-table-column title="面积(㎡)" data-index="area" key="area" :width="96" />
        <a-table-column title="创建人" key="createdBy" :width="100">
          <template #default="{ record }">{{ record.createdBy || '—' }}</template>
        </a-table-column>
        <a-table-column title="创建时间" key="createdAt" :width="180">
          <template #default="{ record }">{{ formatGalleryCreatedAt(record.createdAt) }}</template>
        </a-table-column>
        <a-table-column title="操作" key="action" fixed="right" :width="120">
          <template #default="{ record }">
            <a-button type="link" size="small" @click="openEdit(record)">编辑</a-button>
            <a-button type="link" size="small" danger @click="removeFolder(record)">删除</a-button>
          </template>
        </a-table-column>
      </a-table>
    </div>

    <a-modal
      v-model:open="createOpen"
      :title="editingFolderId ? '编辑户型图库' : '新建户型图库'"
      width="720px"
      destroy-on-close
      @cancel="closeFolderModal"
    >
      <template #footer>
        <a-button @click="closeFolderModal">取消</a-button>
        <a-button type="primary" @click="submitSave">确定</a-button>
      </template>
      <div class="gallery-form">
        <div class="form-row">
          <span class="form-label">楼盘名称</span>
          <a-input :value="building.name" disabled />
        </div>
        <div class="form-row">
          <span class="form-label required">详细地址</span>
          <div class="address-inputs">
            <a-input v-model:value="form.buildingNo" placeholder="例如：8" />
            <span>栋</span>
            <a-input v-model:value="form.roomNo" placeholder="例如：808" />
            <span>室</span>
          </div>
        </div>
        <div class="form-row">
          <span class="form-label required">面积㎡</span>
          <a-input v-model:value="form.area" placeholder="请输入面积" />
        </div>
        <div class="form-row">
          <span class="form-label">备注</span>
          <a-textarea
            v-model:value="form.remark"
            :rows="3"
            maxlength="255"
            placeholder="请说明图库收纳的图片范围，方便团队快速判断"
          />
        </div>
      </div>
    </a-modal>
  </div>
</template>

<style scoped lang="less">
.admin-platform-page {
  min-height: 100%;
  background: var(--gray-0);
}

.gallery-head {
  padding: 16px var(--page-padding) 0;
}

.crumb-link {
  padding: 0;
  height: auto;
}

.gallery-title-row {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  margin-top: 16px;

  h1 {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    text-align: center;
  }

  .ant-btn-primary {
    justify-self: end;
  }
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  justify-self: start;
  padding: 0;
  height: auto;
}

.page-body {
  padding: 20px var(--page-padding) 40px;
}

.search {
  width: min(320px, 100%);
  margin-bottom: 16px;
}

.gallery-name-link {
  max-width: 100%;
  padding: 0;
  height: auto;
  white-space: normal;
  text-align: left;
  word-break: break-all;
}

.gallery-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding-top: 8px;
}

.form-row {
  display: grid;
  grid-template-columns: 96px 1fr;
  align-items: start;
  gap: 12px;
}

.form-label {
  padding-top: 6px;
  color: var(--gray-800);
  text-align: right;

  &.required::before {
    margin-right: 2px;
    color: var(--color-error-600);
    content: '*';
  }
}

.address-inputs {
  display: flex;
  align-items: center;
  gap: 8px;

  .ant-input {
    flex: 1;
  }

  span {
    flex: none;
    color: var(--gray-800);
  }
}
</style>
