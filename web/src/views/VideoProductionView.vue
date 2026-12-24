<template>
  <div class="video-page">
    <section class="video-form">
      <div class="mode-bar">
        <a-radio-group v-model:value="mode" button-style="solid">
          <a-radio-button value="production">自由创作</a-radio-button>
          <a-radio-button value="talking">口播视频</a-radio-button>
        </a-radio-group>
      </div>
      <template v-if="mode === 'production'">
        <div class="form-scroll">
          <p class="hint">
            参考素材可拖动调整顺序。标签会把对应句子写入画面描述，改过的句子以输入框为准。
          </p>

          <div class="field-block">
            <div class="field-head">
              <label class="required-label"><span class="req">*</span>参考素材</label>
              <button type="button" class="clear-btn" @click="clearMaterials">清空</button>
            </div>
            <p class="material-meta">
              {{ selectedImages.length }}/{{ maxMaterials }}·图片/视频/音频
            </p>
            <div class="material-row">
              <div v-if="selectedImages.length" class="picked">
                <figure
                  v-for="(item, index) in selectedImages"
                  :key="item.id"
                  class="picked-card"
                  draggable="true"
                  @dragstart="dragIndex = index"
                  @dragover.prevent
                  @drop="dropImage(index)"
                >
                  <div class="picked-thumb">
                    <button
                      type="button"
                      class="picked-zoom"
                      :aria-label="`放大预览 ${item.name}`"
                      @click.stop="openPickedPreview(index)"
                    >
                      <img :src="item.preview" :alt="item.name" />
                    </button>
                    <button
                      type="button"
                      class="picked-remove"
                      aria-label="删除"
                      @click.stop="removeImage(item.id)"
                    >
                      <X :size="14" />
                    </button>
                    <span v-if="String(item.id).startsWith('local-')" class="picked-uploading"
                      >上传中</span
                    >
                    <a-dropdown v-else :trigger="['click']" placement="topRight">
                      <button type="button" class="picked-role" @click.stop>
                        <span>{{ materialBadge(item) }}</span>
                        <ChevronDown :size="12" />
                      </button>
                      <template #overlay>
                        <a-menu @click="({ key }) => onMaterialAction(item, key)">
                          <a-menu-item key="reference">参考图</a-menu-item>
                          <a-menu-item key="cover">封面</a-menu-item>
                        </a-menu>
                      </template>
                    </a-dropdown>
                  </div>
                  <figcaption :title="item.name">
                    {{ index + 1 }}.
                    {{ String(item.id).startsWith('local-') ? '上传中' : item.name }}
                  </figcaption>
                </figure>
              </div>
              <div class="material-actions">
                <button
                  type="button"
                  class="material-tile"
                  @click="pickUpload"
                  aria-label="上传图片"
                >
                  <Plus :size="28" :stroke-width="1.5" />
                </button>
                <button type="button" class="material-tile library" @click="openLibrary">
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
            <p v-if="materialHint" class="hint">{{ materialHint }}</p>
            <p v-if="frameConflict" class="error">
              首帧、尾帧不能和参考图一起用。封面图可以单独保留；其他参考图请删掉，或取消首尾帧后再提交。
            </p>
          </div>

          <div class="field-block">
            <div class="field-head">
              <label>生成封面</label>
              <a-switch
                v-model:checked="form.with_cover"
                checked-children="开"
                un-checked-children="关"
              />
            </div>
            <template v-if="form.with_cover">
              <div class="field-head">
                <label class="required-label"
                  ><span class="req">*</span>封面标题<span class="label-note">可换行</span></label
                >
                <button type="button" class="clear-btn" @click="form.cover_title = ''">清空</button>
              </div>
              <a-textarea
                v-model:value="form.cover_title"
                placeholder="示例: 洋湖天序120㎡"
                :rows="2"
                :maxlength="60"
                show-count
              />
              <div class="field-head">
                <label class="required-label"><span class="req">*</span>封面副标题</label>
                <button type="button" class="clear-btn" @click="form.cover_subtitle = ''">
                  清空
                </button>
              </div>
              <a-input
                v-model:value="form.cover_subtitle"
                placeholder="示例: 现代雅致实景案例分享"
                allow-clear
                :maxlength="120"
              />
            </template>
          </div>

          <div v-if="subtitleSwitchEnabled" class="field-block">
            <div class="field-head">
              <label>生成字幕</label>
              <a-switch
                v-model:checked="form.subtitle_enabled"
                checked-children="开"
                un-checked-children="关"
              />
            </div>
            <template v-if="form.subtitle_enabled">
              <div class="subtitle-panel">
                <p v-if="!subtitleImages.length" class="hint">
                  请先选择参考图。每张参考图各写一句。
                </p>
                <div v-for="(image, index) in subtitleImages" :key="image.id" class="subtitle-line">
                  <div class="field-head">
                    <label>参考图 {{ index + 1 }}</label>
                    <button
                      v-if="index === 0"
                      type="button"
                      class="linkish"
                      :disabled="recognizing"
                      @click="recognizeSubtitle"
                    >
                      {{ recognizing ? '识别中' : '从图片识别字幕' }}
                    </button>
                  </div>
                  <div class="subtitle-input">
                    <a-textarea
                      v-model:value="form.subtitle_lines[index]"
                      :rows="2"
                      :maxlength="subtitleSegmentLimit"
                      :disabled="recognizing"
                      placeholder="这一张参考图对应画面的字幕"
                    />
                    <span class="subtitle-count"
                      >{{ subtitleLineLength(index) }}/{{ subtitleSegmentLimit }}</span
                    >
                  </div>
                </div>
                <p v-if="subtitleImages.length" class="hint">
                  每张参考图一句，贴字幕时一句对应一个画面。从图片识别至少两张参考图，上传完成前不能识别。每句至少
                  2 个字，这一段最多 {{ subtitleSegmentLimit }} 个字。样式是「{{
                    subtitleStyleName
                  }}」。
                </p>
              </div>
            </template>
          </div>

          <div v-if="tagCombos.length" class="field-block">
            <div class="field-head">
              <label>视频风格</label>
              <button type="button" class="linkish" @click="toggleVisualDetail">
                {{ visualDetailOpen ? '收起' : '修改' }}
              </button>
            </div>
            <div class="choices">
              <button
                v-for="combo in tagCombos"
                :key="combo.id"
                type="button"
                class="choice style-choice"
                :class="{ on: tagComboSelected(combo) }"
                @click="applyTagCombo(combo)"
              >
                {{ combo.name }}
              </button>
            </div>
          </div>

          <div v-if="showVisualDetail" class="field-block">
            <div class="field-head">
              <label class="required-label"
                ><span class="req">*</span>画面描述 {{ form.prompt.length }}/8000</label
              >
              <div class="field-actions">
                <button type="button" class="linkish" @click="promptOpen = !promptOpen">
                  {{ promptOpen ? '收起' : '自定义' }}
                </button>
                <button type="button" class="clear-btn" @click="clearPrompt">清空</button>
              </div>
            </div>
            <a-textarea v-if="promptOpen" v-model:value="form.prompt" :rows="6" :maxlength="8000" />
            <p v-else class="hint">默认使用视频配置中的画面描述，点「自定义」可修改。</p>
          </div>

          <div v-if="showVisualDetail" class="field-block">
            <div class="field-head">
              <label>运镜标签</label>
              <button type="button" class="clear-btn" @click="clearVisualTags">清空</button>
            </div>
            <a-tabs v-model:activeKey="visualTab" class="visual-tabs">
              <a-tab-pane v-for="group in visualGroups" :key="group.code" :tab="group.name">
                <div class="choices">
                  <button
                    v-for="tag in group.tags"
                    :key="tag.id"
                    type="button"
                    class="choice"
                    :class="{ on: form.tag_ids.includes(tag.id) }"
                    @click="toggleTag(group, tag)"
                  >
                    {{ tag.name }}
                  </button>
                </div>
              </a-tab-pane>
            </a-tabs>
          </div>

          <div class="rule-divider" role="separator"><span>规则</span></div>

          <div class="field-block">
            <div class="field-head">
              <label class="required-label"><span class="req">*</span>时长</label>
              <button type="button" class="clear-btn" @click="form.duration = ''">清空</button>
            </div>
            <div class="choices">
              <button
                v-for="item in catalog.options.duration || []"
                :key="item.id"
                type="button"
                class="choice"
                :class="{ on: form.duration === item.value }"
                @click="form.duration = item.value"
              >
                {{ item.label }}
              </button>
            </div>
          </div>

          <div class="field-block">
            <div class="field-head">
              <label class="required-label"><span class="req">*</span>画幅</label>
              <button type="button" class="clear-btn" @click="form.aspect = ''">清空</button>
            </div>
            <div class="aspects">
              <button
                v-for="item in catalog.options.aspect || []"
                :key="item.id"
                type="button"
                class="aspect"
                :class="{ on: form.aspect === item.value }"
                @click="form.aspect = item.value"
              >
                <span class="frame" :style="aspectStyle(item.value)" />
                <strong>{{ item.value }}</strong>
                <small>{{ aspectNote(item.value) }}</small>
              </button>
            </div>
          </div>

          <div class="field-block">
            <div class="field-head">
              <label class="required-label"><span class="req">*</span>清晰度</label>
              <button type="button" class="clear-btn" @click="form.clarity = ''">清空</button>
            </div>
            <div class="clarities">
              <button
                v-for="item in catalog.options.clarity || []"
                :key="item.id"
                type="button"
                class="clarity"
                :class="{ on: form.clarity === item.value }"
                @click="form.clarity = item.value"
              >
                <strong>{{ item.label }}</strong>
                <small>{{ clarityNote(item.value) }}</small>
              </button>
            </div>
          </div>

          <div class="field-block">
            <div class="field-head">
              <span>生成音频</span>
              <div class="field-actions">
                <a-switch v-model:checked="form.with_audio" />
                <button type="button" class="clear-btn" @click="clearAudio">清空</button>
              </div>
            </div>
            <p class="hint">开启后可选择 AI 自动配乐，或从曲库选曲混音</p>
            <div v-if="form.with_audio" class="audio-pick">
              <button
                type="button"
                class="audio-mode-row"
                :class="{ on: form.audio_mode === 'auto' }"
                @click="selectAudioAuto"
              >
                <span class="audio-mode-radio" :class="{ on: form.audio_mode === 'auto' }" />
                <span class="audio-mode-copy">
                  <strong>使用 AI 自动生成</strong>
                  <small>生成视频时由模型自动配置音轨，无需选曲</small>
                </span>
              </button>
              <button
                type="button"
                class="audio-mode-row"
                :class="{ on: form.audio_mode === 'library' }"
                @click="selectAudioLibrary"
              >
                <span class="audio-mode-radio" :class="{ on: form.audio_mode === 'library' }" />
                <span class="audio-mode-copy">
                  <strong>从曲库选曲</strong>
                  <small>从下方曲目中选择一条混音，最多展示 3 条</small>
                </span>
              </button>
              <div v-if="form.audio_mode === 'library'" class="audio-list">
                <div
                  v-for="item in visibleAudios"
                  :key="item.id"
                  class="audio-row"
                  :class="{ on: form.audio_id === item.id }"
                >
                  <button type="button" class="audio-name" @click="selectLibraryAudio(item)">
                    {{ item.name }}
                  </button>
                  <button
                    type="button"
                    class="audio-play"
                    :disabled="!item.preview_url"
                    @click="previewAudio(item)"
                  >
                    {{ previewId === item.id ? '停止' : '试听' }}
                  </button>
                </div>
                <audio ref="previewEl" :src="previewUrl" @ended="previewId = ''" />
                <p v-if="!visibleAudios.length" class="hint">
                  还没有音频，请先在视频配置里上传，或改用 AI 自动生成
                </p>
              </div>
            </div>
          </div>
        </div>

        <div class="submit-block">
          <p v-if="submitBlocker" class="error">{{ submitBlocker }}</p>
          <div class="submit-row">
            <div class="quote-lines">
              <p class="quote">预计 {{ quotedPoints ?? '-' }} 积分</p>
              <p class="quote">账户可用 {{ points.company_balance ?? '-' }}</p>
            </div>
            <a-button
              type="primary"
              :disabled="submitting || Boolean(submitBlocker)"
              :loading="submitting"
              @click="submit"
              >生成视频</a-button
            >
          </div>
          <p v-if="errorText" class="error">{{ errorText }}</p>
        </div>
      </template>
      <TalkingVideoForm
        v-else
        ref="talkingFormRef"
        :seed-cases="selectedImages"
        @created="onTalkingCreated"
      />
    </section>

    <section class="video-records">
      <div class="record-filters">
        <a-radio-group v-model:value="recordKind" button-style="solid">
          <a-radio-button value="all">全部</a-radio-button>
          <a-radio-button value="production">自由创作</a-radio-button>
          <a-radio-button value="talking">口播视频</a-radio-button>
        </a-radio-group>
        <div class="status-filters">
          <button
            v-for="item in filters"
            :key="item.value"
            type="button"
            :class="{ on: status === item.value }"
            @click="status = item.value"
          >
            {{ item.label }}
          </button>
        </div>
      </div>
      <div class="record-grid">
        <article v-for="job in jobs" :key="job.id" class="record-card" @click="openDetail(job)">
          <p class="card-line">{{ cardHeadline(job) }}</p>
          <p class="card-task-code" :title="job.id">任务编码 {{ job.id }}</p>
          <p class="card-prompt">{{ cardCopy(job) }}</p>
          <div class="chips">
            <span>{{ isTalking(job) ? '口播视频' : '自由创作' }}</span>
            <span>{{ job.options?.duration || '-' }}秒</span>
            <span v-if="!isTalking(job)">{{ job.options?.aspect }}</span>
            <span v-if="isTalking(job)">{{ job.use_likeness ? '本人形象' : '画外音' }}</span>
            <span v-if="isTalking(job) && job.use_own_voice">本人声音</span>
            <span>{{ job.options?.clarity || '-' }}</span>
            <span v-if="isTalking(job) && job.subtitle?.enabled">空间字幕</span>
            <span>{{ isTalking(job) || job.with_audio ? '有声' : '无声' }}</span>
            <span v-if="job.combo_name">【{{ job.combo_name }}】</span>
          </div>
          <div class="card-stage" :class="job.status">
            <div v-if="job.status === 'failed'" class="stage-state failed">
              <strong>生成失败</strong>
              <p>{{ job.error_message || '生成没有完成' }}</p>
              <a-button type="primary" size="small" @click.stop="regenerate(job.id)"
                >重新生成</a-button
              >
            </div>
            <video
              v-else-if="playingCardId === job.id && job.result?.playback_url"
              :src="job.result.playback_url"
              controls
              autoplay
              @click.stop
            />
            <button
              v-else-if="job.status === 'succeeded' && job.result?.playback_url"
              type="button"
              class="card-play"
              @click.stop="playingCardId = job.id"
            >
              <img
                v-if="cardPoster(job)"
                class="card-cover"
                :src="cardPoster(job)"
                alt="视频封面"
              />
              <span>播放</span>
            </button>
            <img
              v-else-if="cardPoster(job)"
              class="card-cover"
              :src="cardPoster(job)"
              alt="视频封面"
            />
            <div v-else class="stage-state">
              <img v-if="cardPoster(job)" class="card-cover" :src="cardPoster(job)" alt="参考图" />
              <span class="spinner" />
              <strong>{{ statusText(job.status) }}</strong>
              <small>{{ job.progress || 0 }}%</small>
              <i :style="{ width: `${job.progress || 0}%` }" />
            </div>
            <div
              v-if="isCoverBusy(job) && job.status === 'succeeded'"
              :class="job.result?.playback_url ? 'cover-badge' : 'cover-overlay'"
            >
              <span class="spinner" />
              <strong>{{ coverStatusText(job) }}</strong>
            </div>
          </div>
          <p
            v-if="coverStatusText(job)"
            class="cover-status"
            :class="{ ok: isCoverReady(job), bad: job.result?.cover?.status === 'failed' }"
          >
            {{ coverStatusText(job) }}
          </p>
          <div
            v-if="
              (!isTalking(job) && (isCoverReady(job) || canRetryCover(job))) ||
              job.result?.playback_url
            "
            class="card-actions"
          >
            <a-button v-if="isCoverReady(job)" @click.stop="openCoverPreview(job)"
              >查看封面</a-button
            >
            <a-button v-if="isCoverReady(job)" @click.stop="downloadCover(job)">下载封面</a-button>
            <a-button
              v-if="job.result?.playback_url"
              type="primary"
              @click.stop="downloadVideo(job)"
              >下载视频</a-button
            >
            <a-button
              v-if="job.result?.cover?.status === 'failed'"
              type="primary"
              :loading="coverRetryingId === job.id"
              @click.stop="regenerateCover(job.id)"
              >重新生成封面</a-button
            >
          </div>
          <dl class="card-meta">
            <div>
              <dt>尺寸</dt>
              <dd>{{ pixelSize(job) }}</dd>
            </div>
            <div>
              <dt>创建时间</dt>
              <dd>{{ formatTime(job.created_at) }}</dd>
            </div>
            <div>
              <dt>耗时</dt>
              <dd>{{ elapsedText(job) }}</dd>
            </div>
            <div>
              <dt>积分</dt>
              <dd>{{ job.points }}积分</dd>
            </div>
          </dl>
          <a-button v-if="job.status === 'queued'" block @click.stop="cancel(job.id)"
            >取消并退回积分</a-button
          >
        </article>
      </div>
      <p v-if="!jobs.length" class="hint">还没有视频记录</p>
      <a-button
        v-if="jobsHasMore"
        class="load-more"
        :loading="jobsLoadingMore"
        @click="loadJobs({ append: true })"
      >
        加载更多
      </a-button>
    </section>

    <a-modal
      v-model:open="detailOpen"
      class="video-detail-modal"
      :width="920"
      centered
      destroy-on-close
      :footer="null"
    >
      <template #title>
        <div class="detail-title">
          <span>{{ isTalking(detailJob) ? '口播详情' : '视频详情' }}</span>
          <small v-if="detailJob?.id" class="detail-task-code" :title="detailJob.id"
            >任务编码 {{ detailJob.id }}</small
          >
        </div>
      </template>
      <div v-if="detailJob" class="video-detail-layout">
        <section class="detail-player" aria-label="视频播放">
          <video
            v-if="detailJob.status === 'succeeded' && detailPlaybackUrl"
            :key="detailJob.id"
            :src="detailPlaybackUrl"
            controls
            playsinline
          />
          <div v-else-if="detailJob.status === 'failed'" class="stage-state failed">
            <strong>生成失败</strong>
            <p>{{ detailJob.error_message || '生成没有完成' }}</p>
          </div>
          <div v-else class="stage-state">
            <span class="spinner" />
            <strong>{{ statusText(detailJob.status) }}</strong>
            <small>{{ detailJob.progress || 0 }}%</small>
          </div>
          <div
            v-if="isCoverBusy(detailJob) && detailJob.status === 'succeeded'"
            :class="detailPlaybackUrl ? 'cover-badge' : 'cover-overlay detail-cover-overlay'"
          >
            <span class="spinner" />
            <strong>{{ coverStatusText(detailJob) }}</strong>
          </div>
        </section>
        <div class="detail-info">
          <template v-if="isTalking(detailJob)">
            <section>
              <strong>旁白</strong>
              <p>{{ detailJob.narration || '暂无' }}</p>
            </section>
            <section>
              <strong>分镜脚本</strong>
              <p>{{ detailJob.script || '暂无' }}</p>
            </section>
            <section v-if="detailJob.subtitle?.enabled">
              <strong>空间字幕</strong>
              <p>
                {{
                  (detailJob.subtitle.lines || []).map((line) => `· ${line} ·`).join('\n') || '暂无'
                }}
              </p>
            </section>
            <section v-else-if="detailJob.subtitle?.skip_reason">
              <strong>空间字幕</strong>
              <p>{{ detailJob.subtitle.skip_reason }}</p>
            </section>
            <section v-if="detailJob.portrait || (detailJob.case_images || []).length">
              <strong>图片</strong>
              <div class="detail-images">
                <div v-if="detailJob.portrait" class="detail-image-card">
                  <img :src="talkingThumb(detailJob.portrait.id)" alt="形象照" />
                  <span>形象</span>
                </div>
                <div
                  v-for="(item, index) in detailJob.case_images || []"
                  :key="item.id"
                  class="detail-image-card"
                >
                  <img :src="talkingThumb(item.id)" :alt="`案例图 ${index + 1}`" />
                  <span>{{ index + 1 }}</span>
                </div>
              </div>
            </section>
            <section v-if="showsCover(detailJob)">
              <strong>封面</strong>
              <div class="detail-cover-row">
                <button
                  v-if="isCoverReady(detailJob)"
                  type="button"
                  class="detail-cover-shot"
                  @click="openCoverPreview(detailJob)"
                >
                  <img :src="detailJob.result.cover.playback_url" alt="视频封面" />
                </button>
                <div class="detail-cover-copy">
                  <p>{{ detailJob.cover?.title || '—' }}</p>
                  <p>{{ detailJob.cover?.subtitle || '' }}</p>
                  <p
                    class="cover-status"
                    :class="{
                      ok: isCoverReady(detailJob),
                      bad: detailJob.result?.cover?.status === 'failed'
                    }"
                  >
                    {{ coverStatusText(detailJob) || '暂无封面状态' }}
                  </p>
                </div>
              </div>
              <div v-if="isCoverReady(detailJob) || canRetryCover(detailJob)" class="download-row">
                <a-button v-if="isCoverReady(detailJob)" @click="downloadCover(detailJob)"
                  >下载封面</a-button
                >
                <a-button
                  v-if="canRetryCover(detailJob)"
                  :loading="coverRetryingId === detailJob.id"
                  @click="regenerateCover(detailJob.id)"
                  >{{
                    detailJob.result?.cover?.status === 'failed' ? '重新生成封面' : '再生成封面'
                  }}</a-button
                >
              </div>
            </section>
          </template>
          <template v-else>
            <section>
              <strong>画面描述</strong>
              <p>{{ detailJob.prompt || '暂无画面描述' }}</p>
            </section>
            <section v-if="detailJob.subtitle?.enabled || detailJob.subtitle?.skip_reason">
              <strong>字幕</strong>
              <p v-if="!detailJob.subtitle.enabled">{{ detailJob.subtitle.skip_reason }}</p>
              <p v-for="(line, index) in detailSubtitleLines" :key="index">
                第 {{ index + 1 }} 段：{{ line }}
              </p>
              <p v-if="detailJob.subtitle.enabled && detailJob.subtitle.style">
                样式：{{ detailJob.subtitle.style.name }}
              </p>
            </section>
            <section v-if="detailImages.length">
              <strong>参考图</strong>
              <div class="detail-images">
                <button
                  v-for="(item, index) in detailImages"
                  :key="item.id || index"
                  type="button"
                  class="detail-image-card"
                  @click="openDetailImagePreview(index)"
                >
                  <img :src="item.playback_url" :alt="`参考图 ${index + 1}`" />
                  <span>{{ detailImageBadge(item) }}</span>
                </button>
              </div>
            </section>
            <section v-if="showsCover(detailJob)">
              <strong>封面</strong>
              <div class="detail-cover-row">
                <button
                  v-if="isCoverReady(detailJob)"
                  type="button"
                  class="detail-cover-shot"
                  @click="openCoverPreview(detailJob)"
                >
                  <img :src="detailJob.result.cover.playback_url" alt="视频封面" />
                </button>
                <div class="detail-cover-copy">
                  <p>{{ detailJob.cover?.title || '—' }}</p>
                  <p>{{ detailJob.cover?.subtitle || '' }}</p>
                  <p
                    class="cover-status"
                    :class="{
                      ok: isCoverReady(detailJob),
                      bad: detailJob.result?.cover?.status === 'failed'
                    }"
                  >
                    {{ coverStatusText(detailJob) || '暂无封面状态' }}
                  </p>
                </div>
              </div>
            </section>
            <section v-if="showsCover(detailJob) || detailJob.result?.playback_url">
              <div
                v-if="
                  isCoverReady(detailJob) ||
                  detailJob.result?.playback_url ||
                  canRetryCover(detailJob)
                "
                class="download-row"
              >
                <a-button
                  v-if="showsCover(detailJob) && isCoverReady(detailJob)"
                  @click="downloadCover(detailJob)"
                  >下载封面</a-button
                >
                <a-button
                  v-if="detailJob.result?.playback_url"
                  type="primary"
                  @click="downloadVideo(detailJob)"
                  >下载视频</a-button
                >
                <a-button
                  v-if="showsCover(detailJob) && canRetryCover(detailJob)"
                  :loading="coverRetryingId === detailJob.id"
                  @click="regenerateCover(detailJob.id)"
                  >{{
                    detailJob.result?.cover?.status === 'failed' ? '重新生成封面' : '再生成封面'
                  }}</a-button
                >
              </div>
            </section>
            <section v-if="detailJob.combo_name || detailJob.tags?.length">
              <strong>标签</strong>
              <p>{{ detailTagText(detailJob) }}</p>
            </section>
          </template>
          <section v-if="isTalking(detailJob) && detailJob.result?.playback_url">
            <a-button type="primary" @click="downloadVideo(detailJob)">下载视频</a-button>
          </section>
          <section>
            <strong>生成参数</strong>
            <div class="chips">
              <span>{{ isTalking(detailJob) ? '口播视频' : '自由创作' }}</span>
              <span>{{ detailJob.options?.duration || '-' }}秒</span>
              <span v-if="!isTalking(detailJob)">{{ detailJob.options?.aspect }}</span>
              <span v-if="isTalking(detailJob)">{{
                detailJob.use_likeness ? '本人形象' : '画外音'
              }}</span>
              <span v-if="isTalking(detailJob) && detailJob.use_own_voice">本人声音</span>
              <span>{{ detailJob.options?.clarity || '-' }}</span>
              <span>{{ isTalking(detailJob) || detailJob.with_audio ? '有声' : '无声' }}</span>
            </div>
          </section>
          <section class="detail-facts">
            <div>
              <span>尺寸</span><b>{{ pixelSize(detailJob) }}</b>
            </div>
            <div>
              <span>创建时间</span><b>{{ formatTime(detailJob.created_at) }}</b>
            </div>
            <div>
              <span>耗时</span><b>{{ elapsedText(detailJob) }}</b>
            </div>
            <div>
              <span>积分</span><b>{{ detailJob.points }}</b>
            </div>
            <div>
              <span>模型</span><b>{{ modelName(detailJob) }}</b>
            </div>
            <div>
              <span>状态</span><b>{{ statusText(detailJob.status) }}</b>
            </div>
          </section>
        </div>
      </div>
      <div class="detail-actions">
        <a-button @click="detailOpen = false">关闭</a-button>
        <a-button
          v-if="detailJob?.status === 'failed'"
          type="primary"
          @click="regenerate(detailJob.id)"
          >重新生成</a-button
        >
      </div>
    </a-modal>

    <MaterialImagePickerModal
      v-model:open="libraryOpen"
      multiple
      :max-selection="maxMaterials"
      :excluded-item-ids="libraryExcludedIds"
      title="从素材库选择图片"
      :description="`勾选参考素材，已加入 ${selectedImages.length}/${maxMaterials}`"
      confirm-text="确认添加所选图片"
      @select-batch="onLibrarySelectBatch"
    />

    <a-modal
      v-model:open="pickedPreviewOpen"
      class="video-ref-preview-modal"
      :title="pickedPreviewTitle"
      :footer="null"
      :width="'min(900px, 92vw)'"
      centered
      destroy-on-close
      @cancel="closePickedPreview"
    >
      <div v-if="pickedPreviewUrl" class="ref-preview-body">
        <img :src="pickedPreviewUrl" :alt="pickedPreviewTitle" />
        <div v-if="selectedImages.length > 1" class="ref-preview-nav">
          <a-button @click="shiftPickedPreview(-1)">上一张</a-button>
          <span>{{ pickedPreviewIndex + 1 }} / {{ selectedImages.length }}</span>
          <a-button @click="shiftPickedPreview(1)">下一张</a-button>
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="coverPreviewOpen"
      class="video-ref-preview-modal"
      title="视频封面"
      :footer="null"
      :width="'min(480px, 92vw)'"
      centered
      destroy-on-close
      :z-index="1100"
    >
      <div v-if="coverPreviewJob" class="ref-preview-body">
        <img
          v-if="coverPreviewJob.result?.cover?.playback_url"
          :src="coverPreviewJob.result.cover.playback_url"
          alt="视频封面"
        />
        <div class="ref-preview-nav">
          <a-button
            :loading="coverRetryingId === coverPreviewJob.id"
            :disabled="!canRetryCover(coverPreviewJob)"
            @click="regenerateCover(coverPreviewJob.id)"
            >重新生成封面</a-button
          >
        </div>
      </div>
    </a-modal>

    <a-modal
      v-model:open="detailImagePreviewOpen"
      class="video-ref-preview-modal"
      :title="detailImagePreviewTitle"
      :footer="null"
      :width="'min(900px, 92vw)'"
      centered
      destroy-on-close
      @cancel="closeDetailImagePreview"
    >
      <div v-if="detailImagePreviewItem" class="ref-preview-body">
        <img :src="detailImagePreviewItem.playback_url" :alt="detailImagePreviewTitle" />
        <div v-if="detailImages.length > 1" class="ref-preview-nav">
          <a-button @click="shiftDetailImagePreview(-1)">上一张</a-button>
          <span>{{ detailImagePreviewIndex + 1 }} / {{ detailImages.length }}</span>
          <a-button @click="shiftDetailImagePreview(1)">下一张</a-button>
        </div>
      </div>
    </a-modal>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { ChevronDown, Folder, Plus, X } from 'lucide-vue-next'
import MaterialImagePickerModal from '@/components/material/MaterialImagePickerModal.vue'
import TalkingVideoForm from '@/views/TalkingVideoView.vue'
import { materialLibraryApi } from '@/apis/material_library_api'
import { videoApi } from '@/apis/video_api'
import { isCaseGalleryChild, isEnterpriseCaseGallery } from '@/utils/caseGallery'
import { prepareVideoUploadImage } from '@/utils/materialUploadImage'
import { formatRelative } from '@/utils/time'
import { durationForImageCount, maxImagesForDurationOptions } from '@/utils/videoDuration'

const catalog = reactive({
  models: [],
  tag_groups: [],
  tag_combos: [],
  options: {},
  audios: [],
  default_prompt: ''
})
const maxMaterials = computed(() => {
  const configured = Number(catalog.max_images)
  if (Number.isFinite(configured) && configured > 0) return configured
  return maxImagesForDurationOptions(catalog.options?.duration || [], 3)
})
const form = reactive({
  model_id: '',
  prompt: '',
  image_ids: [],
  tag_ids: [],
  combo_id: '',
  duration: '',
  aspect: '',
  clarity: '',
  count: '1',
  with_audio: true,
  audio_mode: 'auto',
  audio_id: '',
  cover_title: '',
  cover_subtitle: '',
  cover_image_id: '',
  with_cover: true,
  subtitle_enabled: false,
  subtitle_text: '',
  subtitle_lines: []
})
const selectedImages = ref([])
const talkingFormRef = ref(null)
const libraryOpen = ref(false)
const libraryExcludedIds = computed(() =>
  selectedImages.value.map((item) => item.id).filter((id) => id && !String(id).startsWith('local-'))
)
const jobs = ref([])
const detailJob = ref(null)
const detailPlaybackUrl = ref('')
const promptOpen = ref(false)
const visualDetailOpen = ref(false)
const coverImageId = computed({
  get: () =>
    form.cover_image_id ||
    selectedImages.value.find((item) => !String(item.id).startsWith('local-'))?.id ||
    selectedImages.value[0]?.id ||
    '',
  set: (id) => {
    form.cover_image_id = id
  }
})
const detailOpen = computed({
  get: () => detailJob.value != null,
  set: (open) => {
    if (!open) {
      detailJob.value = null
      detailPlaybackUrl.value = ''
      detailImagePreviewIndex.value = -1
    }
  }
})
function sameMedia(prev, next) {
  return Boolean(
    prev?.object_name &&
    next?.object_name &&
    prev.object_name === next.object_name &&
    prev.bucket_name === next.bucket_name
  )
}
function stableResult(prev, next) {
  const prevResult = prev?.result || {}
  const nextResult = { ...(next?.result || {}) }
  if (prevResult.playback_url && sameMedia(prevResult, nextResult)) {
    nextResult.playback_url = prevResult.playback_url
  }
  const prevCover = prevResult.cover || {}
  const nextCover = { ...(nextResult.cover || {}) }
  if (prevCover.playback_url && sameMedia(prevCover, nextCover)) {
    nextCover.playback_url = prevCover.playback_url
  }
  nextResult.cover = nextCover
  return nextResult
}
function mergeDetailJob(prev, next) {
  if (!prev || prev.id !== next.id) return next
  const nextResult = stableResult(prev, next)
  const prevImages = new Map((prev.images || []).map((item) => [item.id, item]))
  const images = (next.images || []).map((item) => {
    const old = prevImages.get(item.id)
    if (sameMedia(old, item) && old?.playback_url && !item.playback_url) {
      return { ...item, playback_url: old.playback_url }
    }
    return item
  })
  return { ...next, result: nextResult, images }
}
async function openDetail(job) {
  detailJob.value = job
  detailPlaybackUrl.value = job?.result?.playback_url || ''
  try {
    const full = await videoApi.getJob(job.id)
    if (detailJob.value?.id !== job.id) return
    const merged = mergeDetailJob(job, full)
    detailJob.value = merged
    detailPlaybackUrl.value = merged.result?.playback_url || detailPlaybackUrl.value
    if (!isTalking(merged)) return
    if (merged.portrait?.id) rememberTalkingThumb(merged.portrait.id)
    for (const item of merged.case_images || []) rememberTalkingThumb(item.id)
  } catch (error) {
    message.error(error?.message || '详情加载失败')
  }
}
const points = ref({})
const quote = ref({})
const quotedPoints = computed(() => {
  const duration = (catalog.options.duration || []).find((item) => item.value === form.duration)
  const clarity = (catalog.options.clarity || []).find((item) => item.value === form.clarity)
  const model = catalog.models.find((item) => item.id === form.model_id) || catalog.models[0]
  const rate = Number(model?.point_rates?.[clarity?.value])
  if (!duration || !clarity || !Number.isFinite(rate)) return quote.value.points
  const audio = form.with_audio ? Number(catalog.audio_points || 0) : 0
  const cover = form.with_cover ? Number(catalog.cover_points || quote.value.cover_points || 0) : 0
  return Math.round((rate * Number(duration.value) + audio + cover) * 100) / 100
})
const status = ref('all')
const route = useRoute()
const router = useRouter()
const mode = ref(route.query.mode === 'talking' ? 'talking' : 'production')
const recordKind = ref('all')
const talkingThumbs = ref({})
const submitting = ref(false)
const errorText = ref('')
const coverRetryingId = ref('')
const playingCardId = ref('')
const jobsHasMore = ref(false)
const jobsLoadingMore = ref(false)
const jobsPage = ref(1)
const visualTab = ref('camera')
let coverPollTimer = null
const isCoverReady = (job) =>
  Boolean(job?.result?.cover?.status === 'succeeded' && job?.result?.cover?.playback_url)
const cardPoster = (job) =>
  job?.poster_url || (isCoverReady(job) ? job.result.cover.playback_url : '')
function detailTagText(job) {
  const names = (job?.tags || []).map((item) => item.name).filter(Boolean)
  if (job?.combo_name) return [`【${job.combo_name}】`, ...names].join('、')
  return names.join('、')
}
const isCoverBusy = (job) => ['queued', 'running', 'saving'].includes(job?.result?.cover?.status)
const canRetryCover = (job) => {
  if (!job?.result?.cover || isCoverBusy(job)) return false
  return ['failed', 'succeeded'].includes(job.result.cover.status)
}
const fileInput = ref(null)
const previewId = ref('')
const previewUrl = ref('')
const previewEl = ref(null)
const uploadCategoryId = ref('')
const inserted = new Map()
const previews = new Map()
let timer = null

const filters = [
  { value: 'all', label: '全部' },
  { value: 'queued', label: '排队' },
  { value: 'running', label: '进行中' },
  { value: 'succeeded', label: '已完成' },
  { value: 'failed', label: '失败' }
]
const visualGroups = computed(() =>
  (catalog.tag_groups || []).filter((item) => item.code !== 'audio')
)
const tagCombos = computed(() => catalog.tag_combos || [])
const subtitleSwitchEnabled = computed(() => catalog.subtitle_switch_enabled === true)
const recognizing = ref(false)
const subtitleImages = computed(() => selectedImages.value.filter((item) => item.id))
const subtitleSegmentLimit = computed(() => {
  const seconds = Number(form.duration)
  const count = Math.max(1, subtitleImages.value.length)
  if (!Number.isFinite(seconds) || seconds <= 0) return 40
  const slice = Math.max(1, Math.ceil(seconds / count))
  return Math.min(40, Math.max(4, slice * 6))
})
const subtitleStyleName = computed(() => {
  const styles = catalog.subtitle_styles || []
  const current = styles.find((item) => item.id === (catalog.subtitle_style || 'white-black'))
  return current?.name || '白字黑边'
})
function subtitleLineLength(index) {
  return String(form.subtitle_lines[index] || '').replace(/\s/g, '').length
}
watch(
  () => subtitleImages.value.map((item) => item.id).join(','),
  () => {
    const count = subtitleImages.value.length
    const next = form.subtitle_lines.slice(0, count)
    while (next.length < count) next.push('')
    form.subtitle_lines = next
  }
)
const showVisualDetail = computed(() => !tagCombos.value.length || visualDetailOpen.value)
const frameConflict = computed(() => {
  const roles = selectedImages.value
    .filter(
      (item) => !(item.id === coverImageId.value && (item.role || 'reference') === 'reference')
    )
    .map((item) => item.role || 'reference')
  return (
    roles.some((role) => role === 'first' || role === 'last') &&
    roles.some((role) => role === 'reference')
  )
})
const imagesReady = computed(() =>
  selectedImages.value.some((item) => item.id && !String(item.id).startsWith('local-'))
)
const materialHint = computed(() => {
  if (!selectedImages.value.length && form.with_cover) return '还没有参考素材，封面默认用第一张'
  if (!selectedImages.value.length) return '还没有参考素材'
  if (form.with_cover) return '封面默认用第一张，点右下角下拉可改'
  return ''
})
const detailSubtitleLines = computed(() => {
  const subtitle = detailJob.value?.subtitle
  if (!subtitle?.enabled) return []
  if (Array.isArray(subtitle.lines) && subtitle.lines.length) return subtitle.lines
  return subtitle.text ? [subtitle.text] : []
})
const submitBlocker = computed(() => {
  if (recognizing.value) return '字幕识别中，请稍候'
  if (selectedImages.value.some((item) => String(item.id).startsWith('local-')))
    return '图片还在上传，请稍候'
  if (!imagesReady.value) return '请先选择参考图'
  if (!String(form.prompt || '').trim()) return '请填写画面描述'
  if (!form.duration || !form.aspect || !form.clarity) return '请选择时长、画幅和清晰度'
  if (
    form.with_cover &&
    (!String(form.cover_title || '').trim() || !String(form.cover_subtitle || '').trim())
  ) {
    return '请填写封面标题和副标题'
  }
  if (form.with_cover && catalog.cover_backend_ready === false) {
    return '请先在「视频配置」填写备用封面模型，或到「封面生成」页配置 image2 中转站'
  }
  if (frameConflict.value) return '首帧、尾帧不能和参考图一起用'
  if (!audioReady.value) return '请选择一首曲目，或改用 AI 自动生成'
  return ''
})
const maxVisibleAudios = 3
const visibleAudios = computed(() => {
  const list = catalog.audios || []
  const capped = list.slice(0, maxVisibleAudios)
  const selectedId = form.audio_id
  if (!selectedId || capped.some((item) => item.id === selectedId)) return capped
  const selected = list.find((item) => item.id === selectedId)
  if (!selected) return capped
  return [...capped.slice(0, Math.max(0, maxVisibleAudios - 1)), selected]
})
const audioReady = computed(() => {
  if (!form.with_audio) return true
  if (form.audio_mode === 'auto') return true
  return form.audio_mode === 'library' && Boolean(form.audio_id)
})
const dragIndex = ref(-1)

function materialLabel(item) {
  return item?.name || item?.file_name || item?.display_name || '未命名'
}
function cardHeadline(job) {
  return [
    formatRelative(job.created_at),
    job.creation_mode || (isTalking(job) ? '口播视频' : '自由创作'),
    job.creator_store,
    job.creator_name,
    job.creator_role
  ]
    .filter(Boolean)
    .join('·')
}
function isTalking(job) {
  return job?.kind === 'talking'
}
function cardCopy(job) {
  if (isTalking(job)) return job.script || job.narration || '口播'
  return job.prompt
}
function talkingThumb(id) {
  return talkingThumbs.value[id] || ''
}
async function rememberTalkingThumb(id) {
  if (!id || talkingThumbs.value[id]) return
  try {
    const response = await materialLibraryApi.getItemThumbnail(id)
    const blob = response instanceof Blob ? response : await response.blob()
    talkingThumbs.value = { ...talkingThumbs.value, [id]: URL.createObjectURL(blob) }
  } catch {
    talkingThumbs.value = { ...talkingThumbs.value, [id]: '' }
  }
}
function pixelSize(job) {
  const short =
    { '480P': 480, '720P': 720, '1080P': 1080, '1440P': 1440 }[job.options?.clarity] || 720
  const [width, height] = String(job.options?.aspect || '9:16')
    .split(':')
    .map(Number)
  if (!width || !height) return '-'
  return height >= width
    ? `${short}*${Math.round((short * height) / width)}px`
    : `${Math.round((short * width) / height)}*${short}px`
}
function formatTime(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value || '-'
  const pad = (item) => String(item).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
function elapsedText(job) {
  const start = Date.parse(job.created_at)
  const end = Date.parse(job.updated_at)
  if (!start || !end || end < start) return '-'
  const seconds = Math.round((end - start) / 1000)
  const minutes = Math.floor(seconds / 60)
  return minutes > 0 ? `${minutes}分${seconds % 60}秒` : `${seconds}秒`
}
function modelName(job) {
  return catalog.models.find((item) => item.id === job.model_id)?.name || '万相'
}
async function previewAudio(item) {
  if (!item.preview_url) return
  if (previewId.value === item.id) {
    previewEl.value?.pause()
    previewId.value = ''
    return
  }
  previewUrl.value = item.preview_url
  previewId.value = item.id
  await nextTick()
  try {
    await previewEl.value?.play()
  } catch {
    previewId.value = ''
    message.error('试听失败')
  }
}
function downloadVideo(job) {
  const url = job.result?.playback_url
  if (!url) return
  const link = document.createElement('a')
  link.href = url
  link.download = `${job.id}.mp4`
  link.target = '_blank'
  link.rel = 'noopener'
  link.click()
}
function statusText(value) {
  return (
    {
      queued: '排队中',
      running: '创作中',
      succeeded: '已完成',
      failed: '失败',
      cancelled: '已取消'
    }[value] || value
  )
}
function clarityNote(value) {
  return (
    { '480P': '流畅', '720P': '高清', '1080P': '超清', '1440P': '超高清' }[value] || '点选清晰度'
  )
}
function aspectNote(value) {
  return (
    {
      '9:16': '竖屏短视频',
      '16:9': '详情横屏',
      '1:1': '详情横屏',
      '3:4': '种草竖版',
      '4:3': '横版'
    }[value] || ''
  )
}
function aspectStyle(value) {
  const [width, height] = String(value).split(':').map(Number)
  if (!width || !height) return {}
  const longSide = 14
  return width >= height
    ? {
        width: `${longSide}px`,
        height: `${Math.max(8, Math.round((longSide * height) / width))}px`
      }
    : {
        width: `${Math.max(8, Math.round((longSide * width) / height))}px`,
        height: `${longSide}px`
      }
}
function visualTagsById() {
  const map = new Map()
  for (const group of visualGroups.value) {
    for (const tag of group.tags || []) map.set(tag.id, tag)
  }
  return map
}
function tagComboSelected(combo) {
  const ids = combo.tag_ids || []
  const visualIds = visualTagsById()
  const selected = form.tag_ids.filter((id) => visualIds.has(id))
  return (
    ids.length > 0 && selected.length === ids.length && ids.every((id) => selected.includes(id))
  )
}
function replaceVisualTags(tags) {
  const visualIds = [...visualTagsById().keys()]
  form.tag_ids = form.tag_ids.filter((id) => !visualIds.includes(id))
  for (const id of visualIds) {
    const sentence = inserted.get(id)
    if (sentence && form.prompt.includes(sentence))
      form.prompt = form.prompt.replace(sentence, '').replace(/\n{3,}/g, '\n\n')
    inserted.delete(id)
  }
  for (const tag of tags) {
    form.tag_ids = [...form.tag_ids, tag.id]
    if (tag.prompt_text) {
      form.prompt = `${form.prompt.trim()}\n${tag.prompt_text}`.trim()
      inserted.set(tag.id, tag.prompt_text)
    }
  }
}
function applyTagCombo(combo) {
  if (tagComboSelected(combo)) {
    replaceVisualTags([])
    return
  }
  const tagsById = visualTagsById()
  const tags = (combo.tag_ids || []).map((id) => tagsById.get(id)).filter(Boolean)
  if (!tags.length) return
  replaceVisualTags(tags)
}
function toggleTag(group, tag) {
  const sameGroup = (group.tags || []).map((item) => item.id)
  const removing = form.tag_ids.includes(tag.id)
  const groups = visualGroups.value
  const index = groups.findIndex((item) => item.code === group.code)
  const laterSelected = groups
    .slice(index + 1)
    .some((item) => (item.tags || []).some((entry) => form.tag_ids.includes(entry.id)))
  form.tag_ids = form.tag_ids.filter((id) => !sameGroup.includes(id))
  if (!removing) form.tag_ids = [...form.tag_ids, tag.id]
  const next = groups[index + 1]
  if (!removing && next && !laterSelected) visualTab.value = next.code
  for (const id of sameGroup) {
    const sentence = inserted.get(id)
    if (sentence && form.prompt.includes(sentence))
      form.prompt = form.prompt.replace(sentence, '').replace(/\n{3,}/g, '\n\n')
    inserted.delete(id)
  }
  if (!removing && tag.prompt_text) {
    form.prompt = `${form.prompt.trim()}\n${tag.prompt_text}`.trim()
    inserted.set(tag.id, tag.prompt_text)
  }
}
function syncImageIds() {
  form.image_ids = selectedImages.value
    .map((item) => item.id)
    .filter((id) => id && !String(id).startsWith('local-'))
}
function applySharedCases(items) {
  selectedImages.value = (items || [])
    .filter((item) => item && item.id)
    .slice(0, maxMaterials.value)
    .map((item) => ({
      id: item.id,
      name: item.name || '图片',
      preview: item.preview || '',
      role: 'reference'
    }))
  syncImageIds()
  if (
    form.cover_image_id &&
    !selectedImages.value.some((item) => item.id === form.cover_image_id)
  ) {
    form.cover_image_id = ''
  }
}
function clearMaterials() {
  selectedImages.value.forEach((item) => {
    if (item.preview?.startsWith('blob:')) URL.revokeObjectURL(item.preview)
  })
  selectedImages.value = []
  form.image_ids = []
  form.cover_image_id = ''
}
function toggleVisualDetail() {
  visualDetailOpen.value = !visualDetailOpen.value
  promptOpen.value = visualDetailOpen.value
}
function clearPrompt() {
  clearVisualTags()
  form.prompt = ''
  promptOpen.value = true
}
function clearVisualTags() {
  for (const [id, sentence] of inserted.entries()) {
    if (sentence && form.prompt.includes(sentence)) {
      form.prompt = form.prompt
        .replace(sentence, '')
        .replace(/\n{3,}/g, '\n\n')
        .trim()
    }
    inserted.delete(id)
  }
  form.tag_ids = []
  form.combo_id = ''
}
function clearAudio() {
  form.with_audio = false
  form.audio_mode = ''
  form.audio_id = ''
  previewEl.value?.pause()
  previewId.value = ''
  previewUrl.value = ''
}
function selectAudioAuto() {
  form.audio_mode = 'auto'
  form.audio_id = ''
  previewEl.value?.pause()
  previewId.value = ''
  previewUrl.value = ''
}
function selectAudioLibrary() {
  form.audio_mode = 'library'
  const first = visibleAudios.value[0]
  if (!form.audio_id || !visibleAudios.value.some((item) => item.id === form.audio_id)) {
    form.audio_id = first ? first.id : ''
  }
  if (!visibleAudios.value.some((item) => item.id === previewId.value)) {
    previewEl.value?.pause()
    previewId.value = ''
    previewUrl.value = ''
  }
}
function selectLibraryAudio(item) {
  if (!item?.id) return
  form.audio_mode = 'library'
  form.audio_id = item.id
}
function removeImage(id) {
  const current = selectedImages.value.find((item) => item.id === id)
  if (current?.preview?.startsWith('blob:')) URL.revokeObjectURL(current.preview)
  selectedImages.value = selectedImages.value.filter((item) => item.id !== id)
  if (form.cover_image_id === id) form.cover_image_id = ''
  syncImageIds()
}
function setCoverImage(id) {
  if (String(id).startsWith('local-')) {
    message.warning('请等待图片上传完成后再设为封面')
    return
  }
  coverImageId.value = id
}
function materialBadge(item) {
  const parts = []
  if (item.role === 'first') parts.push('首帧')
  if (item.role === 'last') parts.push('尾帧')
  if (coverImageId.value === item.id) parts.push('封面')
  return parts.join('·') || '设置'
}
const detailImages = computed(() =>
  (detailJob.value?.images || []).filter((item) => item?.playback_url)
)
const pickedPreviewIndex = ref(-1)
const pickedPreviewUrl = ref('')
let pickedPreviewObjectUrl = ''
const pickedPreviewOpen = computed({
  get: () => pickedPreviewIndex.value >= 0,
  set: (open) => {
    if (!open) closePickedPreview()
  }
})
const pickedPreviewTitle = computed(() => {
  const item = selectedImages.value[pickedPreviewIndex.value]
  if (!item) return '参考图'
  return item.name || `参考图 ${pickedPreviewIndex.value + 1}`
})
function releasePickedPreviewFile() {
  if (!pickedPreviewObjectUrl) return
  URL.revokeObjectURL(pickedPreviewObjectUrl)
  pickedPreviewObjectUrl = ''
}
function closePickedPreview() {
  pickedPreviewIndex.value = -1
  pickedPreviewUrl.value = ''
  releasePickedPreviewFile()
}
async function openPickedPreview(index) {
  const item = selectedImages.value[index]
  if (!item?.preview) return
  releasePickedPreviewFile()
  pickedPreviewIndex.value = index
  pickedPreviewUrl.value = item.preview
  if (String(item.id).startsWith('local-')) return
  try {
    const response = await materialLibraryApi.getItemFile(item.id)
    const blob = response instanceof Blob ? response : await response.blob()
    if (pickedPreviewIndex.value !== index) return
    pickedPreviewObjectUrl = URL.createObjectURL(blob)
    pickedPreviewUrl.value = pickedPreviewObjectUrl
  } catch {
    pickedPreviewUrl.value = item.preview
  }
}
async function shiftPickedPreview(step) {
  const total = selectedImages.value.length
  if (!total) return
  const next = (pickedPreviewIndex.value + step + total) % total
  await openPickedPreview(next)
}
const detailImagePreviewIndex = ref(-1)
const detailImagePreviewOpen = computed({
  get: () => detailImagePreviewIndex.value >= 0,
  set: (open) => {
    if (!open) detailImagePreviewIndex.value = -1
  }
})
const detailImagePreviewItem = computed(
  () => detailImages.value[detailImagePreviewIndex.value] || null
)
const detailImagePreviewTitle = computed(() => {
  const item = detailImagePreviewItem.value
  if (!item) return '参考图'
  return `${detailImageBadge(item)}（${detailImagePreviewIndex.value + 1}/${detailImages.value.length}）`
})
function detailImageBadge(item) {
  const parts = []
  if (item.role === 'first') parts.push('首帧')
  else if (item.role === 'last') parts.push('尾帧')
  else parts.push('参考图')
  if (detailJob.value?.cover?.image_id && detailJob.value.cover.image_id === item.id) {
    parts.push('封面')
  }
  return parts.join('·')
}
function openDetailImagePreview(index) {
  detailImagePreviewIndex.value = index
}
function closeDetailImagePreview() {
  detailImagePreviewIndex.value = -1
}
function shiftDetailImagePreview(step) {
  const total = detailImages.value.length
  if (!total) return
  detailImagePreviewIndex.value = (detailImagePreviewIndex.value + step + total) % total
}
function onMaterialAction(item, key) {
  if (key === 'cover') {
    setCoverImage(item.id)
    return
  }
  selectedImages.value = selectedImages.value.map((row) => {
    if (row.id === item.id) return { ...row, role: key === 'reference' ? 'reference' : key }
    if ((key === 'first' || key === 'last') && row.role === key)
      return { ...row, role: 'reference' }
    return row
  })
}
function friendlyCoverError(raw) {
  const text = String(raw || '')
  if (text.includes('IMAGE2_NOT_CONFIGURED') || text.includes('image2 中转站尚未配置')) {
    return 'image2 中转站尚未配置，请先到「封面生成」页填写 Base URL、API Key 和模型'
  }
  if (text.includes('Qwen-Image') || text.includes('备用封面')) {
    return text
  }
  return text || '生成没有完成'
}
function showsCover(job) {
  if (!job?.cover) return Boolean(job?.result?.cover)
  return job.cover.enabled !== false
}
function coverStatusText(job) {
  const status = job?.result?.cover?.status
  if (status === 'succeeded') return isCoverReady(job) ? '封面已生成，可下载' : '封面已生成'
  if (status === 'failed')
    return `封面失败：${friendlyCoverError(job.result?.cover?.error_message)}`
  if (status === 'queued') return '封面排队中…'
  if (status === 'running' || status === 'saving') return '封面生成中…'
  return ''
}
const coverPreviewId = ref('')
const coverPreviewJob = computed(() => {
  if (!coverPreviewId.value) return null
  return (
    jobs.value.find((item) => item.id === coverPreviewId.value) ||
    (detailJob.value?.id === coverPreviewId.value ? detailJob.value : null)
  )
})
const coverPreviewOpen = computed({
  get: () => Boolean(coverPreviewId.value),
  set: (open) => {
    if (!open) coverPreviewId.value = ''
  }
})
function openCoverPreview(job) {
  if (!job?.result?.cover?.playback_url) return
  coverPreviewId.value = job.id
}
function downloadCover(job) {
  const url = job?.result?.cover?.playback_url
  if (!url) return
  const link = document.createElement('a')
  link.href = url
  link.download = `${job.id}-cover.png`
  link.target = '_blank'
  link.rel = 'noopener'
  link.click()
}
function stopCoverPoll() {
  if (coverPollTimer) {
    clearInterval(coverPollTimer)
    coverPollTimer = null
  }
}
function jobNeedsPoll(job) {
  return ['preparing', 'queued', 'running'].includes(job?.status) || isCoverBusy(job)
}
function jobsInProgress() {
  return jobs.value.some(jobNeedsPoll) || jobNeedsPoll(detailJob.value)
}
function cardFromJob(job) {
  const cover = job?.result?.cover || {}
  return {
    ...job,
    subtitle: { enabled: Boolean(job?.subtitle?.enabled) },
    result: {
      bucket_name: job?.result?.bucket_name,
      object_name: job?.result?.object_name,
      playback_url: job?.result?.playback_url,
      cover: cover.status
        ? {
            status: cover.status,
            bucket_name: cover.bucket_name,
            object_name: cover.object_name,
            playback_url: cover.playback_url,
            error_message: cover.error_message
          }
        : {}
    }
  }
}
function jobMatchesFilter(job) {
  if (recordKind.value === 'production' && isTalking(job)) return false
  if (recordKind.value === 'talking' && !isTalking(job)) return false
  if (status.value !== 'all' && job.status !== status.value) return false
  return true
}
let pollBusy = false
async function pollActiveJobs() {
  if (pollBusy) return
  const ids = jobs.value.filter(jobNeedsPoll).map((job) => job.id)
  if (detailJob.value && jobNeedsPoll(detailJob.value) && !ids.includes(detailJob.value.id)) {
    ids.push(detailJob.value.id)
  }
  if (!ids.length) {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
    return
  }
  pollBusy = true
  try {
    const updates = await Promise.all(ids.map((id) => videoApi.getJob(id).catch(() => null)))
    for (const full of updates) {
      if (!full) continue
      const index = jobs.value.findIndex((item) => item.id === full.id)
      if (index >= 0) {
        if (!jobMatchesFilter(full)) {
          jobs.value = jobs.value.filter((item) => item.id !== full.id)
        } else {
          const prev = jobs.value[index]
          const next = cardFromJob(full)
          next.result = stableResult(prev, next)
          jobs.value.splice(index, 1, next)
        }
      }
      if (detailJob.value?.id === full.id) {
        const prevObject = detailJob.value.result?.object_name
        const merged = mergeDetailJob(detailJob.value, full)
        detailJob.value = merged
        const url = merged.result?.playback_url || ''
        if (!detailPlaybackUrl.value) detailPlaybackUrl.value = url
        else if (url && full.result?.object_name && full.result.object_name !== prevObject) {
          detailPlaybackUrl.value = url
        }
      }
    }
  } finally {
    pollBusy = false
  }
  if (!jobsInProgress() && timer) {
    clearInterval(timer)
    timer = null
  }
}
function ensureListPoll() {
  if (timer || !jobsInProgress()) return
  timer = setInterval(() => {
    pollActiveJobs()
  }, 3000)
}
function startCoverPoll() {
  ensureListPoll()
}
function dropImage(index) {
  const from = dragIndex.value
  dragIndex.value = -1
  if (from < 0 || from === index) return
  const next = [...selectedImages.value]
  const [moved] = next.splice(from, 1)
  next.splice(index, 0, moved)
  selectedImages.value = next
  syncImageIds()
}
function creationPayload() {
  const imageIds = selectedImages.value
    .map((item) => item.id)
    .filter((id) => id && !String(id).startsWith('local-'))
  const withAudio = Boolean(form.with_audio)
  const audioMode = withAudio
    ? String(form.audio_mode || '')
        .trim()
        .toLowerCase()
    : ''
  const subtitleOn = subtitleSwitchEnabled.value && form.subtitle_enabled
  const subtitleLines = subtitleOn
    ? subtitleImages.value.map((_, index) => String(form.subtitle_lines[index] || '').trim())
    : []
  return {
    ...form,
    subtitle_enabled: subtitleOn,
    subtitle_lines: subtitleLines,
    subtitle_text: subtitleLines.filter(Boolean).join(' / '),
    image_ids: imageIds,
    with_audio: withAudio,
    audio_mode: withAudio ? audioMode || null : null,
    audio_id: withAudio && audioMode === 'library' ? form.audio_id || null : null,
    combo_id: tagCombos.value.find((combo) => tagComboSelected(combo))?.id || '',
    cover_image_id:
      coverImageId.value && imageIds.includes(coverImageId.value)
        ? coverImageId.value
        : imageIds[0] || '',
    image_roles: Object.fromEntries(
      selectedImages.value
        .filter((item) => item.id && !String(item.id).startsWith('local-'))
        .map((item) => [item.id, item.role || 'reference'])
    )
  }
}
async function previewOf(id) {
  if (previews.has(id)) return previews.get(id)
  try {
    const response = await materialLibraryApi.getItemThumbnail(id)
    const blob = response instanceof Blob ? response : await response.blob()
    const url = URL.createObjectURL(blob)
    previews.set(id, url)
    return url
  } catch {
    return ''
  }
}
async function rememberImage(item, role = 'reference') {
  item = { ...item, role }
  const preview = await previewOf(item.id)
  if (!selectedImages.value.some((row) => row.id === item.id)) {
    selectedImages.value = [
      ...selectedImages.value,
      { id: item.id, name: materialLabel(item), preview, role: item.role || 'reference' }
    ]
  }
  if (!form.image_ids.includes(item.id) && form.image_ids.length < maxMaterials.value)
    form.image_ids = [...form.image_ids, item.id]
}
function pickUpload() {
  fileInput.value?.click()
}
async function onUpload(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length) return
  const room = maxMaterials.value - selectedImages.value.length
  if (room <= 0) {
    message.warning(`最多选择 ${maxMaterials.value} 个参考素材`)
    return
  }
  if (!uploadCategoryId.value) await loadUploadCategory()
  if (!uploadCategoryId.value) {
    message.warning('还没有可上传的素材库目录')
    return
  }
  const chosen = files.slice(0, room)
  const locals = chosen.map((file) => ({
    id: `local-${crypto.randomUUID()}`,
    name: file.name.replace(/\.[^.]+$/, '') || file.name,
    preview: URL.createObjectURL(file),
    role: 'reference'
  }))
  selectedImages.value = [...selectedImages.value, ...locals]
  const hide = message.loading('正在上传图片', 0)
  try {
    const prepared = []
    for (const file of chosen) prepared.push(await prepareVideoUploadImage(file))
    const response = await materialLibraryApi.importImages(prepared, uploadCategoryId.value, '')
    const uploaded = response?.items || []
    if (uploaded.length !== locals.length || uploaded.some((item) => !item?.id)) {
      throw new Error('图片上传没有完成')
    }
    selectedImages.value = selectedImages.value.map((item) => {
      const index = locals.findIndex((local) => local.id === item.id)
      if (index < 0) return item
      return { ...item, id: uploaded[index].id, name: materialLabel(uploaded[index]) || item.name }
    })
    syncImageIds()
  } catch (error) {
    const localIds = new Set(locals.map((item) => item.id))
    selectedImages.value = selectedImages.value.filter((item) => !localIds.has(item.id))
    locals.forEach((item) => URL.revokeObjectURL(item.preview))
    message.error(error?.message || '图片上传失败')
  } finally {
    hide()
  }
}
function openLibrary() {
  if (selectedImages.value.length >= maxMaterials.value) {
    message.warning(`最多选择 ${maxMaterials.value} 个参考素材`)
    return
  }
  libraryOpen.value = true
}
async function onLibrarySelectBatch(items) {
  for (const item of items || []) {
    if (selectedImages.value.length >= maxMaterials.value) {
      message.warning(`最多选择 ${maxMaterials.value} 个参考素材`)
      break
    }
    await rememberImage(item)
  }
}
async function loadCatalog() {
  const data = await videoApi.catalog()
  Object.assign(catalog, data)
  form.prompt = form.prompt || data.default_prompt || ''
  form.model_id = data.models?.[0]?.id || ''
  visualTab.value = visualGroups.value[0]?.code || 'camera'
  for (const key of ['duration', 'aspect', 'clarity']) {
    const options = data.options?.[key] || []
    form[key] =
      form[key] || options.find((item) => item.is_default)?.value || options[0]?.value || ''
  }
  if (selectedImages.value.length) {
    form.duration =
      durationForImageCount(data.options?.duration || [], selectedImages.value.length) ||
      form.duration
  }
  if (!subtitleSwitchEnabled.value) form.subtitle_enabled = false
}
async function recognizeSubtitle() {
  if (subtitleImages.value.some((item) => String(item.id).startsWith('local-'))) {
    message.warning('图片还在上传，请稍后再识别')
    return false
  }
  const imageIds = subtitleImages.value.map((item) => item.id)
  if (imageIds.length < 2) {
    message.warning('从图片识别字幕至少需要两张参考图')
    return false
  }
  recognizing.value = true
  errorText.value = ''
  try {
    const data = await videoApi.recognizeSubtitle({
      image_ids: imageIds,
      cover_image_id:
        coverImageId.value && imageIds.includes(coverImageId.value)
          ? coverImageId.value
          : imageIds[0],
      image_roles: Object.fromEntries(
        selectedImages.value
          .filter((item) => item.id && !String(item.id).startsWith('local-'))
          .map((item) => [item.id, item.role || 'reference'])
      ),
      duration: form.duration
    })
    const lines = (data.lines || []).slice()
    form.subtitle_lines = subtitleImages.value.map((_, index) => lines[index] || '')
    form.subtitle_text = data.text || ''
    message.success('已按每张参考图写入字幕')
    return true
  } catch (error) {
    errorText.value = error?.message || '字幕识别失败'
    return false
  } finally {
    recognizing.value = false
  }
}
async function loadJobs({ append = false } = {}) {
  if (append) {
    if (!jobsHasMore.value || jobsLoadingMore.value) return
    jobsLoadingMore.value = true
  }
  const page = append ? jobsPage.value + 1 : 1
  try {
    const data = await videoApi.listJobs(
      status.value === 'all' ? '' : status.value,
      recordKind.value,
      page,
      20
    )
    const prevById = new Map(jobs.value.map((item) => [item.id, item]))
    const rows = (data.jobs || []).map((item) => {
      const prev = prevById.get(item.id)
      if (!prev) return item
      return { ...item, result: stableResult(prev, item) }
    })
    if (append) {
      const seen = new Set(jobs.value.map((item) => item.id))
      jobs.value = [...jobs.value, ...rows.filter((item) => !seen.has(item.id))]
    } else {
      jobs.value = rows
      playingCardId.value = ''
    }
    jobsPage.value = page
    jobsHasMore.value = Boolean(data.has_more)
  } finally {
    jobsLoadingMore.value = false
  }
  if (jobsInProgress()) ensureListPoll()
  else if (timer) {
    clearInterval(timer)
    timer = null
  }
}
function localQuoteReady() {
  const duration = (catalog.options.duration || []).find((item) => item.value === form.duration)
  const clarity = (catalog.options.clarity || []).find((item) => item.value === form.clarity)
  const model = catalog.models.find((item) => item.id === form.model_id) || catalog.models[0]
  const rate = Number(model?.point_rates?.[clarity?.value])
  return Boolean(duration && clarity && Number.isFinite(rate))
}
async function refreshPoints() {
  points.value = await videoApi.points()
}
async function refreshQuote() {
  if (!form.duration || localQuoteReady()) return
  quote.value = await videoApi.quote({
    model_id: form.model_id,
    duration: form.duration,
    aspect: form.aspect,
    clarity: form.clarity,
    with_audio: form.with_audio,
    with_cover: form.with_cover,
    count: '1'
  })
}
async function submit() {
  errorText.value = ''
  if (selectedImages.value.some((item) => String(item.id).startsWith('local-'))) {
    errorText.value = '请等待图片上传完成'
    return
  }
  if (subtitleSwitchEnabled.value && form.subtitle_enabled) {
    const subtitleLines = subtitleImages.value.map((_, index) =>
      String(form.subtitle_lines[index] || '').trim()
    )
    if (subtitleLines.some((line) => !line)) {
      errorText.value = '请为每张参考图填写字幕，或使用「从图片识别字幕」'
      return
    }
    const limit = subtitleSegmentLimit.value
    for (const line of subtitleLines) {
      const count = line.replace(/\s/g, '').length
      if (count < 2) {
        errorText.value = '每句字幕至少 2 个字'
        return
      }
      if (count > limit) {
        errorText.value = `每句字幕不能超过 ${limit} 个字`
        return
      }
    }
  }
  submitting.value = true
  try {
    await videoApi.createJobs(creationPayload())
    message.success('已进入生成队列')
    await loadJobs()
    await refreshPoints()
    if (jobs.value.some((item) => isCoverBusy(item))) startCoverPoll()
  } catch (error) {
    errorText.value = error?.message || '生成失败'
  } finally {
    submitting.value = false
  }
}
async function cancel(id) {
  await videoApi.cancelJob(id)
  await loadJobs()
  await refreshPoints()
}
async function regenerate(id) {
  const job =
    jobs.value.find((item) => item.id === id) ||
    (detailJob.value?.id === id ? detailJob.value : null)
  try {
    if (isTalking(job)) await videoApi.regenerateTalkingJob(id)
    else await videoApi.regenerateJob(id)
    message.success('已按原参数重新生成')
    await loadJobs()
    await refreshPoints()
    if (!isTalking(job) && jobs.value.some((item) => isCoverBusy(item))) startCoverPoll()
  } catch (error) {
    message.error(error?.message || '重新生成失败')
  }
}
async function regenerateCover(id) {
  coverRetryingId.value = id
  try {
    await videoApi.regenerateCover(id)
    message.success('封面已重新排队，请稍候查看进度')
    await loadJobs()
    await refreshPoints()
    startCoverPoll()
  } catch (error) {
    message.error(error?.message || '重新生成封面失败')
  } finally {
    coverRetryingId.value = ''
  }
}
async function loadUploadCategory() {
  const data = await materialLibraryApi.listCategories('image')
  const categories = (data.categories || []).filter((item) => item.can_upload !== false)
  const safe = categories.filter(
    (item) => !isEnterpriseCaseGallery(item) && !isCaseGalleryChild(item, categories)
  )
  const pick =
    safe.find((item) => item.personal_folder === 'uploads') ||
    safe.find((item) => item.name === '我的上传' || item.name === '未分类') ||
    safe.find((item) => !item.parent_id) ||
    safe[0]
  uploadCategoryId.value = pick?.id || ''
}

watch(() => [form.duration, form.clarity, form.with_audio, form.with_cover], refreshQuote)
watch(
  () => selectedImages.value.length,
  (count) => {
    const next = durationForImageCount(catalog.options.duration || [], count)
    if (next) form.duration = next
  }
)
watch(status, () => loadJobs())
watch(recordKind, () => loadJobs())
watch(mode, (value, prev) => {
  if (prev === 'talking') {
    const shared = talkingFormRef.value?.getCases?.()
    if (Array.isArray(shared)) applySharedCases(shared)
  }
  const next = value === 'talking' ? 'talking' : undefined
  if ((route.query.mode || undefined) === next) return
  const query = { ...route.query }
  if (next) query.mode = next
  else delete query.mode
  router.replace({ query })
})
watch(
  () => route.query.mode,
  (value) => {
    const next = value === 'talking' ? 'talking' : 'production'
    if (mode.value !== next) mode.value = next
  }
)
async function onTalkingCreated() {
  await loadJobs()
  await refreshPoints()
}
watch(
  () => form.with_audio,
  (enabled) => {
    if (!enabled) {
      form.audio_mode = ''
      form.audio_id = ''
      previewEl.value?.pause()
      previewId.value = ''
      previewUrl.value = ''
      return
    }
    if (!form.audio_mode) {
      form.audio_mode = 'auto'
      form.audio_id = ''
    }
  }
)

onMounted(async () => {
  await loadCatalog()
  await Promise.all([loadJobs(), refreshQuote(), refreshPoints(), loadUploadCategory()])
  ensureListPoll()
})
onUnmounted(() => {
  clearInterval(timer)
  stopCoverPoll()
  previewEl.value?.pause()
  previews.forEach((url) => URL.revokeObjectURL(url))
  releasePickedPreviewFile()
})
</script>

<style scoped lang="less">
.video-page {
  display: grid;
  grid-template-columns: minmax(380px, 480px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 16px;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  padding: 16px;
  background: var(--gray-50);
}
.video-form,
.video-records {
  min-height: 0;
  max-height: 100%;
  overflow-y: auto;
  overscroll-behavior: contain;
  background: var(--gray-0);
  border: 1px solid var(--gray-100);
  border-radius: 12px;
  padding: 16px;
}
.video-form {
  display: flex;
  flex-direction: column;
  gap: 0;
  overflow: hidden;
  padding: 16px 0 0;
}
.mode-bar {
  flex: none;
  padding: 0 16px 12px;
}
.record-filters {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
}
.status-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.status-filters button {
  border: 0;
  padding: 2px 10px;
  border-radius: 999px;
  background: transparent;
  color: var(--gray-600);
  font-size: 13px;
  line-height: 22px;
  cursor: pointer;
}
.status-filters button.on {
  background: var(--main-50);
  color: var(--main-700);
  font-weight: 600;
}
.form-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 16px;
}
h2 {
  margin: 0 16px 8px;
  color: var(--gray-1000);
  font-size: 18px;
}
label {
  color: var(--gray-700);
  font-size: 13px;
}
.field-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 0;
  border-bottom: 1px solid var(--gray-200);
}
.submit-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: none;
  margin-top: auto;
  padding: 12px 16px 16px;
  border-top: 1px solid var(--gray-200);
  background: var(--gray-0);
}
.field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.field-actions {
  display: inline-flex;
  align-items: center;
  gap: 12px;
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
.required-label .label-note {
  margin-left: 4px;
  color: var(--gray-500);
  font-size: 12px;
  font-weight: 400;
}
.material-meta {
  margin: -2px 0 0;
  color: var(--gray-600);
  font-size: 12px;
}
.material-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-start;
}
.material-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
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
.rule-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 4px 0;
  padding: 10px 0;
  color: var(--gray-700);
  font-size: 13px;
  font-weight: 600;
}
.rule-divider::before,
.rule-divider::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--gray-150);
}
.full {
  width: 100%;
}
.hint {
  margin: 0;
  color: var(--gray-600);
  font-size: 13px;
}
.subtitle-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}
.subtitle-line + .subtitle-line {
  margin-top: 8px;
}
.subtitle-input {
  position: relative;
}
.subtitle-input :deep(textarea) {
  padding-bottom: 22px;
}
.subtitle-count {
  position: absolute;
  right: 10px;
  bottom: 6px;
  color: var(--gray-500);
  font-size: 12px;
  line-height: 1;
  pointer-events: none;
}
.error {
  margin: 0;
  color: var(--color-error-700, #b42318);
}
.choices,
.details {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.aspects {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.choice,
.aspect,
.detail {
  border: 1px solid var(--gray-200);
  background: var(--gray-0);
  color: var(--gray-900);
  border-radius: 8px;
  cursor: pointer;
}
.choice {
  padding: 6px 12px;
}
.style-choice {
  font-size: 13px;
}
.aspect,
.detail {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-width: 88px;
  min-height: 88px;
  padding: 10px;
}
.aspect {
  gap: 1px;
  min-width: 0;
  min-height: 0;
  padding: 6px 4px;
}
.aspect strong {
  font-size: 13px;
  line-height: 1.2;
}
.aspect small {
  color: var(--gray-500);
  font-size: 12px;
}
.clarities {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.clarity {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1px;
  min-width: 68px;
  padding: 6px 10px;
  border: 1px solid var(--gray-200);
  border-radius: 8px;
  background: var(--gray-0);
  color: var(--gray-900);
  cursor: pointer;
}
.clarity strong {
  font-size: 13px;
  line-height: 1.3;
}
.clarity small {
  color: var(--gray-500);
  font-size: 12px;
  line-height: 1.3;
}
.clarity.on {
  border-color: var(--main-color);
  background: var(--main-50);
  color: var(--main-700);
}
.clarity.on small {
  color: var(--main-700);
}
.choice.on,
.aspect.on,
.detail.on {
  border-color: var(--main-color);
  background: var(--main-50);
  color: var(--main-700);
}
.frame {
  display: block;
  margin-bottom: 2px;
  border: 1.5px solid var(--gray-400);
  border-radius: 2px;
}
.aspect.on .frame {
  border-color: var(--main-color);
  background: var(--main-50);
}
.aspect.on small {
  color: var(--main-700);
}
.detail small {
  color: var(--gray-600);
}
.detail.on small {
  color: var(--main-700);
}
.audio-pick {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.audio-mode-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--gray-200);
  border-radius: 10px;
  background: var(--gray-0);
  text-align: left;
  cursor: pointer;
}
.audio-mode-row.on {
  border-color: var(--main-color);
  background: var(--main-50);
}
.audio-mode-radio {
  width: 16px;
  height: 16px;
  margin-top: 2px;
  border: 1.5px solid var(--gray-400);
  border-radius: 50%;
  box-sizing: border-box;
  flex: none;
}
.audio-mode-radio.on {
  border-color: var(--main-color);
  background: radial-gradient(circle at center, var(--main-color) 0 45%, transparent 48%);
}
.audio-mode-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.audio-mode-copy strong {
  color: var(--gray-1000);
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}
.audio-mode-copy small {
  color: var(--gray-600);
  font-size: 12px;
  line-height: 18px;
}
.audio-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.audio-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--gray-200);
  border-radius: 8px;
  background: var(--gray-0);
}
.audio-row.on {
  border-color: var(--main-color);
  background: var(--main-50);
}
.audio-name {
  flex: 1;
  min-width: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--gray-900);
  text-align: left;
  cursor: pointer;
}
.audio-row.on .audio-name {
  color: var(--main-700);
}
.audio-play {
  flex: none;
  padding: 2px 8px;
  border: 0;
  background: transparent;
  color: var(--main-700);
  cursor: pointer;
}
.audio-play:disabled {
  color: var(--gray-400);
  cursor: default;
}
.picked {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 3px 3px 0 0;
}
.picked-card {
  width: 88px;
  margin: 0;
  cursor: grab;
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
.picked-role {
  position: absolute;
  right: 4px;
  bottom: 4px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  max-width: calc(100% - 8px);
  height: 22px;
  padding: 0 6px;
  border: 0;
  border-radius: 6px;
  color: var(--gray-0);
  background: rgba(21, 22, 22, 0.62);
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
}
.picked-role span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.picked-role:hover {
  background: rgba(4, 106, 130, 0.88);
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
.submit-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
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
.video-records {
  --records-break-2: 900px; /* 容器窄于此值：一行 2 张 */
  --records-break-1: 560px; /* 容器窄于此值：一行 1 张 */
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  container-type: inline-size;
  container-name: video-records;
}
.record-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
@container video-records (max-width: 900px) {
  .record-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container video-records (max-width: 560px) {
  .record-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
.record-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--gray-150);
  border-radius: 10px;
  background: var(--gray-0);
  cursor: pointer;
}
.card-line {
  margin: 0;
  overflow: hidden;
  color: var(--gray-600);
  font-size: 12px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-task-code {
  margin: 0;
  overflow: hidden;
  color: var(--gray-500);
  font-size: 11px;
  line-height: 1.4;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-prompt {
  margin: 0;
  overflow: hidden;
  color: var(--gray-900);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.chips span {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--gray-50);
  color: var(--gray-700);
  font-size: 12px;
}
.card-stage,
.detail-player {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 8px;
  background: var(--gray-1000);
}
.card-stage {
  height: 180px;
  min-height: 180px;
}
.card-stage video,
.card-cover {
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: var(--gray-1000);
}
.card-play {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 0;
  border: 0;
  background: var(--gray-1000);
  cursor: pointer;
}
.card-play span {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.55);
  color: var(--gray-0);
  font-size: 13px;
}
.load-more {
  align-self: center;
}
.card-stage .stage-state {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  justify-content: center;
}
.card-stage .stage-state .card-cover {
  position: absolute;
  inset: 0;
  opacity: 0.45;
}
.cover-status {
  margin: 0;
  color: var(--gray-600);
  font-size: 12px;
}
.cover-status.ok {
  color: var(--color-success-700, #067647);
}
.cover-status.bad {
  color: var(--color-error-700, #b42318);
}
.card-actions {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
}
.card-actions :deep(.ant-btn) {
  flex: 1 1 0;
  min-width: 0;
  padding-inline: 8px;
}
.cover-overlay {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--gray-0);
  background: rgba(21, 22, 22, 0.55);
  text-align: center;
}
.cover-overlay strong {
  font-size: 13px;
}
.cover-badge {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: calc(100% - 16px);
  padding: 4px 8px;
  border-radius: 6px;
  color: var(--gray-0);
  background: rgba(21, 22, 22, 0.72);
  pointer-events: none;
}
.cover-badge strong {
  font-size: 12px;
  font-weight: 500;
}
.cover-badge .spinner {
  width: 14px;
  height: 14px;
  flex: none;
}
.download-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.download-row :deep(.ant-btn) {
  width: auto;
}
.linkish {
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--main-700);
  cursor: pointer;
}
.stage-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 16px;
  color: var(--gray-0);
  text-align: center;
}
.stage-state strong {
  font-size: 14px;
}
.stage-state p {
  margin: 0;
  color: var(--gray-300);
  font-size: 12px;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.stage-state i {
  display: block;
  height: 4px;
  margin-top: 8px;
  border-radius: 4px;
  background: var(--main-color);
  align-self: flex-start;
}
.stage-state.failed {
  color: var(--gray-900);
  background: var(--gray-0);
}
.spinner {
  width: 22px;
  height: 22px;
  border: 2px solid var(--gray-500);
  border-top-color: var(--gray-0);
  border-radius: 50%;
}
.card-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 8px;
  margin: 0;
}
.card-meta div {
  min-width: 0;
}
.card-meta dt {
  color: var(--gray-500);
  font-size: 12px;
}
.card-meta dd {
  margin: 0;
  color: var(--gray-800);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>

<style lang="less">
.video-ref-preview-modal {
  .ref-preview-body {
    display: grid;
    gap: 12px;
    justify-items: center;
  }
  .ref-preview-body img {
    display: block;
    max-width: 100%;
    max-height: min(70vh, 720px);
    object-fit: contain;
    background: var(--gray-50);
    border-radius: 8px;
  }
  .ref-preview-nav {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 12px;
    color: var(--gray-600);
    font-size: 13px;
  }
}
.video-detail-modal {
  .detail-title {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 8px 12px;
  }
  .detail-task-code {
    color: var(--gray-500);
    font-size: 12px;
    font-weight: 400;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  .ant-modal-body {
    display: flex;
    flex-direction: column;
    max-height: calc(100dvh - 160px);
    overflow: hidden;
  }
  .video-detail-layout {
    display: grid;
    grid-template-columns: minmax(280px, 0.9fr) minmax(0, 1.1fr);
    grid-template-rows: minmax(0, 1fr);
    flex: 1 1 auto;
    min-height: 0;
    height: min(560px, calc(100dvh - 220px));
    max-height: calc(100dvh - 220px);
    overflow: hidden;
    border: 1px solid var(--gray-150);
    border-radius: 8px;
  }
  .detail-player {
    position: relative;
    align-self: stretch;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    min-height: 0;
    height: 100%;
    overflow: hidden;
    background: var(--gray-1000);
  }
  .detail-player video {
    width: 100%;
    height: 100%;
    object-fit: contain;
    background: var(--gray-1000);
  }
  .detail-cover-row {
    display: flex;
    align-items: flex-start;
    gap: 12px;
  }
  .detail-cover-copy {
    min-width: 0;
    flex: 1;
  }
  .detail-cover-copy p {
    margin: 0 0 4px;
  }
  .detail-cover-shot {
    display: block;
    flex: none;
    width: 96px;
    margin: 0;
    padding: 0;
    border: 1px solid var(--gray-150);
    border-radius: 8px;
    background: var(--gray-50);
    cursor: pointer;
  }
  .detail-cover-shot img {
    display: block;
    width: 100%;
    height: auto;
    max-height: 170px;
    object-fit: cover;
    border-radius: 7px;
  }
  .detail-cover-overlay {
    position: absolute;
    inset: 0;
  }
  .detail-info {
    min-width: 0;
    min-height: 0;
    height: 100%;
    max-height: 100%;
    overflow-x: hidden;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding: 8px 18px;
    background: var(--gray-0);
  }
  .detail-info section {
    padding: 12px 0;
    border-bottom: 1px solid var(--gray-150);
  }
  .detail-info section:last-child {
    border: 0;
  }
  .detail-info strong {
    display: block;
    margin-bottom: 8px;
    color: var(--main-700);
  }
  .detail-info p {
    margin: 0;
    white-space: pre-wrap;
    line-height: 1.6;
  }
  .detail-images {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .detail-image-card {
    display: grid;
    gap: 4px;
    margin: 0;
    padding: 0;
    width: 72px;
    border: 0;
    background: transparent;
    cursor: pointer;
    text-align: center;
  }
  .detail-image-card img {
    display: block;
    width: 72px;
    height: 72px;
    border-radius: 8px;
    object-fit: cover;
    background: var(--gray-50);
  }
  .detail-image-card span {
    color: var(--gray-500);
    font-size: 11px;
    line-height: 1.3;
    word-break: break-all;
  }
  .detail-facts {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .detail-facts span {
    display: block;
    color: var(--gray-500);
    font-size: 12px;
  }
  .detail-facts b {
    font-weight: 500;
  }
  .detail-actions {
    display: flex;
    flex-shrink: 0;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 16px;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .chips span {
    padding: 1px 6px;
    border-radius: 4px;
    background: var(--gray-50);
    color: var(--gray-700);
    font-size: 12px;
  }
  @media (max-width: 700px) {
    .video-detail-layout {
      display: block;
      height: auto;
      max-height: calc(100dvh - 220px);
      overflow: auto;
    }
    .detail-player {
      height: 360px;
      max-height: 360px;
    }
    .detail-info {
      height: auto;
      max-height: none;
      overflow: visible;
    }
  }
}
</style>
