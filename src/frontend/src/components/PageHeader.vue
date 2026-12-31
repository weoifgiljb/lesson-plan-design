<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'

defineProps<{
  title: string
  description?: string
}>()
</script>

<template>
  <header class="page-header">
    <div class="page-header__text">
      <div v-if="$slots.back" class="page-header__back">
        <slot name="back" />
      </div>
      <div class="page-header__title">
        <h1>{{ title }}</h1>
        <el-tooltip v-if="description" :content="description" placement="top" :show-after="120">
          <button type="button" class="tip-icon" :aria-label="description">
            <AppIcon name="info" :size="15" />
            <span class="sr-only">{{ description }}</span>
          </button>
        </el-tooltip>
      </div>
      <slot name="meta" />
    </div>
    <div v-if="$slots.actions" class="page-header__actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--lpp-space-6);
  padding-bottom: var(--lpp-space-4);
  border-bottom: 1px solid var(--lpp-border);
}

.page-header__text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}

.page-header__back {
  margin-bottom: 6px;
}

.page-header__title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.page-header h1 {
  position: relative;
  display: inline-block;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-xl);
  font-weight: 600;
  letter-spacing: 0.01em;
}

.page-header h1::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -6px;
  left: 0;
  height: 1px;
  background: var(--lpp-brass);
  opacity: 0.72;
  transform-origin: left center;
  animation: ink-underline 320ms ease-out 80ms both;
}

.page-header p {
  max-width: 60ch;
  margin-top: 12px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-sm);
  line-height: 1.55;
}

.page-header__actions {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: nowrap;
  align-items: center;
  gap: var(--lpp-space-2);
}

@media (max-width: 767px) {
  .page-header {
    flex-direction: column;
    align-items: flex-start;
    gap: var(--lpp-space-3);
  }

  .page-header__actions {
    flex-wrap: wrap;
  }

  .page-header h1 {
    font-size: var(--lpp-font-lg);
  }
}
</style>
