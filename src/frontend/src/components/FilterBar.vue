<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '@/components/AppIcon.vue'

export interface FilterChip {
  key: string
  label: string
}

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    searchLabel?: string
    chips?: FilterChip[]
    popoverWidth?: number
  }>(),
  {
    placeholder: '搜索…',
    searchLabel: '按关键词筛选',
    chips: () => [],
    popoverWidth: 280,
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: string): void
  (event: 'search'): void
  (event: 'reset'): void
  (event: 'clear-chip', key: string): void
}>()

const popoverOpen = ref(false)
const hasAnyFilter = computed(() => Boolean(props.modelValue.trim()) || props.chips.length > 0)

function onInput(value: string): void {
  emit('update:modelValue', value)
}

function apply(): void {
  popoverOpen.value = false
  emit('search')
}

function reset(): void {
  popoverOpen.value = false
  emit('reset')
}
</script>

<template>
  <div class="filter-bar">
    <div class="filter-bar__row">
      <slot name="leading" />

      <el-input
        :model-value="modelValue"
        class="filter-bar__query"
        :placeholder="placeholder"
        clearable
        :aria-label="searchLabel"
        @update:model-value="onInput"
        @keyup.enter="apply"
        @clear="apply"
      >
        <template #prefix>
          <AppIcon name="search" :size="14" class="filter-bar__prefix" />
        </template>
      </el-input>

      <el-popover
        v-if="$slots.fields"
        v-model:visible="popoverOpen"
        placement="bottom-end"
        :width="popoverWidth"
        trigger="click"
      >
        <template #reference>
          <el-button class="filter-bar__trigger" :class="{ 'is-active': chips.length > 0 }">
            <AppIcon name="filter" :size="14" />
            <span>筛选</span>
            <span v-if="chips.length" class="filter-bar__badge">{{ chips.length }}</span>
          </el-button>
        </template>

        <div class="filter-bar__panel">
          <slot name="fields" :apply="apply" />
          <div class="filter-bar__foot">
            <el-button text size="small" @click="reset">清空</el-button>
            <el-button type="primary" size="small" @click="apply">应用</el-button>
          </div>
        </div>
      </el-popover>

      <el-button
        v-if="hasAnyFilter"
        class="icon-btn"
        text
        title="重置筛选"
        aria-label="重置"
        @click="reset"
      >
        <AppIcon name="rotate" :size="14" />
        <span class="sr-only">重置</span>
      </el-button>

      <slot name="trailing" />
    </div>

    <div v-if="chips.length" class="filter-bar__chips" aria-label="已启用筛选">
      <button
        v-for="chip in chips"
        :key="chip.key"
        type="button"
        class="filter-bar__chip"
        @click="emit('clear-chip', chip.key)"
      >
        <span>{{ chip.label }}</span>
        <AppIcon name="close" :size="12" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.filter-bar {
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 8px;
}

.filter-bar__row {
  display: flex;
  width: 100%;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
}

.filter-bar__query {
  flex: 1 1 140px;
  min-width: 0;
  max-width: 300px;
}

.filter-bar__prefix {
  color: var(--lpp-text-muted);
}

.filter-bar__trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: 0 0 auto;
  height: 32px;
  padding: 0 11px;
  font-size: var(--lpp-font-xs);
}

.filter-bar__trigger.is-active {
  border-color: var(--lpp-primary);
  background: var(--lpp-primary-soft);
  color: var(--lpp-primary);
}

.filter-bar__badge {
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--lpp-primary);
  color: var(--lpp-surface);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  font-weight: 600;
  line-height: 1;
}

.filter-bar__panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.filter-bar__panel :deep(.filter-row) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.filter-bar__panel :deep(.filter-field) {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

.filter-bar__panel :deep(.el-input-number),
.filter-bar__panel :deep(.el-select) {
  width: 100%;
}

.filter-bar__foot {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--lpp-paper-line);
}

.filter-bar__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-bar__chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 8px;
  border: 1px solid var(--lpp-border);
  border-radius: 999px;
  background: var(--lpp-surface);
  color: var(--lpp-text);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.filter-bar__chip:hover {
  border-color: var(--lpp-border-strong);
  background: var(--lpp-row-hover);
}

@media (max-width: 767px) {
  .filter-bar__query {
    max-width: none;
  }
}
</style>
