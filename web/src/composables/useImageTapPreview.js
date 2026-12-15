import { ref } from 'vue'

export function useImageTapPreview() {
  const previewOpen = ref(false)
  const previewSrc = ref('')
  const previewAlt = ref('')

  function openImagePreview(src, alt = '') {
    if (!src) return
    previewSrc.value = src
    previewAlt.value = alt
    previewOpen.value = true
  }

  function closeImagePreview() {
    previewOpen.value = false
  }

  return {
    previewOpen,
    previewSrc,
    previewAlt,
    openImagePreview,
    closeImagePreview
  }
}