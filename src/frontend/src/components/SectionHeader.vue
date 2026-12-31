<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'

withDefaults(
  defineProps<{
    title: string
    description?: string
    meta?: string
  }>(),
  { description: '', meta: '' },
)
</script>

<template>
  <header class="section-head">
    <div class="section-head__text">
      <div class="section-head__title">
        <h2>{{ title }}</h2>
        <el-tooltip v-if="description" :content="description" placement="top" :show-after="120">
          <button type="button" class="tip-icon" :aria-label="description">
            <AppIcon name="info" :size="14" />
          </button>
        </el-tooltip>
      </div>
    </div>
    <div class="section-head__side">
      <span v-if="meta" class="section-head__meta">{{ meta }}</span>
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.section-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--lpp-space-4);
  margin-bottom: var(--lpp-space-4);
  padding-bottom: 10px;
  border-bottom: 1px solid var(--lpp-border);
}

.section-head__text {
  min-width: 0;
}

.section-head__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.section-head h2 {
  font-size: var(--lpp-font-md);
  font-weight: 600;
}

.section-head__side {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: var(--lpp-space-3);
}

.section-head__meta {
  color: var(--lpp-text-muted);
  font-family: var(--lpp-mono);
  font-size: 12px;
  white-space: nowrap;
}

@media (max-width: 767px) {
  .section-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }
}
</style>
