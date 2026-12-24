import { apiDelete, apiGet, apiPatch, apiPost } from './base'

export const projectStageApi = {
  listProjectStages: () => apiGet('/api/content-project-stages'),
  createProjectStage: (payload) => apiPost('/api/content-project-stages', payload),
  updateProjectStage: (itemId, payload) =>
    apiPatch(`/api/content-project-stages/${itemId}`, payload),
  deleteProjectStage: (itemId) => apiDelete(`/api/content-project-stages/${itemId}`)
}
