<template>
  <div class="talking-form">
    <div class="form-scroll">
      <p class="hint">先看案例图写旁白，再生成分镜脚本。生成后的记录在右侧。</p>
      <div class="field-block">
        <div class="field-head">
          <label class="required-label"><span class="req">*</span>案例图</label>
          <button type="button" class="clear-btn" @click="clearCases">清空</button>
        </div>
        <p class="material-meta">{{ cases.length }}/{{ maxCases }}·按讲解顺序，可拖动调整</p>
        <div class="material-row">
          <div v-if="cases.length" class="picked">
            <figure
              v-for="(item, index) in cases"
              :key="item.id"
              class="picked-card"
              draggable="true"
              @dragstart="dragIndex = index"
              @dragover.prevent
              @drop="dropCase(index)"
            >
              <div class="picked-thumb">
                <button
                  type="button"
                  class="picked-zoom"
                  :aria-label="`放大预览 ${item.name}`"
                  @click.stop="openPreview(cases, index)"
                >
                  <img :src="item.preview" :alt="item.name" />
                </button>
                <button
                  type="button"
                  class="picked-remove"
                  aria-label="删除"
                  @click.stop="removeCase(item.id)"
                >
                  <X :size="14" />
                </button>
                <span v-if="String(item.id).startsWith('local-')" class="picked-uploading"
                  >上传中</span
                >
              </div>
              <figcaption :title="item.name">
                {{ index + 1 }}. {{ String(item.id).startsWith('local-') ? '上传中' : item.name }}
              </figcaption>
            </figure>
          </div>
          <div class="material-actions">
            <button type="button" class="material-tile" @click="pickUpload" aria-label="上传图片">
              <Plus :size="28" :stroke-width="1.5" />
            </button>
            <button type="button" class="material-tile library" @click="pickerOpen = true">
              <Folder :size="22" :stroke-width="1.75" />
              <span>素材库</span>
            </button>
            <input
              ref="fileInput"
              type="file"
              accept="image/*"
              multiple
              hidden
              @change="onUpload"
            />
          </div>
        </div>
        <p v-if="!cases.length" class="hint">还没有案例图</p>
      </div>

      <label class="switch-row">
        <span>本人形象</span>
        <a-switch v-model:checked="useLikeness" checked-children="开" un-checked-children="关" />
      </label>
      <div v-if="useLikeness" class="field-block">
        <div class="field-head">
          <label class="required-label"><span class="req">*</span>形象照</label>
          <button type="button" class="clear-btn" :disabled="!portrait" @click="clearPortrait">
            清空
          </button>
        </div>
        <div class="material-row">
          <div v-if="portrait" class="picked">
            <figure class="picked-card still">
              <div class="picked-thumb">
                <button
                  type="button"
                  class="picked-zoom"
                  :aria-label="`放大预览 ${portrait.name}`"
                  @click.stop="openPreview([portrait], 0)"
                >
                  <img :src="portrait.preview" :alt="portrait.name" />
                </button>
                <button
                  type="button"
                  class="picked-remove"
                  aria-label="删除"
                  @click.stop="clearPortrait"
                >
                  <X :size="14" />
                </button>
                <span v-if="String(portrait.id).startsWith('local-')" class="picked-uploading"
                  >上传中</span
                >
              </div>
              <figcaption :title="portrait.name">
                {{ String(portrait.id).startsWith('local-') ? '上传中' : portrait.name }}
              </figcaption>
            </figure>
          </div>
          <div class="material-actions">
            <button
              type="button"
              class="material-tile"
              @click="pickPortrait"
              aria-label="上传形象照"
            >
              <Plus :size="28" :stroke-width="1.5" />
            </button>
            <button type="button" class="material-tile library" @click="portraitPickerOpen = true">
              <Folder :size="22" :stroke-width="1.75" />
              <span>素材库</span>
            </button>
            <input ref="portraitInput" type="file" accept="image/*" hidden @change="onPortrait" />
          </div>
        </div>
        <p v-if="!portrait" class="hint">还没有形象照</p>
        <div class="portrait-rules">
          <p class="portrait-rules-title">形象照基本要求</p>
          <p>正面半身或肩部以上，正脸对着镜头，五官清楚。</p>
          <p>画面里只有一个人，不要墨镜、口罩或帽檐遮挡面部。</p>
          <p>光线均匀，面部清晰。服装会作为出镜穿着。</p>
        </div>
      </div>

      <label v-if="ownVoiceEnabled" class="switch-row">
        <span>本人声音</span>
        <a-switch v-model:checked="useOwnVoice" checked-children="开" un-checked-children="关" />
      </label>
      <div v-if="ownVoiceEnabled && useOwnVoice" class="field-block">
        <p class="hint">请按正常语速朗读下面这段，大约 20 秒，读完再上传录音。</p>
        <p class="voice-read-text">{{ voiceReadText }}</p>
        <p class="hint">
          请上传 8 到 30 秒、没有背景音乐的本人说话。超过 30 秒会截取前 30 秒。上传过的声纹会保存，下次可以直接选用。
        </p>
        <p v-if="useLikeness" class="hint">
          本人形象口播：万相 15 秒内用克隆声音，超过 15 秒和 HappyWan 用这段录音作音色参考。
        </p>
        <p class="hint">
          打开本人声音后，旁白会按可朗读时长来写。如果已经生成过旁白，请再点一次生成旁白。
        </p>
        <div v-if="ownVoices.length" class="voice-list">
          <div
            v-for="item in ownVoices"
            :key="item.id"
            class="voice-option"
            :class="{ on: ownVoiceId === item.id }"
          >
            <button type="button" class="voice-pick" @click="ownVoiceId = item.id">
              <span>{{ item.name }}</span>
              <small>{{ Math.round(item.duration_seconds || 0) }}秒</small>
            </button>
            <button
              type="button"
              class="voice-delete"
              :disabled="voiceDeletingId === item.id"
              @click="removeOwnVoice(item)"
            >
              删除
            </button>
          </div>
        </div>
        <p v-else class="hint">还没有保存的声纹，请先上传一段录音。</p>
        <audio
          v-if="selectedOwnVoice?.preview_url"
          class="voice-preview"
          :src="selectedOwnVoice.preview_url"
          controls
        />
        <div class="voice-actions">
          <button type="button" class="text-btn" :disabled="voiceUploading" @click="pickOwnVoice">
            {{ voiceUploading ? '正在保存声纹' : '上传新的录音' }}
          </button>
          <input
            ref="voiceInput"
            type="file"
            accept=".wav,.mp3,.m4a,audio/wav,audio/mpeg,audio/mp4"
            hidden
            @change="onOwnVoice"
          />
        </div>
      </div>

      <div class="field">
        <span>时长</span>
        <div class="durations">
          <button
            v-for="item in durationOptions"
            :key="item.value"
            type="button"
            :class="{ on: duration === item.value }"
            @click="duration = item.value"
          >
            {{ item.label }}
          </button>
        </div>
      </div>

      <div class="field">
        <span>清晰度</span>
        <div class="durations">
          <button
            v-for="item in clarityOptions"
            :key="item.id"
            type="button"
            :class="{ on: clarity === item.value }"
            @click="clarity = item.value"
          >
            {{ item.label
            }}<small v-if="clarityNote(item.value)"> {{ clarityNote(item.value) }}</small>
          </button>
        </div>
      </div>

      <div v-if="tagCombos.length" class="field">
        <span>视频风格</span>
        <div class="durations">
          <button
            v-for="combo in tagCombos"
            :key="combo.id"
            type="button"
            class="style-choice"
            :class="{ on: tagComboSelected(combo) }"
            @click="applyTagCombo(combo)"
          >
            {{ combo.name }}
          </button>
        </div>
        <p class="hint">选中后，分镜画面和成片运镜会按这个风格写。改了风格请再点一次生成分镜。</p>
      </div>

      <label v-if="talkingSubtitleAvailable" class="switch-row">
        <span>空间字幕</span>
        <a-switch
          v-model:checked="subtitleEnabled"
          checked-children="开"
          un-checked-children="关"
        />
      </label>
      <p v-if="talkingSubtitleAvailable && subtitleEnabled" class="hint">{{ spaceHint }}</p>

      <div class="field-block">
        <div class="field-head">
          <label>生成封面</label>
          <a-switch v-model:checked="withCover" checked-children="开" un-checked-children="关" />
        </div>
        <template v-if="withCover">
          <p class="hint">封面默认用第一张案例图。</p>
          <div class="field-head">
            <label class="required-label"
              ><span class="req">*</span>封面标题<span class="label-note">可换行</span></label
            >
            <button type="button" class="clear-btn" @click="coverTitle = ''">清空</button>
          </div>
          <a-textarea
            v-model:value="coverTitle"
            placeholder="示例: 洋湖天序120㎡"
            :rows="2"
            :maxlength="60"
            show-count
          />
          <div class="field-head">
            <label class="required-label"><span class="req">*</span>封面副标题</label>
            <button type="button" class="clear-btn" @click="coverSubtitle = ''">清空</button>
          </div>
          <a-input
            v-model:value="coverSubtitle"
            placeholder="示例: 现代雅致实景案例分享"
            allow-clear
            :maxlength="120"
          />
        </template>
      </div>

      <label class="field">
        <span>讲解要求</span>
        <a-input
          v-model:value="requirements"
          placeholder="讲给谁、强调哪一点。可以不填"
          :maxlength="500"
        />
      </label>

      <div class="field">
        <div class="field-head">
          <span>旁白 {{ narrationCount }}字</span>
          <button
            type="button"
            class="text-btn"
            :disabled="narrating || scripting"
            @click="makeNarration"
          >
            <span v-if="narrating" class="mini-spin" />
            {{ narrating ? '识图中' : '生成旁白' }}
          </button>
        </div>
        <a-spin :spinning="narrating" tip="正在识别图片并写旁白">
          <a-textarea
            v-model:value="narration"
            :disabled="narrating"
            :auto-size="{ minRows: 3, maxRows: 8 }"
            placeholder="生成后可以改"
          />
        </a-spin>
      </div>

      <div class="field">
        <div class="field-head">
          <span>分镜脚本 {{ scriptCount }}/{{ scriptLimit }}</span>
          <button
            type="button"
            class="text-btn"
            :disabled="scripting || narrating || !narration.trim()"
            @click="makeScript"
          >
            <span v-if="scripting" class="mini-spin" />
            {{ scripting ? '生成中' : '生成分镜' }}
          </button>
        </div>
        <a-spin :spinning="scripting" tip="正在生成分镜脚本">
          <a-textarea
            v-model:value="script"
            :disabled="scripting"
            :auto-size="{ minRows: 6, maxRows: 14 }"
            placeholder="每个镜头一段：时长、画面、台词"
          />
        </a-spin>
      </div>
    </div>
    <div class="submit-block">
      <div class="submit-row">
        <div class="quote-lines">
          <p class="quote">预计 {{ estimatedPoints }} 积分</p>
          <p class="quote">账户可用 {{ points.company_balance ?? '-' }}</p>
        </div>
        <a-button type="primary" :loading="submitting" :disabled="!canSubmit" @click="submit"
          >生成口播视频</a-button
        >
      </div>
    </div>

    <MaterialImagePickerModal
      v-model:open="pickerOpen"
      multiple
      :max-selection="maxCases"
      title="选择案例图"
      :description="`按讲解顺序选择，已加入 ${cases.length}/${maxCases}`"
      confirm-text="使用这些图片"
      @select-batch="onLibraryCases"
    />
    <MaterialImagePickerModal
      v-model:open="portraitPickerOpen"
      title="选择形象照"
      description="选择一张正面照"
      confirm-text="使用这张照片"
      @select="onLibraryPortrait"
    />

    <a-modal
      v-model:open="previewOpen"
      class="video-ref-preview-modal"
      :title="previewTitle"
      :footer="null"
      :width="'min(900px, 92vw)'"
      centered
      destroy-on-close
      @cancel="closePreview"
    >
      <div v-if="previewUrl" class="ref-preview-body">
        <img :src="previewUrl" :alt="previewTitle" />
        <div v-if="previewItems.length > 1" class="ref-preview-nav">
          <a-button @click="shiftPreview(-1)">上一张</a-button>
          <span>{{ previewIndex + 1 }} / {{ previewItems.length }}</span>
          <a-button @click="shiftPreview(1)">下一张</a-button>
        </div>
      </div>
    </a-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { Folder, Plus, X } from 'lucide-vue-next'

import MaterialImagePickerModal from '@/components/material/MaterialImagePickerModal.vue'
import { materialLibraryApi } from '@/apis/material_library_api'
import { videoApi } from '@/apis/video_api'
import { isCaseGalleryChild, isEnterpriseCaseGallery } from '@/utils/caseGallery'
import { prepareVideoUploadImage } from '@/utils/materialUploadImage'
import { durationForImageCount, maxImagesForDurationOptions } from '@/utils/videoDuration'

const props = defineProps({
  seedCases: { type: Array, default: () => [] }
})
const emit = defineEmits(['created'])

const talkingSecondsPerImage = 4
const voiceReadText =
  '这套新家进门就是客餐厅，浅色墙面把白天的光留在屋里。客厅连着餐厅，走路很顺。主卧靠窗，拉开窗帘床头就亮。卫生间干湿分开，台面还能收纳。整体干净，住起来轻松。'
const cases = ref([])
const portrait = ref(null)
const useLikeness = ref(false)
const useOwnVoice = ref(false)
const ownVoices = ref([])
const ownVoiceId = ref('')
const voiceUploading = ref(false)
const voiceDeletingId = ref('')
const voiceInput = ref(null)
const duration = ref('')
const clarity = ref('')
const tagIds = ref([])
const subtitleEnabled = ref(false)
const withCover = ref(true)
const coverTitle = ref('')
const coverSubtitle = ref('')
const spaceNames = ref({})
const requirements = ref('')
const narration = ref('')
const script = ref('')
const narrating = ref(false)
const scripting = ref(false)
const submitting = ref(false)
const pickerOpen = ref(false)
const portraitPickerOpen = ref(false)
const fileInput = ref(null)
const portraitInput = ref(null)
const dragIndex = ref(-1)
const previewItems = ref([])
const previewIndex = ref(-1)
const previewUrl = ref('')
let previewObjectUrl = ''
const uploadCategoryId = ref('')
const catalog = ref({ models: [] })
const points = ref({})
const thumbs = ref({})

const durationOptions = computed(() => catalog.value.options?.duration || [])
const maxCases = computed(() => {
  const configured = Number(catalog.value.talking_max_cases)
  if (Number.isFinite(configured) && configured > 0) return configured
  return maxImagesForDurationOptions(durationOptions.value, talkingSecondsPerImage)
})
const clarityOptions = computed(() => catalog.value.options?.clarity || [])
const tagCombos = computed(() => catalog.value.tag_combos || [])
const ownVoiceEnabled = computed(() => catalog.value.own_voice_enabled === true)
const ownVoiceOn = computed(() => ownVoiceEnabled.value && useOwnVoice.value)
const talkingSubtitleAvailable = computed(() => {
  if (catalog.value.subtitle_switch_enabled !== true) return false
  const styles = catalog.value.subtitle_styles
  if (!styles) return true
  return styles.some((item) => item.id === 'dot-center' && item.enabled !== false)
})
const spaceHint = computed(() => {
  const names = cases.value.map((item) => spaceNames.value[item.id]).filter(Boolean)
  if (!cases.value.length) return '先选择案例图，再生成旁白。生成时会记下每张图的空间。'
  if (names.length === cases.value.length) {
    return `已识别空间：${names.map((item) => `· ${item} ·`).join('、')}。成片按这个显示，出现和消失都渐变。`
  }
  return '还没有空间记录。请再点一次生成旁白，识图时会把每张案例图的空间记下来。'
})
const visualTagsById = computed(() => {
  const map = new Map()
  for (const group of catalog.value.tag_groups || []) {
    if (group.code === 'audio') continue
    for (const tag of group.tags || []) map.set(tag.id, tag)
  }
  return map
})
const scriptLimit = computed(() => 1800)
const scriptCount = computed(() => (script.value || '').replace(/\s/g, '').length)
const narrationCount = computed(() => (narration.value || '').replace(/\s/g, '').length)
const estimatedPoints = computed(() => {
  const rate = Number(catalog.value.models?.[0]?.point_rates?.[clarity.value] || 0)
  const seconds = Number(duration.value)
  if (!Number.isFinite(rate) || !Number.isFinite(seconds) || seconds <= 0) return 0
  const cover = withCover.value ? Number(catalog.value.cover_points || 0) : 0
  return Math.round((rate * seconds + cover) * 100) / 100
})
const selectedOwnVoice = computed(
  () => ownVoices.value.find((item) => item.id === ownVoiceId.value) || null
)
const previewOpen = computed({
  get: () => previewIndex.value >= 0,
  set: (open) => {
    if (!open) closePreview()
  }
})
const previewTitle = computed(() => {
  const item = previewItems.value[previewIndex.value]
  if (!item) return '图片'
  return item.name || `图片 ${previewIndex.value + 1}`
})
const canSubmit = computed(
  () =>
    !submitting.value &&
    !narrating.value &&
    !scripting.value &&
    cases.value.length > 0 &&
    !cases.value.some((item) => String(item.id).startsWith('local-')) &&
    narration.value.trim() &&
    script.value.trim() &&
    scriptCount.value <= scriptLimit.value &&
    (!useLikeness.value || (portrait.value && !String(portrait.value.id).startsWith('local-'))) &&
    (!ownVoiceOn.value || Boolean(ownVoiceId.value)) &&
    Boolean(duration.value) &&
    Boolean(clarity.value) &&
    (!withCover.value || (coverTitle.value.trim() && coverSubtitle.value.trim()))
)

function clarityNote(value) {
  return { '480P': '流畅', '720P': '高清', '1080P': '超清', '1440P': '超高清' }[value] || ''
}
function tagComboSelected(combo) {
  const ids = combo.tag_ids || []
  const selected = tagIds.value.filter((id) => visualTagsById.value.has(id))
  return (
    ids.length > 0 && selected.length === ids.length && ids.every((id) => selected.includes(id))
  )
}
function applyTagCombo(combo) {
  if (tagComboSelected(combo)) {
    tagIds.value = []
    return
  }
  tagIds.value = (combo.tag_ids || []).filter((id) => visualTagsById.value.has(id))
}
async function rememberThumb(id) {
  if (!id || thumbs.value[id]) return thumbs.value[id] || ''
  try {
    const response = await materialLibraryApi.getItemThumbnail(id)
    const blob = response instanceof Blob ? response : await response.blob()
    const url = URL.createObjectURL(blob)
    thumbs.value = { ...thumbs.value, [id]: url }
    return url
  } catch {
    return ''
  }
}
async function toImage(item, preview) {
  const url = preview || (await rememberThumb(item.id))
  return { id: item.id, name: item.name || item.title || '图片', preview: url }
}
function pickUpload() {
  fileInput.value?.click()
}
function pickPortrait() {
  portraitInput.value?.click()
}
async function loadUploadCategory() {
  if (uploadCategoryId.value) return
  const data = await materialLibraryApi.listCategories('image')
  const categories = (data.categories || []).filter((item) => item.can_upload !== false)
  const safe = categories.filter(
    (item) => !isEnterpriseCaseGallery(item) && !isCaseGalleryChild(item, categories)
  )
  const pick =
    safe.find((item) => item.personal_folder === 'uploads') ||
    safe.find((item) => item.name === '我的上传' || item.name === '未分类') ||
    safe[0]
  uploadCategoryId.value = pick?.id || ''
}
async function uploadFiles(files) {
  await loadUploadCategory()
  if (!uploadCategoryId.value) throw new Error('还没有可上传的素材库目录')
  const prepared = []
  for (const file of files) prepared.push(await prepareVideoUploadImage(file))
  const response = await materialLibraryApi.importImages(prepared, uploadCategoryId.value, '')
  const uploaded = response?.items || []
  if (uploaded.length !== files.length || uploaded.some((item) => !item?.id))
    throw new Error('图片上传没有完成')
  return uploaded
}
async function onUpload(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  const room = maxCases.value - cases.value.length
  if (!files.length || room <= 0) return
  const chosen = files.slice(0, room)
  const locals = chosen.map((file) => ({
    id: `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: file.name.replace(/\.[^.]+$/, '') || '图片',
    preview: URL.createObjectURL(file)
  }))
  cases.value = [...cases.value, ...locals]
  const hide = message.loading('正在上传图片', 0)
  try {
    const uploaded = await uploadFiles(chosen)
    cases.value = cases.value.map((item) => {
      const index = locals.findIndex((local) => local.id === item.id)
      if (index < 0) return item
      return {
        ...item,
        id: uploaded[index].id,
        name: uploaded[index].name || uploaded[index].title || item.name
      }
    })
  } catch (error) {
    const localIds = new Set(locals.map((item) => item.id))
    cases.value = cases.value.filter((item) => !localIds.has(item.id))
    locals.forEach((item) => URL.revokeObjectURL(item.preview))
    message.error(error?.message || '上传失败')
  } finally {
    hide()
  }
}
async function onPortrait(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const preview = URL.createObjectURL(file)
  portrait.value = { id: `local-${Date.now()}`, name: '上传中', preview }
  const hide = message.loading('正在上传图片', 0)
  try {
    const uploaded = await uploadFiles([file])
    portrait.value = {
      id: uploaded[0].id,
      name: uploaded[0].name || uploaded[0].title || '形象照',
      preview
    }
  } catch (error) {
    URL.revokeObjectURL(preview)
    portrait.value = null
    message.error(error?.message || '上传失败')
  } finally {
    hide()
  }
}
async function onLibraryCases(items) {
  for (const item of items || []) {
    if (cases.value.length >= maxCases.value) break
    if (cases.value.some((row) => row.id === item.id)) continue
    cases.value = [...cases.value, await toImage(item)]
  }
}
async function onLibraryPortrait(item) {
  if (!item?.id) return
  portrait.value = await toImage(item)
}
function dropCase(index) {
  const from = dragIndex.value
  dragIndex.value = -1
  if (from < 0 || from === index) return
  const next = [...cases.value]
  const [moved] = next.splice(from, 1)
  next.splice(index, 0, moved)
  cases.value = next
}
function removeCase(id) {
  const current = cases.value.find((item) => item.id === id)
  if (current?.preview?.startsWith('blob:')) URL.revokeObjectURL(current.preview)
  cases.value = cases.value.filter((item) => item.id !== id)
}
function clearCases() {
  cases.value.forEach((item) => {
    if (item.preview?.startsWith('blob:')) URL.revokeObjectURL(item.preview)
  })
  cases.value = []
}
function clearPortrait() {
  if (portrait.value?.preview?.startsWith('blob:')) URL.revokeObjectURL(portrait.value.preview)
  portrait.value = null
}
function releasePreviewFile() {
  if (!previewObjectUrl) return
  URL.revokeObjectURL(previewObjectUrl)
  previewObjectUrl = ''
}
function closePreview() {
  previewIndex.value = -1
  previewUrl.value = ''
  previewItems.value = []
  releasePreviewFile()
}
async function openPreview(items, index) {
  const list = Array.isArray(items) ? items : []
  const item = list[index]
  if (!item?.preview) return
  releasePreviewFile()
  previewItems.value = list
  previewIndex.value = index
  previewUrl.value = item.preview
  if (String(item.id).startsWith('local-')) return
  try {
    const response = await materialLibraryApi.getItemFile(item.id)
    const blob = response instanceof Blob ? response : await response.blob()
    if (previewIndex.value !== index) return
    previewObjectUrl = URL.createObjectURL(blob)
    previewUrl.value = previewObjectUrl
  } catch {
    previewUrl.value = item.preview
  }
}
async function shiftPreview(step) {
  const total = previewItems.value.length
  if (!total) return
  const next = (previewIndex.value + step + total) % total
  await openPreview(previewItems.value, next)
}
function readyIds() {
  if (cases.value.some((item) => String(item.id).startsWith('local-'))) {
    message.warning('图片还在上传')
    return null
  }
  return cases.value.map((item) => item.id)
}
async function makeNarration() {
  const imageIds = readyIds()
  if (!imageIds?.length) {
    message.warning('请先选择案例图')
    return
  }
  narrating.value = true
  try {
    const data = await videoApi.talkingNarration({
      image_ids: imageIds,
      duration: duration.value,
      requirements: requirements.value,
      use_likeness: useLikeness.value,
      use_own_voice: ownVoiceOn.value
    })
    narration.value = data.narration || ''
    const nextSpaces = {}
    ;(data.spaces || []).forEach((item, index) => {
      const id = item?.id || imageIds[index]
      if (id && item?.name) nextSpaces[id] = item.name
    })
    spaceNames.value = nextSpaces
    if (subtitleEnabled.value && imageIds.some((id) => !nextSpaces[id])) {
      message.warning('旁白已生成，但有案例图没有识别出空间，请再生成一次旁白')
    }
  } catch (error) {
    message.error(error?.message || '旁白生成失败')
  } finally {
    narrating.value = false
  }
}
async function makeScript() {
  if (!narration.value.trim()) return
  scripting.value = true
  try {
    const imageIds = readyIds()
    if (imageIds == null) return
    if (!imageIds.length) {
      message.warning('请先选择案例图')
      return
    }
    const data = await videoApi.talkingScript({
      narration: narration.value,
      use_likeness: useLikeness.value,
      use_own_voice: ownVoiceOn.value,
      duration: duration.value,
      image_count: imageIds.length,
      tag_ids: tagIds.value
    })
    script.value = data.script || ''
  } catch (error) {
    message.error(error?.message || '分镜生成失败')
  } finally {
    scripting.value = false
  }
}
async function submit() {
  const imageIds = readyIds()
  if (!imageIds) return
  if (useLikeness.value && String(portrait.value?.id || '').startsWith('local-')) {
    message.warning('图片还在上传')
    return
  }
  if (scriptCount.value > scriptLimit.value) {
    message.warning(`分镜脚本不能超过 ${scriptLimit.value} 个字`)
    return
  }
  const spaces = imageIds.map((id) => spaceNames.value[id] || '')
  if (talkingSubtitleAvailable.value && subtitleEnabled.value && spaces.some((item) => !item)) {
    message.warning('请重新生成旁白，以便识别空间')
    return
  }
  submitting.value = true
  try {
    const data = await videoApi.createTalkingJob({
      image_ids: imageIds,
      portrait_image_id: portrait.value?.id || '',
      use_likeness: useLikeness.value,
      consented: useLikeness.value,
      use_own_voice: ownVoiceOn.value,
      own_voice_id: ownVoiceOn.value ? ownVoiceId.value : '',
      requirements: requirements.value,
      narration: narration.value,
      script: script.value,
      duration: duration.value,
      clarity: clarity.value,
      subtitle_enabled: talkingSubtitleAvailable.value && subtitleEnabled.value,
      spaces,
      with_cover: withCover.value,
      cover_title: withCover.value ? coverTitle.value.trim() : '',
      cover_subtitle: withCover.value ? coverSubtitle.value.trim() : '',
      tag_ids: tagIds.value
    })
    if (data.cover_warning) message.warning(data.cover_warning)
    else if (data.queue_warning) message.warning(data.queue_warning)
    else message.success('已开始生成')
    points.value = await videoApi.points()
    emit('created')
  } catch (error) {
    message.error(error?.message || '生成失败')
  } finally {
    submitting.value = false
  }
}
async function refreshPoints() {
  points.value = await videoApi.points()
}
async function loadOwnVoices() {
  try {
    const data = await videoApi.talkingVoices()
    ownVoices.value = data.items || []
    if (!ownVoices.value.some((item) => item.id === ownVoiceId.value)) {
      ownVoiceId.value = ownVoices.value[0]?.id || ''
    }
  } catch {
    ownVoices.value = []
  }
}
function removeOwnVoice(item) {
  Modal.confirm({
    title: `删除“${item.name}”`,
    content: '删除后这条录音不会再出现在列表里。正在生成中的视频如果还在用它，需要等任务结束。',
    okText: '确认删除',
    okType: 'danger',
    cancelText: '取消',
    async onOk() {
      voiceDeletingId.value = item.id
      try {
        await videoApi.deleteTalkingVoice(item.id)
        if (ownVoiceId.value === item.id) ownVoiceId.value = ''
        await loadOwnVoices()
        message.success('录音已删除')
      } catch (error) {
        message.error(error?.message || '录音删除失败')
        throw error
      } finally {
        voiceDeletingId.value = ''
      }
    }
  })
}
function pickOwnVoice() {
  voiceInput.value?.click()
}
async function onOwnVoice(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  voiceUploading.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    const saved = await videoApi.uploadTalkingVoice(form)
    await loadOwnVoices()
    ownVoiceId.value = saved.id
    message.success('声纹已保存，下次可以直接选用')
  } catch (error) {
    message.error(error?.message || '声纹保存失败')
  } finally {
    voiceUploading.value = false
  }
}

function applySeedCases() {
  const seeded = (props.seedCases || [])
    .filter((item) => item && item.id)
    .slice(0, maxCases.value)
    .map((item) => ({
      id: item.id,
      name: item.name || '图片',
      preview: item.preview || ''
    }))
  if (seeded.length) cases.value = seeded
}
defineExpose({
  getCases: () =>
    cases.value.map((item) => ({ id: item.id, name: item.name, preview: item.preview }))
})

onMounted(async () => {
  catalog.value = await videoApi.catalog()
  applySeedCases()
  const durationList = catalog.value.options?.duration || []
  const clarityList = catalog.value.options?.clarity || []
  duration.value =
    durationList.find((item) => item.is_default)?.value || durationList[0]?.value || ''
  clarity.value = clarityList.find((item) => item.is_default)?.value || clarityList[0]?.value || ''
  const nextDuration = durationForImageCount(
    durationList,
    cases.value.length,
    talkingSecondsPerImage
  )
  if (nextDuration) duration.value = nextDuration
  await refreshPoints()
  if (ownVoiceEnabled.value) await loadOwnVoices()
  else useOwnVoice.value = false
  if (!talkingSubtitleAvailable.value) subtitleEnabled.value = false
})
watch(useOwnVoice, (on) => {
  if (on && !ownVoiceId.value && ownVoices.value[0]) ownVoiceId.value = ownVoices.value[0].id
})
watch(
  () => cases.value.length,
  (count) => {
    const next = durationForImageCount(
      catalog.value.options?.duration || [],
      count,
      talkingSecondsPerImage
    )
    if (next) duration.value = next
  }
)
</script>

<style lang="less" scoped>
.talking-form {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}
.form-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 16px 16px;
}
.hint {
  margin: 0 0 8px;
  color: var(--gray-600);
  font-size: 13px;
}
.portrait-rules {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.portrait-rules-title {
  margin: 0;
  color: var(--gray-800);
  font-size: 13px;
  font-weight: 600;
}
.portrait-rules p {
  margin: 0;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}
.field,
.field-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 0;
  border-bottom: 1px solid var(--gray-200);
}
.field-head,
.switch-row,
.durations,
.submit-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.switch-row {
  padding: 14px 0;
  border-bottom: 1px solid var(--gray-200);
}
label {
  color: var(--gray-700);
  font-size: 13px;
}
.required-label {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}
.required-label .req {
  color: var(--color-error-500, #f04438);
  font-weight: 600;
  line-height: 1;
}
.clear-btn {
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--gray-500);
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
}
.clear-btn:hover {
  color: var(--main-700);
}
.clear-btn:disabled {
  color: var(--gray-300);
  cursor: default;
}
.material-meta {
  margin: -2px 0 0;
  color: var(--gray-600);
  font-size: 12px;
}
.material-row,
.material-actions,
.picked {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-start;
}
.material-tile {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 88px;
  height: 88px;
  padding: 0;
  border: 1px dashed var(--gray-300);
  border-radius: 10px;
  background: var(--gray-0);
  color: var(--gray-400);
  cursor: pointer;
}
.material-tile:hover {
  border-color: var(--main-color);
  color: var(--main-color);
}
.material-tile.library {
  color: var(--gray-600);
}
.material-tile.library span {
  font-size: 13px;
  font-weight: 600;
  line-height: 1;
}
.picked-card {
  width: 88px;
  margin: 0;
  cursor: grab;
}
.picked-card.still {
  cursor: default;
}
.picked-thumb {
  position: relative;
  aspect-ratio: 1 / 1;
  overflow: visible;
  border: 1px solid var(--gray-200);
  border-radius: 10px;
  background: var(--gray-50);
}
.picked-zoom {
  display: block;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: zoom-in;
  border-radius: 9px;
}
.picked-thumb img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 9px;
}
.picked-remove {
  position: absolute;
  top: -3px;
  right: -3px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  color: var(--gray-0);
  background: rgba(21, 22, 22, 0.62);
  cursor: pointer;
}
.picked-remove:hover {
  background: rgba(180, 35, 24, 0.9);
}
.picked-uploading {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: rgba(21, 22, 22, 0.55);
  color: var(--gray-0);
  font-size: 12px;
  pointer-events: none;
}
.picked-card figcaption {
  display: block;
  margin-top: 4px;
  overflow: hidden;
  color: var(--gray-700);
  font-size: 12px;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.text-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 0;
  background: transparent;
  color: var(--main-700);
  cursor: pointer;
}
.field :deep(.ant-spin-nested-loading),
.field :deep(.ant-spin-container) {
  width: 100%;
}
.mini-spin {
  width: 12px;
  height: 12px;
  border: 2px solid var(--main-100);
  border-top-color: var(--main-700);
  border-radius: 50%;
  animation: talking-spin 0.8s linear infinite;
}
@keyframes talking-spin {
  to {
    transform: rotate(360deg);
  }
}
.durations button {
  border: 0;
  background: transparent;
  cursor: pointer;
}
.durations {
  justify-content: flex-start;
  flex-wrap: wrap;
}
.durations button {
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--gray-50);
  color: var(--gray-800);
}
.durations button.on {
  background: var(--main-700);
  color: var(--main-0);
}
.durations button.style-choice {
  font-size: 13px;
}
.voice-read-text {
  margin: 0 0 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--gray-50);
  color: var(--gray-800);
  line-height: 1.6;
}
.voice-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.voice-option {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 4px 8px 4px 4px;
  border: 1px solid var(--gray-200);
  border-radius: 10px;
  background: var(--gray-0);
  color: var(--gray-800);
}
.voice-pick {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex: 1;
  min-width: 0;
  padding: 4px 8px;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  text-align: left;
}
.voice-option small {
  color: var(--gray-500);
}
.voice-option.on {
  border-color: var(--main-700);
  background: var(--main-50);
  color: var(--main-700);
}
.voice-delete {
  flex: none;
  border: 0;
  background: transparent;
  color: var(--gray-500);
  cursor: pointer;
}
.voice-delete:disabled {
  cursor: default;
  opacity: 0.6;
}
.voice-preview {
  width: 100%;
}
.voice-actions {
  display: flex;
  align-items: center;
}
.submit-block {
  flex: none;
  margin-top: auto;
  padding: 12px 16px 16px;
  border-top: 1px solid var(--gray-200);
  background: var(--gray-0);
}
.quote-lines {
  min-width: 0;
}
.quote {
  margin: 0;
  color: var(--gray-800);
  font-size: 13px;
  line-height: 1.5;
}
.submit-row :deep(.ant-btn) {
  flex: none;
  width: 172px;
}
</style>
