import { apiDelete, apiGet, apiPost } from './base'

export const encyclopediaApi = {
  listFiles: () => apiGet('/api/encyclopedia/files'),
  createGallery: (name, description) => apiPost('/api/encyclopedia/galleries', { name, description }),
  uploadGalleryImages: (itemId, files) => {
    const formData = new FormData()
    files.forEach((file) => formData.append('files', file))
    return apiPost(`/api/encyclopedia/files/${itemId}/images`, formData)
  },
  saveFile: (file, name, fileType) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('name', name)
    formData.append('file_type', fileType)
    return apiPost('/api/encyclopedia/files', formData)
  },
  deleteFile: (itemId) => apiDelete(`/api/encyclopedia/files/${itemId}`),
  createShare: (payload) => apiPost('/api/encyclopedia/shares', payload),
  getShare: (shareId) => apiGet(`/api/encyclopedia/shares/${shareId}`, {}, false)
}
