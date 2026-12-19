import { apiDelete, apiGet, apiPost } from './base'

export const encyclopediaApi = {
  listFiles: () => apiGet('/api/encyclopedia/files'),
  createGallery: (name, description) => apiPost('/api/encyclopedia/galleries', { name, description }),
  uploadGalleryImages: (itemId, files) => {
    const formData = new FormData()
    files.forEach((file) => formData.append('files', file))
    return apiPost(`/api/encyclopedia/files/${itemId}/images`, formData)
  },
  addGalleryLink: (itemId, { url, name }) =>
    apiPost(`/api/encyclopedia/files/${encodeURIComponent(itemId)}/links`, { url, name: name || '' }),
  saveFile: (file, name, fileType) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('name', name)
    formData.append('file_type', fileType)
    return apiPost('/api/encyclopedia/files', formData)
  },
  deleteFile: (itemId) => apiDelete(`/api/encyclopedia/files/${itemId}`),
  deleteGalleryImage: (itemId, url) =>
    apiDelete(`/api/encyclopedia/files/${encodeURIComponent(itemId)}/images?url=${encodeURIComponent(url)}`),
  createShare: (payload) => apiPost('/api/encyclopedia/shares', payload),
  getShare: (shareId) => apiGet(`/api/encyclopedia/shares/${shareId}`, {}, false)
}
