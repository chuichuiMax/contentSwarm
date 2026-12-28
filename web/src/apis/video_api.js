import { apiDelete, apiGet, apiPost, apiPut, apiRequest } from './base'

export const videoApi = {
  catalog: () => apiGet('/api/video/catalog'),
  config: () => apiGet('/api/video/config'),
  updateSettings: (data) => apiPut('/api/video/config/settings', data),
  saveModel: (data, id) =>
    id ? apiPut(`/api/video/config/models/${id}`, data) : apiPost('/api/video/config/models', data),
  saveTag: (data, id) =>
    id ? apiPut(`/api/video/config/tags/${id}`, data) : apiPost('/api/video/config/tags', data),
  saveTagCombo: (data, id) =>
    id
      ? apiPut(`/api/video/config/tag-combos/${id}`, data)
      : apiPost('/api/video/config/tag-combos', data),
  deleteTagCombo: (id) => apiDelete(`/api/video/config/tag-combos/${id}`),
  saveOption: (data, id) =>
    id
      ? apiPut(`/api/video/config/options/${id}`, data)
      : apiPost('/api/video/config/options', data),
  listTalkingPrompts: () => apiGet('/api/video/config/talking-prompts'),
  saveTalkingPrompt: (data, id) =>
    id
      ? apiPut(`/api/video/config/talking-prompts/${id}`, data)
      : apiPost('/api/video/config/talking-prompts', data),
  deleteTalkingPrompt: (id) => apiDelete(`/api/video/config/talking-prompts/${id}`),
  uploadTalkingPromptExample: (id, formData) =>
    apiRequest(`/api/video/config/talking-prompts/${id}/example`, {
      method: 'POST',
      body: formData
    }),
  uploadAudio: (formData) =>
    apiRequest('/api/video/config/audios', { method: 'POST', body: formData }),
  updateAudio: (id, data) => apiPut(`/api/video/config/audios/${id}`, data),
  quote: (data) => apiPost('/api/video/quote', data),
  recognizeSubtitle: (data) => apiPost('/api/video/subtitles/recognize', data),
  talkingVoices: () => apiGet('/api/video/talking/voices'),
  uploadTalkingVoice: (formData) =>
    apiRequest('/api/video/talking/voices', { method: 'POST', body: formData }),
  deleteTalkingVoice: (id) => apiDelete(`/api/video/talking/voices/${id}`),
  talkingNarration: (data) => apiPost('/api/video/talking/narration', data),
  talkingScript: (data) => apiPost('/api/video/talking/script', data),
  createTalkingJob: (data) => apiPost('/api/video/talking/jobs', data),
  listTalkingJobs: (status) =>
    apiGet(`/api/video/talking/jobs${status ? `?status=${status}` : ''}`),
  regenerateTalkingJob: (id) => apiPost(`/api/video/talking/jobs/${id}/regenerate`),
  createJobs: (data) => apiPost('/api/video/jobs', data),
  listJobs: (status, kind = 'production', page = 1, pageSize = 20) => {
    const params = new URLSearchParams()
    if (status) params.set('status', status)
    if (kind) params.set('kind', kind)
    params.set('page', String(page))
    params.set('page_size', String(pageSize))
    return apiGet(`/api/video/jobs?${params.toString()}`)
  },
  getJob: (id) => apiGet(`/api/video/jobs/${encodeURIComponent(id)}`),
  cancelJob: (id) => apiPost(`/api/video/jobs/${id}/cancel`),
  regenerateJob: (id) => apiPost(`/api/video/jobs/${id}/regenerate`),
  regenerateCover: (id) => apiPost(`/api/video/jobs/${id}/cover/regenerate`),
  points: () => apiGet('/api/video/points'),
  adjustPoints: (data) => apiPost('/api/video/points/adjust', data)
}
