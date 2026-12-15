<script setup>
import { onUnmounted, watch } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  src: { type: String, default: '' },
  alt: { type: String, default: '' }
})

const emit = defineEmits(['update:open'])

function close() {
  emit('update:open', false)
}

function onKeydown(event) {
  if (event.key === 'Escape') close()
}

watch(
  () => props.open,
  (visible) => {
    if (visible) window.addEventListener('keydown', onKeydown)
    else window.removeEventListener('keydown', onKeydown)
  }
)

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open && src"
      class="image-tap-preview"
      role="dialog"
      aria-modal="true"
      @click="close"
    >
      <img :src="src" :alt="alt || '预览图'" @click.stop />
      <p class="hint">点击任意处关闭</p>
    </div>
  </Teleport>
</template>

<style scoped lang="less">
.image-tap-preview {
  position: fixed;
  inset: 0;
  z-index: 2000;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  padding: 24px 16px 32px;
  background: rgb(0 0 0 / 88%);
  cursor: zoom-out;

  img {
    max-width: min(100%, 920px);
    max-height: min(72vh, 720px);
    width: auto;
    height: auto;
    object-fit: contain;
    border-radius: 4px;
    background: #fff;
    cursor: default;
  }

  .hint {
    margin: 0;
    padding: 8px 18px;
    border-radius: 999px;
    background: rgb(255 255 255 / 14%);
    color: rgb(255 255 255 / 92%);
    font-size: 14px;
    line-height: 1.4;
    user-select: none;
  }
}
</style>