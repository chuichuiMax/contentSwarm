<template>
  <div class="config-page">
    <h2>视频配置</h2>
    <a-tabs v-model:activeKey="tab">
      <a-tab-pane key="prompt" tab="画面描述">
        <a-textarea v-model:value="settings.default_prompt" :rows="6" />
        <div class="field">
          <span>音乐附加积分</span>
          <a-input-number v-model:value="settings.audio_points" :min="0" />
        </div>
        <div class="field">
          <span>封面附加积分</span>
          <a-input-number v-model:value="settings.cover_points" :min="0" />
        </div>
        <a-button type="primary" @click="saveSettings">保存</a-button>
      </a-tab-pane>

      <a-tab-pane key="model" tab="模型">
        <div v-for="item in models" :key="item.id" class="model-form">
          <label>
            <span>接入方式</span>
            <a-select v-model:value="item.provider" class="full" @change="onProviderChange(item)">
              <a-select-option value="wan">阿里云万相</a-select-option>
              <a-select-option value="keenlight">KeenLight 网关</a-select-option>
            </a-select>
          </label>
          <p class="hint">
            {{ item.provider === 'keenlight' ? '走网关地址，模型名填 wan3.0-video 或 wan3.0-video-prime。不使用业务空间。' : '走阿里云业务空间域名。现有北京万相保持这一套。' }}
          </p>
          <label>
            <span>显示名称</span>
            <a-input v-model:value="item.name" placeholder="显示名称" />
          </label>
          <label>
            <span>模型名</span>
            <a-input v-model:value="item.model_name" placeholder="wan3.0-video" @change="onModelNameChange(item)" />
          </label>
          <div class="rate-block">
            <span>每秒积分</span>
            <div v-for="level in rateLevels" :key="level" class="rate-row">
              <span>{{ level }}</span>
              <a-input-number v-model:value="item.point_rates[level]" :min="0" :step="0.001" />
            </div>
            <p class="hint">按秒计费。模型名是 wan3.0-video 或 wan3.0-video-prime 时，会带出平台对应售价。音乐和封面仍另加。</p>
          </div>
          <label v-if="item.provider === 'keenlight'">
            <span>网关地址</span>
            <a-input v-model:value="item.base_url" placeholder="http://8.136.134.29:18080/wan" />
          </label>
          <template v-else>
            <label>
              <span>业务空间 ID</span>
              <a-input v-model:value="item.workspace_id" placeholder="业务空间 ID" />
            </label>
            <label>
              <span>区域</span>
              <a-input v-model:value="item.region" placeholder="cn-beijing" />
            </label>
          </template>
          <label>
            <span>API Key</span>
            <a-input-password v-model:value="item.api_key" placeholder="留空则不修改密钥" />
          </label>
          <div class="model-actions">
            <a-switch v-model:checked="item.enabled" checked-children="启用" un-checked-children="停用" />
            <a-button type="primary" @click="saveModel(item)">保存</a-button>
          </div>
        </div>
        <a-button @click="addModel">新增模型</a-button>

        <div class="cover-model-form">
          <h3>备用封面模型</h3>
          <p class="hint">优先用于视频封面；未配置时回退到全局 image2。推荐 Qwen-Image-3.0。</p>
          <label>
            <span>模型名</span>
            <a-input v-model:value="settings.cover_model_name" placeholder="qwen-image-3.0" />
          </label>
          <label>
            <span>业务空间 ID</span>
            <a-input v-model:value="settings.cover_workspace_id" placeholder="业务空间 ID" />
          </label>
          <label>
            <span>区域</span>
            <a-input v-model:value="settings.cover_region" placeholder="cn-beijing" />
          </label>
          <label>
            <span>API Key</span>
            <a-input-password
              v-model:value="settings.cover_api_key"
              :placeholder="catalog.cover_api_key_configured ? '已配置，留空则保留原密钥' : '请输入 API Key'"
            />
          </label>
          <div class="model-actions">
            <a-button @click="reuseVideoModelCredentials">沿用当前视频模型密钥</a-button>
            <a-button type="primary" @click="saveCoverModel">保存封面模型</a-button>
          </div>
        </div>
      </a-tab-pane>

      <a-tab-pane key="tags" tab="标签">
        <a-tabs v-model:activeKey="tagGroup">
          <a-tab-pane v-for="group in tagGroups" :key="group.code" :tab="group.name">
            <div v-for="item in tagsOf(group.code)" :key="item.id" class="block">
              <a-input v-model:value="item.name" placeholder="标签名" />
              <a-input v-model:value="item.prompt_text" class="tag-sentence" placeholder="写入画面描述的句子，音频标签留空" />
              <a-switch v-model:checked="item.enabled" checked-children="启用" un-checked-children="停用" />
              <a-button type="primary" @click="saveTag(item)">保存</a-button>
            </div>
            <a-button @click="addTag(group.code)">新增标签</a-button>
          </a-tab-pane>
        </a-tabs>
      </a-tab-pane>

      <a-tab-pane v-for="group in optionGroups" :key="group.code" :tab="group.name">
        <p v-if="group.code === 'duration'" class="pane-hint">时长这里的积分不再计入价格。视频价格按模型的每秒积分乘以秒数。</p>
        <div v-for="item in optionsOf(group.code)" :key="item.id" class="block">
          <a-input v-model:value="item.value" placeholder="值" />
          <a-input v-model:value="item.label" placeholder="显示名" />
          <a-input-number v-model:value="item.points" :min="0" placeholder="积分" />
          <a-switch v-model:checked="item.enabled" checked-children="启用" un-checked-children="停用" />
          <a-switch v-model:checked="item.is_default" checked-children="默认" un-checked-children="非默认" />
          <a-button type="primary" @click="saveOption(item)">保存</a-button>
        </div>
        <a-button @click="addOption(group.code)">新增选项</a-button>
      </a-tab-pane>

      <a-tab-pane key="audio" tab="音频">
        <div class="block">
          <a-input v-model:value="audioName" placeholder="音频名称" />
          <label class="upload-tag">
            <span>标签</span>
            <a-select v-model:value="audioTagNames" mode="tags" :options="audioTagOptions" placeholder="选择或输入，如轻音乐" />
          </label>
          <input ref="audioInput" type="file" accept="audio/*" @change="onAudio" />
          <a-button type="primary" @click="uploadAudio">上传</a-button>
        </div>
        <div v-for="record in audios" :key="record.id" class="audio-row">
          <div class="audio-main">
            <div class="audio-title">{{ record.name }}</div>
            <audio
              v-if="record.preview_url"
              :ref="(el) => setAudioRef(record.id, el)"
              class="audio-player"
              :src="record.preview_url"
              controls
              preload="metadata"
              @play="pauseOtherAudios(record.id)"
            />
            <span v-else>—</span>
          </div>
          <label class="audio-field">
            <span>标签</span>
            <a-select v-model:value="record.tag_names" mode="tags" :options="audioTagOptions" placeholder="填写标签" />
          </label>
          <div class="audio-meta">
            <span>{{ record.uploader_name || '—' }}</span>
            <span>{{ formatDateTime(record.created_at) }}</span>
          </div>
          <a-switch v-model:checked="record.enabled" checked-children="启用" un-checked-children="停用" />
          <a-button type="primary" size="small" @click="saveAudio(record)">保存</a-button>
        </div>
      </a-tab-pane>
    </a-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { videoApi } from '@/apis/video_api'
import { formatDateTime } from '@/utils/time'

const tab = ref('prompt')
const tagGroup = ref('camera')
const catalog = ref({ models: [], tag_groups: [], options: {}, audios: [] })
const settings = reactive({
  default_prompt: '',
  audio_points: 0,
  cover_points: 8,
  cover_model_name: 'qwen-image-3.0',
  cover_workspace_id: '',
  cover_api_key: '',
  cover_region: 'cn-beijing'
})
const audioName = ref('')
const audioTagNames = ref([])
const audioFile = ref(null)
const audioInput = ref(null)
const audioPlayers = new Map()

const tagGroups = [
  { code: 'camera', name: '运镜' },
  { code: 'rhythm', name: '节奏' },
  { code: 'light', name: '光影' },
  { code: 'mood', name: '氛围' },
  { code: 'audio', name: '音频' }
]
const optionGroups = [
  { code: 'duration', name: '时长' },
  { code: 'aspect', name: '画幅' },
  { code: 'clarity', name: '清晰度' }
]
const rateLevels = ['480P', '720P', '1080P']
const models = computed(() => catalog.value.models || [])
const audios = computed(() => catalog.value.audios || [])
const audioTagOptions = computed(() =>
  tagsOf('audio')
    .filter((item) => item.name && item.id && !String(item.id).startsWith('new-'))
    .map((item) => ({ label: item.name, value: item.name }))
)

function tagsOf(code) {
  return (catalog.value.tag_groups || []).find((item) => item.code === code)?.tags || []
}
function optionsOf(code) {
  return catalog.value.options?.[code] || []
}

function audioTagName(id) {
  return tagsOf('audio').find((item) => item.id === id)?.name || ''
}
function setAudioRef(id, el) {
  if (el) audioPlayers.set(id, el)
  else audioPlayers.delete(id)
}
function pauseOtherAudios(id) {
  for (const [key, el] of audioPlayers) {
    if (key !== id && !el.paused) el.pause()
  }
}
function stopPreview() {
  for (const el of audioPlayers.values()) el.pause()
}
async function load() {
  stopPreview()
  catalog.value = await videoApi.config()
  for (const item of catalog.value.models || []) {
    item.point_rates = { '480P': 3.024, '720P': 6.552, '1080P': 14.112, ...(item.point_rates || {}) }
  }
  settings.default_prompt = catalog.value.default_prompt || ''
  settings.audio_points = catalog.value.audio_points || 0
  settings.cover_points = catalog.value.cover_points ?? 8
  settings.cover_model_name = catalog.value.cover_model_name || 'qwen-image-3.0'
  settings.cover_workspace_id = catalog.value.cover_workspace_id || ''
  settings.cover_region = catalog.value.cover_region || 'cn-beijing'
  settings.cover_api_key = ''
  for (const item of catalog.value.audios || []) {
    item.tag_names = (item.tag_ids || []).map(audioTagName).filter(Boolean)
  }
}
async function saveSettings() {
  const payload = {
    default_prompt: settings.default_prompt,
    audio_points: settings.audio_points,
    cover_points: settings.cover_points
  }
  catalog.value = await videoApi.updateSettings(payload)
  message.success('已保存')
}
async function saveCoverModel() {
  const payload = {
    cover_model_name: settings.cover_model_name,
    cover_workspace_id: settings.cover_workspace_id,
    cover_region: settings.cover_region
  }
  if (settings.cover_api_key.trim()) payload.cover_api_key = settings.cover_api_key.trim()
  catalog.value = await videoApi.updateSettings(payload)
  settings.cover_api_key = ''
  message.success('备用封面模型已保存')
}
function onModelNameChange(item) {
  const preset = catalog.value.point_rate_presets?.[item.model_name]
  if (!preset) return
  item.point_rates = { ...preset }
}
function onProviderChange(item) {
  if (item.provider === 'keenlight' && !String(item.base_url || '').trim()) {
    item.base_url = 'http://8.136.134.29:18080/wan'
  }
}
function addModel() {
  catalog.value.models = catalog.value.models || []
  catalog.value.models.push({
    id: `new-${Date.now()}`,
    name: '国际万相',
    provider: 'keenlight',
    model_name: 'wan3.0-video',
    workspace_id: '',
    region: 'cn-beijing',
    base_url: 'http://8.136.134.29:18080/wan',
    point_rates: { ...(catalog.value.point_rate_presets?.['wan3.0-video'] || { '480P': 3.024, '720P': 6.552, '1080P': 14.112 }) },
    api_key: '',
    enabled: true
  })
}
function reuseVideoModelCredentials() {
  const item = models.value.find((row) => row.enabled) || models.value[0]
  if (!item) {
    message.warning('还没有视频模型可沿用')
    return
  }
  settings.cover_workspace_id = item.workspace_id || settings.cover_workspace_id
  settings.cover_region = item.region || settings.cover_region || 'cn-beijing'
  if (item.api_key) settings.cover_api_key = item.api_key
  else message.info('已填入业务空间；API Key 需重新输入（列表不回显密钥）')
}
async function saveModel(item) {
  const creating = String(item.id).startsWith('new-')
  await videoApi.saveModel(
    {
      name: item.name,
      provider: item.provider || 'wan',
      model_name: item.model_name,
      workspace_id: item.workspace_id || '',
      region: item.region || 'cn-beijing',
      base_url: item.base_url || '',
      point_rates: item.point_rates || {},
      api_key: item.api_key || '',
      enabled: item.enabled !== false
    },
    creating ? null : item.id
  )
  message.success('模型已保存')
  await load()
}
async function saveTag(item) {
  await videoApi.saveTag({ ...item, group_code: item.group_code || tagGroup.value }, String(item.id).startsWith('new-') ? null : item.id)
  message.success('标签已保存')
  await load()
}
async function saveOption(item) {
  await videoApi.saveOption(item, String(item.id).startsWith('new-') ? null : item.id)
  message.success('选项已保存')
  await load()
}
function addTag(code) {
  const group = (catalog.value.tag_groups || []).find((item) => item.code === code)
  if (!group) return
  group.tags.push({ id: `new-${Date.now()}`, group_code: code, name: '', prompt_text: '', enabled: true, sort_order: 99 })
}
function addOption(code) {
  catalog.value.options = catalog.value.options || {}
  catalog.value.options[code] = catalog.value.options[code] || []
  catalog.value.options[code].push({
    id: `new-${Date.now()}`,
    group_code: code,
    value: '',
    label: '',
    points: 0,
    enabled: true,
    is_default: false,
    sort_order: 99
  })
}
function onAudio(event) {
  audioFile.value = event.target.files?.[0] || null
}
async function uploadAudio() {
  if (!audioFile.value) {
    message.warning('请选择音频文件')
    return
  }
  const body = new FormData()
  body.append('name', audioName.value)
  body.append('tag_names', audioTagNames.value.join(','))
  body.append('file', audioFile.value)
  await videoApi.uploadAudio(body)
  message.success('音频已上传')
  audioFile.value = null
  audioTagNames.value = []
  if (audioInput.value) audioInput.value.value = ''
  await load()
}
async function saveAudio(item) {
  await videoApi.updateAudio(item.id, {
    name: item.name,
    tag_names: item.tag_names || [],
    enabled: item.enabled
  })
  message.success('音频已保存')
  await load()
}
onMounted(load)
onUnmounted(stopPreview)
</script>

<style scoped lang="less">
.config-page {
  min-height: 100%;
  padding: 16px 20px 28px;
  background: var(--gray-50);
}
h2 {
  margin: 0 0 12px;
  color: var(--gray-1000);
  font-size: 18px;
}
.block {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}
.block :deep(.ant-input),
.block :deep(.ant-input-password),
.block :deep(.ant-input-number) {
  width: 220px;
}
.block :deep(.tag-sentence) {
  width: 560px;
}
.upload-tag { display: flex; align-items: center; gap: 8px; color: var(--gray-700); }
.upload-tag :deep(.ant-select) { width: 240px; }
.audio-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 16px;
  align-items: center;
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--gray-200);
  border-radius: 8px;
  background: var(--gray-0);
}
.audio-main {
  flex: 1 1 320px;
  min-width: 280px;
}
.audio-title {
  margin-bottom: 6px;
  color: var(--gray-1000);
  line-height: 1.4;
  word-break: break-all;
}
.audio-player {
  display: block;
  width: 100%;
  max-width: 420px;
  height: 40px;
}
.audio-field {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--gray-700);
}
.audio-field :deep(.ant-select) { width: 220px; }
.audio-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--gray-600);
  font-size: 12px;
}
.field {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 12px 0;
  color: var(--gray-700);
}
.model-form,
.cover-model-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-width: 420px;
}
.model-form {
  margin-bottom: 20px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--gray-200);
}
.model-form .hint {
  margin: 0;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}
.model-form :deep(.ant-select) {
  width: 100%;
}
.rate-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: var(--gray-700);
  font-size: 13px;
}
.rate-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rate-row span {
  width: 52px;
}
.pane-hint {
  margin: 0 0 12px;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}
.cover-model-form {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid var(--gray-200);
}
.cover-model-form h3 {
  margin: 0;
  color: var(--gray-1000);
  font-size: 15px;
}
.cover-model-form .hint {
  margin: 0;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}
.model-form label,
.cover-model-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: var(--gray-700);
  font-size: 13px;
}
.model-form :deep(.ant-input),
.model-form :deep(.ant-input-password),
.cover-model-form :deep(.ant-input),
.cover-model-form :deep(.ant-input-password) {
  width: 100%;
}
.model-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
:deep(.ant-tabs-nav) {
  margin-bottom: 16px;
}
</style>
