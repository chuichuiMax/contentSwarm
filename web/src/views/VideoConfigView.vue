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
        <div class="field">
          <span>本人声音</span>
          <a-switch
            v-model:checked="settings.own_voice_enabled"
            checked-children="开"
            un-checked-children="关"
          />
        </div>
        <p class="hint">打开后，PC 和小程序口播页才显示本人声音开关。</p>
        <a-button type="primary" @click="saveSettings">保存</a-button>
      </a-tab-pane>

      <a-tab-pane key="subtitle" tab="字幕">
        <div class="field">
          <span>视频字幕</span>
          <a-switch
            v-model:checked="settings.subtitle_switch_enabled"
            checked-children="开"
            un-checked-children="关"
          />
        </div>
        <p class="hint">打开后，PC 和小程序生产页才显示字幕开关。</p>
        <p class="hint">
          成片压字幕时全站共用一套。前三套是思源黑体粗体加描边。居中点题是思源黑体白字、黑色投影，左右居中，离底部
          35%，出现和消失都渐变透明度。左浅右深只是预览。停用的样式不能再被选中。
        </p>
        <div class="style-grid">
          <div
            v-for="item in subtitleStyles"
            :key="item.id"
            class="style-card"
            :class="{
              selected: settings.subtitle_style === item.id,
              disabled: item.enabled === false
            }"
            @click="selectSubtitleStyle(item)"
          >
            <div class="style-head">
              <span class="style-name">{{ item.name }}</span>
              <a-switch
                v-model:checked="item.enabled"
                checked-children="启用"
                un-checked-children="停用"
                @click.stop
                @change="onSubtitleStyleEnabled(item)"
              />
            </div>
            <span class="style-sample" :style="sampleStyle(item)">{{
              item.sample || '藤编吊灯暖木桌椅'
            }}</span>
          </div>
        </div>
        <p class="hint">
          上半段给识图写字幕。打开生成字幕后，成片按上面选中的样式压字，不再把下半段发给视频模型。
        </p>
        <a-textarea v-model:value="settings.subtitle_prompt" :rows="12" />
        <a-button type="primary" class="save-subtitle" @click="saveSettings">保存</a-button>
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
            {{
              item.provider === 'keenlight'
                ? '走网关地址，模型名填 wan3.0-video 或 wan3.0-video-prime。不使用业务空间。'
                : '走阿里云业务空间域名。现有北京万相保持这一套。'
            }}
          </p>
          <label>
            <span>显示名称</span>
            <a-input v-model:value="item.name" placeholder="显示名称" />
          </label>
          <label>
            <span>模型名</span>
            <a-input
              v-model:value="item.model_name"
              placeholder="wan3.0-video"
              @change="onModelNameChange(item)"
            />
          </label>
          <div class="rate-block">
            <span>每秒积分</span>
            <div v-for="level in rateLevels" :key="level" class="rate-row">
              <span>{{ level }}</span>
              <a-input-number v-model:value="item.point_rates[level]" :min="0" :step="0.001" />
            </div>
            <p class="hint">
              按秒计费。模型名是 wan3.0-video 或 wan3.0-video-prime
              时，会带出平台对应售价。音乐和封面仍另加。
            </p>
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
            <a-switch
              v-model:checked="item.enabled"
              checked-children="启用"
              un-checked-children="停用"
            />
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
              :placeholder="
                catalog.cover_api_key_configured ? '已配置，留空则保留原密钥' : '请输入 API Key'
              "
            />
          </label>
          <div class="model-actions">
            <a-button @click="reuseVideoModelCredentials">沿用当前视频模型密钥</a-button>
            <a-button type="primary" @click="saveCoverModel">保存封面模型</a-button>
          </div>
        </div>
      </a-tab-pane>

      <a-tab-pane key="tags" tab="标签">
        <h3 class="combo-title">标签组合</h3>
        <p class="pane-hint">
          每个组合需要同时包含运镜、节奏、光影和氛围。生产页以「视频风格」显示，点风格名后会选中该组合里的标签。画面描述和运镜标签默认收起，点「修改」再展开。可改名称和包含的标签，也可新增组合。
        </p>
        <div v-for="item in tagCombos" :key="item.id" class="block combo-block">
          <a-input v-model:value="item.name" placeholder="组合名" />
          <a-select
            v-model:value="item.tag_ids"
            mode="multiple"
            :options="visualTagOptions"
            placeholder="选择运镜、节奏、光影和氛围标签"
          />
          <a-input-number v-model:value="item.sort_order" :min="0" />
          <a-switch
            v-model:checked="item.enabled"
            checked-children="启用"
            un-checked-children="停用"
          />
          <a-button type="primary" @click="saveTagCombo(item)">保存</a-button>
          <a-button v-if="!String(item.id).startsWith('new-')" danger @click="removeTagCombo(item)"
            >删除</a-button
          >
        </div>
        <a-button @click="addTagCombo">新增组合</a-button>
        <a-tabs v-model:activeKey="tagGroup">
          <a-tab-pane v-for="group in tagGroups" :key="group.code" :tab="group.name">
            <div v-for="item in tagsOf(group.code)" :key="item.id" class="block">
              <a-input v-model:value="item.name" placeholder="标签名" />
              <a-input
                v-model:value="item.prompt_text"
                class="tag-sentence"
                placeholder="写入画面描述的句子，音频标签留空"
              />
              <a-switch
                v-model:checked="item.enabled"
                checked-children="启用"
                un-checked-children="停用"
              />
              <a-button type="primary" @click="saveTag(item)">保存</a-button>
            </div>
            <a-button @click="addTag(group.code)">新增标签</a-button>
          </a-tab-pane>
        </a-tabs>
      </a-tab-pane>

      <a-tab-pane v-for="group in optionGroups" :key="group.code" :tab="group.name">
        <p v-if="group.code === 'duration'" class="pane-hint">
          时长这里的积分不再计入价格。视频价格按模型的每秒积分乘以秒数。
        </p>
        <p class="pane-hint">排序数字越小越靠前。生产页按这个顺序显示选项。</p>
        <div v-for="item in optionsOf(group.code)" :key="item.id" class="block">
          <a-input v-model:value="item.value" placeholder="值" />
          <a-input v-model:value="item.label" placeholder="显示名" />
          <a-input-number v-model:value="item.points" :min="0" placeholder="积分" />
          <a-input-number v-model:value="item.sort_order" :min="0" placeholder="排序" />
          <a-switch
            v-model:checked="item.enabled"
            checked-children="启用"
            un-checked-children="停用"
          />
          <a-switch
            v-model:checked="item.is_default"
            checked-children="默认"
            un-checked-children="非默认"
          />
        </div>
        <div class="pane-save">
          <a-button @click="addOption(group.code)">新增选项</a-button>
          <a-button type="primary" :loading="savingOptions" @click="saveOptionGroup(group.code)"
            >保存</a-button
          >
        </div>
      </a-tab-pane>

      <a-tab-pane key="talking" tab="口播提示词">
        <p class="hint">
          有人物和没有人物分开保存。花括号里的词会在生成时换成当次的时长、声线、镜头和分镜，不要写死青年男声或西装。
        </p>
        <a-button type="primary" @click="openTalkingPrompt()">新增</a-button>
        <div v-for="item in talkingPrompts" :key="item.id" class="talking-prompt-row">
          <div class="talking-prompt-main">
            <div class="audio-title">{{ item.name }}</div>
            <div class="audio-meta">
              <span>{{ item.presence === 'likeness' ? '有人物' : '没有人物' }}</span>
              <span>{{ item.enabled ? '启用' : '停用' }}</span>
            </div>
            <video
              v-if="item.preview_url"
              class="talking-example"
              :src="item.preview_url"
              controls
              preload="metadata"
            />
            <span v-else class="hint">还没有案例视频</span>
          </div>
          <div class="model-actions">
            <a-button type="primary" size="small" @click="openTalkingPrompt(item)">编辑</a-button>
            <label class="upload-example">
              上传案例视频
              <input
                type="file"
                accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov"
                @change="uploadTalkingExample(item, $event)"
              />
            </label>
            <a-button size="small" @click="removeTalkingPrompt(item)">删除</a-button>
          </div>
        </div>
      </a-tab-pane>

      <a-tab-pane key="audio" tab="音频">
        <div class="block">
          <a-input v-model:value="audioName" placeholder="音频名称" />
          <label class="upload-tag">
            <span>标签</span>
            <a-select
              v-model:value="audioTagNames"
              mode="tags"
              :options="audioTagOptions"
              placeholder="选择或输入，如轻音乐"
            />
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
            <a-select
              v-model:value="record.tag_names"
              mode="tags"
              :options="audioTagOptions"
              placeholder="填写标签"
            />
          </label>
          <div class="audio-meta">
            <span>{{ record.uploader_name || '—' }}</span>
            <span>{{ formatDateTime(record.created_at) }}</span>
          </div>
          <a-switch
            v-model:checked="record.enabled"
            checked-children="启用"
            un-checked-children="停用"
          />
          <a-button type="primary" size="small" @click="saveAudio(record)">保存</a-button>
        </div>
      </a-tab-pane>
    </a-tabs>

    <a-modal
      v-model:open="talkingModalOpen"
      :title="talkingForm.id ? '编辑口播提示词' : '新增口播提示词'"
      :footer="null"
      width="760px"
    >
      <div class="talking-form">
        <label>
          <span>名称</span>
          <a-input v-model:value="talkingForm.name" placeholder="例如：设计师探家" />
        </label>
        <label>
          <span>类型</span>
          <a-select v-model:value="talkingForm.presence" class="full">
            <a-select-option value="likeness">有人物</a-select-option>
            <a-select-option value="voiceover">没有人物</a-select-option>
          </a-select>
        </label>
        <label>
          <span>排序</span>
          <a-input-number v-model:value="talkingForm.sort_order" :min="0" />
        </label>
        <div class="field">
          <span>状态</span>
          <a-switch
            v-model:checked="talkingForm.enabled"
            checked-children="启用"
            un-checked-children="停用"
          />
        </div>
        <div v-for="field in talkingFields" :key="field.key">
          <div class="talking-field-head">
            <span>{{ field.label }}</span>
            <button
              v-for="token in talkingTokens(field.key)"
              :key="token"
              type="button"
              class="token-chip"
              @click="insertTalkingToken(field.key, token)"
            >
              {{ tokenLabel(token) }}
            </button>
          </div>
          <a-textarea v-model:value="talkingForm[field.key]" :rows="field.rows" />
        </div>
        <div class="model-actions">
          <a-button type="primary" :loading="talkingSaving" @click="saveTalkingPrompt"
            >保存</a-button
          >
        </div>
      </div>
    </a-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { Modal, message } from 'ant-design-vue'
import { videoApi } from '@/apis/video_api'
import { formatDateTime } from '@/utils/time'

const tab = ref('prompt')
const savingOptions = ref(false)
const tagGroup = ref('camera')
const catalog = ref({ models: [], tag_groups: [], options: {}, audios: [] })
const settings = reactive({
  default_prompt: '',
  subtitle_prompt: '',
  subtitle_style: 'white-black',
  audio_points: 0,
  cover_points: 8,
  own_voice_enabled: true,
  subtitle_switch_enabled: false,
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
const talkingPrompts = ref([])
const talkingModalOpen = ref(false)
const talkingSaving = ref(false)
const talkingForm = reactive({
  id: '',
  name: '',
  presence: 'likeness',
  narration_prompt: '',
  script_prompt: '',
  video_prompt: '',
  enabled: true,
  sort_order: 0
})
const talkingFields = [
  { key: 'narration_prompt', label: '旁白提示词', rows: 6 },
  { key: 'script_prompt', label: '分镜提示词', rows: 6 },
  { key: 'video_prompt', label: '视频提示词', rows: 10 }
]
const talkingTokenMap = {
  likeness: {
    narration_prompt: ['时长', '讲解要求', '字数上限'],
    script_prompt: ['时长', '旁白', '字数上限', '镜头时间'],
    video_prompt: ['时长', '声线', '镜头对应', '分镜']
  },
  voiceover: {
    narration_prompt: ['时长', '讲解要求', '字数上限'],
    script_prompt: ['时长', '旁白', '字数上限', '镜头时间'],
    video_prompt: ['时长', '镜头对应', '分镜']
  }
}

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
const subtitleStyles = computed(() => catalog.value.subtitle_styles || [])
function selectSubtitleStyle(item) {
  if (item.enabled === false) return
  settings.subtitle_style = item.id
}
function onSubtitleStyleEnabled(item) {
  if (item.enabled !== false) return
  const enabled = subtitleStyles.value.filter((row) => row.enabled !== false)
  if (!enabled.length) {
    item.enabled = true
    message.warning('至少保留一套启用的字幕样式')
    return
  }
  if (settings.subtitle_style === item.id) settings.subtitle_style = enabled[0].id
}
const models = computed(() => catalog.value.models || [])
const audios = computed(() => catalog.value.audios || [])
const audioTagOptions = computed(() =>
  tagsOf('audio')
    .filter((item) => item.name && item.id && !String(item.id).startsWith('new-'))
    .map((item) => ({ label: item.name, value: item.name }))
)

function sampleStyle(item) {
  if (item.shadow) {
    return { color: item.fill, textShadow: `0 2px 6px ${item.shadow}` }
  }
  const edge = [
    [-2, -2],
    [2, -2],
    [-2, 2],
    [2, 2],
    [0, -2],
    [0, 2],
    [-2, 0],
    [2, 0]
  ]
  return {
    color: item.fill,
    textShadow: edge.map(([x, y]) => `${x}px ${y}px 0 ${item.stroke}`).join(', ')
  }
}
function tagsOf(code) {
  return (catalog.value.tag_groups || []).find((item) => item.code === code)?.tags || []
}
const tagCombos = computed(() => catalog.value.tag_combos || [])
const visualTagOptions = computed(() =>
  tagGroups
    .filter((group) => group.code !== 'audio')
    .map((group) => ({
      label: group.name,
      options: tagsOf(group.code)
        .filter((item) => item.id && !String(item.id).startsWith('new-'))
        .map((item) => ({ label: item.name, value: item.id }))
    }))
)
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
function tokenLabel(token) {
  return `{${token}}`
}
function talkingTokens(field) {
  return talkingTokenMap[talkingForm.presence]?.[field] || []
}
function openTalkingPrompt(item) {
  talkingForm.id = item?.id || ''
  talkingForm.name = item?.name || ''
  talkingForm.presence = item?.presence || 'likeness'
  talkingForm.narration_prompt = item?.narration_prompt || ''
  talkingForm.script_prompt = item?.script_prompt || ''
  talkingForm.video_prompt = item?.video_prompt || ''
  talkingForm.enabled = item ? item.enabled : true
  talkingForm.sort_order = item?.sort_order || 0
  talkingModalOpen.value = true
}
function insertTalkingToken(field, token) {
  talkingForm[field] = `${talkingForm[field] || ''}{${token}}`
}
async function loadTalkingPrompts() {
  const data = await videoApi.listTalkingPrompts()
  talkingPrompts.value = data.items || []
}
async function saveTalkingPrompt() {
  talkingSaving.value = true
  try {
    await videoApi.saveTalkingPrompt(
      {
        name: talkingForm.name,
        presence: talkingForm.presence,
        narration_prompt: talkingForm.narration_prompt,
        script_prompt: talkingForm.script_prompt,
        video_prompt: talkingForm.video_prompt,
        enabled: talkingForm.enabled,
        sort_order: talkingForm.sort_order
      },
      talkingForm.id || undefined
    )
    talkingModalOpen.value = false
    await loadTalkingPrompts()
    message.success('口播提示词已保存')
  } catch (error) {
    message.error(error.message || '保存口播提示词失败')
  } finally {
    talkingSaving.value = false
  }
}
function removeTalkingPrompt(item) {
  Modal.confirm({
    title: `删除口播提示词「${item.name}」`,
    content: '删除后，生成时不再使用这条提示词。',
    okText: '删除',
    cancelText: '取消',
    onOk: async () => {
      await videoApi.deleteTalkingPrompt(item.id)
      await loadTalkingPrompts()
      message.success('已删除')
    }
  })
}
async function uploadTalkingExample(item, event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const form = new FormData()
  form.append('file', file)
  try {
    await videoApi.uploadTalkingPromptExample(item.id, form)
    await loadTalkingPrompts()
    message.success('案例视频已上传')
  } catch (error) {
    message.error(error.message || '上传案例视频失败')
  }
}
async function load() {
  stopPreview()
  catalog.value = await videoApi.config()
  for (const item of catalog.value.models || []) {
    item.point_rates = {
      '480P': 3.024,
      '720P': 6.552,
      '1080P': 14.112,
      ...(item.point_rates || {})
    }
  }
  settings.default_prompt = catalog.value.default_prompt || ''
  settings.subtitle_prompt = catalog.value.subtitle_prompt || ''
  settings.subtitle_style = catalog.value.subtitle_style || 'white-black'
  for (const item of catalog.value.subtitle_styles || []) {
    item.enabled = item.enabled !== false
  }
  settings.audio_points = catalog.value.audio_points || 0
  settings.cover_points = catalog.value.cover_points ?? 8
  settings.own_voice_enabled = catalog.value.own_voice_enabled !== false
  settings.subtitle_switch_enabled = catalog.value.subtitle_switch_enabled === true
  settings.cover_model_name = catalog.value.cover_model_name || 'qwen-image-3.0'
  settings.cover_workspace_id = catalog.value.cover_workspace_id || ''
  settings.cover_region = catalog.value.cover_region || 'cn-beijing'
  settings.cover_api_key = ''
  for (const item of catalog.value.audios || []) {
    item.tag_names = (item.tag_ids || []).map(audioTagName).filter(Boolean)
  }
  await loadTalkingPrompts()
}
async function saveSettings() {
  const payload = {
    default_prompt: settings.default_prompt,
    subtitle_prompt: settings.subtitle_prompt,
    subtitle_style: settings.subtitle_style,
    subtitle_style_enabled: Object.fromEntries(
      (catalog.value.subtitle_styles || []).map((item) => [item.id, item.enabled !== false])
    ),
    audio_points: settings.audio_points,
    cover_points: settings.cover_points,
    own_voice_enabled: settings.own_voice_enabled,
    subtitle_switch_enabled: settings.subtitle_switch_enabled
  }
  catalog.value = await videoApi.updateSettings(payload)
  settings.subtitle_style = catalog.value.subtitle_style || settings.subtitle_style
  settings.own_voice_enabled = catalog.value.own_voice_enabled !== false
  settings.subtitle_switch_enabled = catalog.value.subtitle_switch_enabled === true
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
    point_rates: {
      ...(catalog.value.point_rate_presets?.['wan3.0-video'] || {
        '480P': 3.024,
        '720P': 6.552,
        '1080P': 14.112
      })
    },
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
  await videoApi.saveTag(
    { ...item, group_code: item.group_code || tagGroup.value },
    String(item.id).startsWith('new-') ? null : item.id
  )
  message.success('标签已保存')
  await load()
}
async function saveOptionGroup(code) {
  const items = optionsOf(code).filter((item) => {
    if (!String(item.id).startsWith('new-')) return true
    return Boolean(String(item.value || '').trim() || String(item.label || '').trim())
  })
  savingOptions.value = true
  try {
    for (const item of items) {
      await videoApi.saveOption(item, String(item.id).startsWith('new-') ? null : item.id)
    }
    message.success('已保存')
    await load()
  } catch (error) {
    message.error(error?.message || '保存失败')
  } finally {
    savingOptions.value = false
  }
}
async function saveTagCombo(item) {
  await videoApi.saveTagCombo(
    {
      name: item.name,
      tag_ids: item.tag_ids || [],
      enabled: item.enabled !== false,
      sort_order: item.sort_order || 0
    },
    String(item.id).startsWith('new-') ? null : item.id
  )
  message.success('组合已保存')
  await load()
}
async function removeTagCombo(item) {
  await videoApi.deleteTagCombo(item.id)
  message.success('组合已删除')
  await load()
}
function addTagCombo() {
  catalog.value.tag_combos = catalog.value.tag_combos || []
  catalog.value.tag_combos.push({
    id: `new-${Date.now()}`,
    name: '',
    tag_ids: [],
    enabled: true,
    sort_order: (catalog.value.tag_combos.length || 0) + 1
  })
}
function addTag(code) {
  const group = (catalog.value.tag_groups || []).find((item) => item.code === code)
  if (!group) return
  group.tags.push({
    id: `new-${Date.now()}`,
    group_code: code,
    name: '',
    prompt_text: '',
    enabled: true,
    sort_order: 99
  })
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
.upload-tag {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--gray-700);
}
.upload-tag :deep(.ant-select) {
  width: 240px;
}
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
.talking-prompt-row {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--gray-200);
}
.talking-prompt-main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.talking-example {
  width: 180px;
  max-height: 320px;
  background: var(--gray-1000);
}
.talking-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.talking-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  color: var(--gray-700);
  font-size: 13px;
}
.talking-field-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  color: var(--gray-1000);
}
.token-chip {
  padding: 2px 8px;
  border: 1px solid var(--gray-200);
  border-radius: 12px;
  background: var(--gray-0);
  color: var(--main-700);
  cursor: pointer;
}
.upload-example {
  position: relative;
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 8px;
  border: 1px solid var(--gray-200);
  border-radius: 4px;
  color: var(--gray-1000);
  font-size: 12px;
  cursor: pointer;
}
.upload-example input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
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
.audio-field :deep(.ant-select) {
  width: 220px;
}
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
.hint {
  margin: 0 0 8px;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 1.5;
}
.style-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  max-width: 840px;
  margin-bottom: 16px;
}
.style-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--gray-200);
  border-radius: 8px;
  background: var(--gray-0);
  text-align: left;
  cursor: pointer;
}
.style-card.selected {
  border-color: var(--main-700);
  box-shadow: 0 0 0 1px var(--main-700);
}
.style-card.disabled {
  opacity: 0.55;
  cursor: default;
}
.style-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.style-name {
  color: var(--gray-1000);
  font-size: 14px;
}
.style-sample {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 72px;
  padding: 8px;
  border-radius: 6px;
  background: linear-gradient(90deg, #e6d3b3 0 50%, #2c2c2c 50% 100%);
  font-family:
    'Source Han Sans SC', 'Noto Sans CJK SC', 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.3;
}
.save-subtitle {
  margin-top: 12px;
}
@media (max-width: 800px) {
  .style-grid {
    grid-template-columns: 1fr;
  }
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
.combo-title {
  margin: 0 0 8px;
  font-size: 15px;
}
.combo-block :deep(.ant-select) {
  min-width: 360px;
}
.pane-save {
  display: flex;
  gap: 8px;
  margin-top: 4px;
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
