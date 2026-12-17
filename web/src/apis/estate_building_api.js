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
  listUnitGalleryImages: (folderId) =>
    apiGet(
      `/api/estate-buildings/admin-platform/unit-gallery-images?folderId=${encodeURIComponent(folderId)}`
    ),
  listUnitGalleryLinks: (folderId) =>
    apiGet(
      `/api/estate-buildings/admin-platform/unit-gallery-links?folderId=${encodeURIComponent(folderId)}`
    ),
  listUnitGalleries: (buildingId, params) =>
    apiGet(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/unit-galleries${encodeQuery(params)}`
    ),
  listBuildings: (params) => apiGet(`/api/estate-buildings${encodeQuery(params)}`),
  listBuildingProjects: (buildingId, params) =>
    apiGet(`/api/estate-buildings/${buildingId}/projects${encodeQuery(params)}`),
  getDesignerInfo: (params) => apiGet(`/api/estate-buildings/designer-info${encodeQuery(params)}`),
  createBuilding: (payload) => apiPost('/api/estate-buildings', payload),
  deleteBuilding: (itemId) => apiDelete(`/api/estate-buildings/${itemId}`),
  uploadPlanFile: (file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost('/api/estate-buildings/admin-platform/plan-files', form)
  },
  uploadUnitGalleryMedia: (file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost('/api/estate-buildings/admin-platform/unit-gallery-media/upload', form)
  }
}
