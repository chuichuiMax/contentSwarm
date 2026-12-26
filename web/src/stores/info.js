import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import { brandApi } from '@/apis/system_api'
import { setEstateOssPublicBaseUrl } from '@/utils/estatePublicImage'

export const useInfoStore = defineStore('info', () => {
  // 状态
  const infoConfig = ref({})
  const isLoading = ref(false)
  const isLoaded = ref(false)
  const debugMode = ref(false)

  // 计算属性 - 组织信息
  const organization = computed(
    () =>
      infoConfig.value.organization || {
        name: '',
        logo: '',
        avatar: ''
      }
  )

  // 计算属性 - 品牌信息
  const branding = computed(
    () =>
      infoConfig.value.branding || {
        name: '',
        title: '',
        subtitle: '',
        subtitles: []
      }
  )

  // 计算属性 - 页脚信息
  const footer = computed(() => ({
    copyright: '',
    user_agreement_url: '',
    privacy_policy_url: '',
    ...(infoConfig.value.footer || {})
  }))

  // 计算属性 - 聊天示例问题
  const chatSampleQuestions = computed(() => {
    const questions = infoConfig.value.chat?.sample_questions
    return Array.isArray(questions) ? questions.filter((q) => typeof q === 'string' && q.trim()) : []
  })

  const showDocsCenter = computed(() => !infoConfig.value.ui?.hide_docs_center)

  const kbMenuLabel = computed(() => {
    const customLabel = infoConfig.value.knowledge?.menu_label?.trim()
    if (customLabel) return customLabel
    const prefix = infoConfig.value.knowledge?.name_prefix?.trim()
    return prefix ? `${prefix}知识库` : '知识库'
  })

  // 动作方法
  function setInfoConfig(newConfig) {
    infoConfig.value = newConfig
    isLoaded.value = true
  }

  function toggleDebugMode() {
    debugMode.value = !debugMode.value
  }

  async function loadInfoConfig(force = false) {
    // 如果已经加载过且不强制刷新，则不重新加载
    if (isLoaded.value && !force) {
      return infoConfig.value
    }

    try {
      isLoading.value = true
      const response = await brandApi.getInfoConfig()

      if (response.success && response.data) {
        setInfoConfig(response.data)
        const ossBase = response.data?.storage?.oss_public_base_url
        if (ossBase) setEstateOssPublicBaseUrl(ossBase)
        console.debug('信息配置加载成功:', response.data)
        return response.data
      } else {
        console.warn('信息配置加载失败，使用默认配置')
        return null
      }
    } catch (error) {
      console.error('加载信息配置时发生错误:', error)
      return null
    } finally {
      isLoading.value = false
    }
  }

  return {
    // 状态
    infoConfig,
    isLoading,
    isLoaded,
    debugMode,

    // 计算属性
    organization,
    branding,
    footer,
    chatSampleQuestions,
    showDocsCenter,
    kbMenuLabel,

    // 方法
    toggleDebugMode,
    loadInfoConfig
  }
})
