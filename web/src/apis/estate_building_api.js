import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from './base'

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
  updateUnitGalleryLink: (linkId, payload) =>
    apiPut(
      `/api/estate-buildings/admin-platform/unit-gallery-links/${encodeURIComponent(linkId)}`,
      payload
    ),
  listUnitGalleries: (buildingId, params) =>
    apiGet(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/unit-galleries${encodeQuery(params)}`
    ),
  listBuildings: (params) => apiGet(`/api/estate-buildings${encodeQuery(params)}`),
  getRosterAccess: () => apiGet('/api/estate-buildings/roster-access'),
  getBuilding: (itemId) => apiGet(`/api/estate-buildings/${encodeURIComponent(itemId)}`),
  getBuildingSection: (itemId, section) =>
    apiGet(
      `/api/estate-buildings/${encodeURIComponent(itemId)}/sections/${encodeURIComponent(section)}`
    ),
  listBuildingProjects: (buildingId, params) =>
    apiGet(`/api/estate-buildings/${buildingId}/projects${encodeQuery(params)}`),
  getDesignerInfo: (params) => apiGet(`/api/estate-buildings/designer-info${encodeQuery(params)}`),
  createBuilding: (payload) => apiPost('/api/estate-buildings', payload),
  patchBuilding: (itemId, payload) =>
    apiPatch(`/api/estate-buildings/${encodeURIComponent(itemId)}`, payload),
  patchEstateManager: (itemId, estateManager) =>
    apiPatch(`/api/estate-buildings/${encodeURIComponent(itemId)}/estate-manager`, {
      estateManager
    }),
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
  },
  uploadBuildingNewsMedia: (file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost('/api/estate-buildings/admin-platform/building-news-media/upload', form)
  },
  uploadFloorPlanImage: (buildingId, file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/floor-plans/upload`,
      form
    )
  },
  putFloorPlans: (buildingId, floorPlans) =>
    apiPut(`/api/estate-buildings/${encodeURIComponent(buildingId)}/floor-plans`, {
      floorPlans
    }),
  createFloorPlan: (buildingId, plan) =>
    apiPost(`/api/estate-buildings/${encodeURIComponent(buildingId)}/floor-plans`, plan),
  patchFloorPlan: (buildingId, planId, plan) =>
    apiPatch(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/floor-plans/${encodeURIComponent(planId)}`,
      plan
    ),
  deleteFloorPlan: (buildingId, planId) =>
    apiDelete(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/floor-plans/${encodeURIComponent(planId)}`
    ),
  listAerialVideos: (buildingId) =>
    apiGet(`/api/estate-buildings/${encodeURIComponent(buildingId)}/aerial-videos`),
  uploadAerialVideo: (buildingId, file) => {
    const form = new FormData()
    form.append('file', file)
    return apiPost(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/aerial-videos/upload`,
      form
    )
  },
  createAerialVideo: (buildingId, payload) =>
    apiPost(`/api/estate-buildings/${encodeURIComponent(buildingId)}/aerial-videos`, payload),
  deleteAerialVideo: (buildingId, videoId) =>
    apiDelete(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/aerial-videos/${encodeURIComponent(videoId)}`
    ),
  recordAerialVideoDownload: (buildingId, videoId) =>
    apiPost(
      `/api/estate-buildings/${encodeURIComponent(buildingId)}/aerial-videos/${encodeURIComponent(videoId)}/download`
    )
}
