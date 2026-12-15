<script setup>
import { Share2 } from 'lucide-vue-next'

defineProps({
  title: { type: String, default: '' }
})

const emit = defineEmits(['share'])
</script>

<template>
  <div class="modal-title-share">
    <span class="modal-title-text">{{ title }}</span>
    <button type="button" class="modal-share-btn" aria-label="分享" @click.stop="emit('share')">
      <Share2 :size="18" />
      <span>分享</span>
    </button>
  </div>
</template>

<style scoped lang="less">
.modal-title-share {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-right: 28px;
}

.modal-title-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.modal-share-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--main-600);
  font-size: 13px;
  cursor: pointer;

  &:hover {
    background: var(--gray-50);
  }
}
</style>