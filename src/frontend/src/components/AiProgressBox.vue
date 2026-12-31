<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

export interface AiStage {
  at: number
  label: string
}

const props = defineProps<{
  active: boolean
  title: string
  stages: AiStage[]
  elapsed: number
}>()

const currentStageIndex = computed(() => {
  let idx = 0
  for (let i = 0; i < props.stages.length; i += 1) {
    if (props.elapsed >= props.stages[i].at) idx = i
  }
  return idx
})

const progressPercent = computed(() => {
  if (!props.active) return 0
  return Math.min(94, Math.round(12 + props.elapsed * 2.1))
})

const alive = ref(true)
watch(
  () => props.active,
  () => {
    alive.value = props.active
  },
)
onBeforeUnmount(() => {
  alive.value = false
})
</script>

<template>
  <div v-if="active" class="ai-progress-box">
    <div class="ai-progress-head">
      <span>{{ title }}</span>
      <span class="ai-elapsed">已耗时 {{ elapsed }}s</span>
    </div>
    <el-progress :percentage="progressPercent" :stroke-width="8" :show-text="false" striped striped-flow />
    <ul class="ai-stage-list">
      <li
        v-for="(stage, idx) in stages"
        :key="stage.label"
        :class="{ 'is-done': idx < currentStageIndex, 'is-active': idx === currentStageIndex }"
      >
        {{ idx < currentStageIndex ? '✓' : idx === currentStageIndex ? '●' : '○' }} {{ stage.label }}
      </li>
    </ul>
  </div>
</template>

<style scoped>
.ai-progress-box {
  margin-top: 8px;
  padding: 12px 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.ai-progress-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  color: var(--lpp-text);
}

.ai-elapsed {
  font-family: var(--lpp-font-numeric);
  font-variant-numeric: tabular-nums;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-accent-ink);
}

.ai-stage-list {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

.ai-stage-list .is-done {
  color: var(--lpp-success);
}

.ai-stage-list .is-active {
  color: var(--lpp-text);
  font-weight: 600;
}
</style>
