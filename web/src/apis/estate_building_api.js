import { apiDelete, apiGet, apiPost } from './base'

const encodeQuery = (params = {}) => {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value) !== '') query.set(key, String(value))
  })
  const text = query.toString()
  return text ? `?${text}` : ''
}

export const estateBuildingApi = {
  listBuildings: (params) => apiGet(`/api/estate-buildings${encodeQuery(params)}`),
  listBuildingProjects: (buildingId, params) =>
    apiGet(`/api/estate-buildings/${buildingId}/projects${encodeQuery(params)}`),
  getDesignerInfo: (params) => apiGet(`/api/estate-buildings/designer-info${encodeQuery(params)}`),
  getDesignerInfoPublic: (params) =>
    apiGet(`/api/estate-buildings/public/designer-info${encodeQuery(params)}`, {}, false),
  getPmQualificationPublic: (employeeId) =>
    apiGet(
      `/api/estate-buildings/public/pm-qualification/${encodeURIComponent(employeeId)}`,
      {},
      false
    ),
  createBuilding: (payload) => apiPost('/api/estate-buildings', payload),
  deleteBuilding: (itemId) => apiDelete(`/api/estate-buildings/${itemId}`),
  uploadPlanFile: (file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost('/api/estate-buildings/admin-platform/plan-files', form)
  }
}
