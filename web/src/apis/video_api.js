import { apiGet, apiPost, apiPut, apiRequest } from './base'

export const videoApi = {
  catalog: () => apiGet('/api/video/catalog'),
  config: () => apiGet('/api/video/config'),
  updateSettings: (data) => apiPut('/api/video/config/settings', data),
  saveModel: (data, id) => (id ? apiPut(`/api/video/config/models/${id}`, data) : apiPost('/api/video/config/models', data)),
  saveTag: (data, id) => (id ? apiPut(`/api/video/config/tags/${id}`, data) : apiPost('/api/video/config/tags', data)),
  saveOption: (data, id) => (id ? apiPut(`/api/video/config/options/${id}`, data) : apiPost('/api/video/config/options', data)),
  uploadAudio: (formData) => apiRequest('/api/video/config/audios', { method: 'POST', body: formData }),
  updateAudio: (id, data) => apiPut(`/api/video/config/audios/${id}`, data),
  quote: (data) => apiPost('/api/video/quote', data),
  createJobs: (data) => apiPost('/api/video/jobs', data),
  listJobs: (status) => apiGet(`/api/video/jobs${status ? `?status=${status}` : ''}`),
  cancelJob: (id) => apiPost(`/api/video/jobs/${id}/cancel`),
  regenerateJob: (id) => apiPost(`/api/video/jobs/${id}/regenerate`),
  regenerateCover: (id) => apiPost(`/api/video/jobs/${id}/cover/regenerate`),
  points: () => apiGet('/api/video/points'),
  adjustPoints: (data) => apiPost('/api/video/points/adjust', data)
}
