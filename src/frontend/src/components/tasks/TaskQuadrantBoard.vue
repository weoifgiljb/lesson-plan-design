<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import draggable from 'vuedraggable'

import type { TaskItem, TaskQuadrant } from '@/api/models'
import AppIcon from '@/components/AppIcon.vue'
import { formatDate, formatOverdue } from '@/utils/datetime'
import { canDraftPlan, QUADRANTS, groupTasks, taskStatusLabel } from './quadrants'

const props = withDefaults(
  defineProps<{
    tasks: TaskItem[]
    compact?: boolean
    showHeader?: boolean
    /** 只有父组件接了 @draft 才显示「生成草稿教案」，避免看板出现死入口 */
    draftable?: boolean
    /** 草稿只能由任务归属人生成：管理员/组长点他人任务后端会 403，入口先过滤 */
    currentUserId?: number
  }>(),
  { compact: false, showHeader: true, draftable: false, currentUserId: 0 },
)

const emit = defineEmits<{
  (event: 'move', payload: { taskId: number; quadrant: TaskQuadrant; position: number; boardVersion: number }): void
  (event: 'discard', task: TaskItem): void
  (event: 'download', task: TaskItem): void
  (event: 'draft', task: TaskItem): void
  (event: 'open-board'): void
}>()

const board = ref(groupTasks(props.tasks))

watch(
  () => props.tasks,
  (tasks) => {
    board.value = groupTasks(tasks)
  },
  { deep: true },
)

const totals = computed<Record<TaskQuadrant, number>>(() => ({
  urgent_important: board.value.urgent_important.length,
  important_not_urgent: board.value.important_not_urgent.length,
  urgent_not_important: board.value.urgent_not_important.length,
  not_urgent_not_important: board.value.not_urgent_not_important.length,
}))

const boardEditable = computed(() => props.tasks.some((task) => task.canEdit))

function dueText(task: TaskItem): string {
  if (!task.dueDate) return '未设置截止'
  return task.overdue ? formatOverdue(task.dueDate) : formatDate(task.dueDate)
}

function onDragEnd(event: { item: HTMLElement; to: HTMLElement; newIndex: number }, quadrant: TaskQuadrant): void {
  const taskId = Number(event.item.dataset.taskId)
  if (!Number.isFinite(taskId)) return
  const task = props.tasks.find((item) => item.taskId === taskId)
  if (!task?.canEdit) return
  const target = (event.to.dataset.quadrant as TaskQuadrant | undefined) ?? quadrant
  emit('move', {
    taskId,
    quadrant: target,
    position: Math.max(0, event.newIndex),
    boardVersion: task.boardVersion,
  })
}

function moveTo(task: TaskItem, quadrant: TaskQuadrant): void {
  if (!task.canEdit || task.quadrant === quadrant) return
  emit('move', {
    taskId: task.taskId,
    quadrant,
    position: 0,
    boardVersion: task.boardVersion,
  })
}

function canDraft(task: TaskItem): boolean {
  // 草稿后端只允许任务归属人代建：管理员/组长对他人的任务会 403，入口先过滤
  return props.draftable && canDraftPlan(task, props.currentUserId)
}

function onCommand(task: TaskItem, command: string): void {
  if (command === 'discard') {
    discard(task)
    return
  }
  if (command === 'download') {
    emit('download', task)
    return
  }
  if (command === 'draft') {
    // 纵深防御：命令可能由别处/键盘触发，规则仍走 canDraftPlan（归属+可编辑+未废弃）
    if (canDraft(task)) emit('draft', task)
    return
  }
  // 只有登记过的象限才移动任务，避免新菜单项漏登记时发出非法看板请求
  const target = QUADRANTS.find((option) => option.key === command)
  if (!target) return
  moveTo(task, target.key)
}

function discard(task: TaskItem): void {
  if (task.canEdit) emit('discard', task)
}
</script>

<template>
  <section
    class="quadrant-board"
    :class="{ 'quadrant-board--compact': compact, 'quadrant-board--headless': !showHeader }"
    aria-label="任务四象限看板"
  >
    <header v-if="showHeader" class="board-head">
      <div>
        <h3>任务四象限</h3>
        <p>先看重要与紧急，再决定今天先动哪一件。</p>
      </div>
      <button v-if="compact" type="button" class="board-link" @click="emit('open-board')">
        打开任务看板
      </button>
    </header>

    <div class="quadrant-sheet">
      <section
        v-for="quadrant in QUADRANTS"
        :key="quadrant.key"
        class="quadrant"
        :class="`quadrant--${quadrant.tone}`"
        :data-quadrant="quadrant.key"
        :aria-label="quadrant.label"
      >
        <header class="quadrant__head">
          <div class="quadrant__heading">
            <h4>{{ quadrant.label }}</h4>
            <p>{{ quadrant.hint }}</p>
          </div>
          <div class="quadrant__count" :aria-label="`${totals[quadrant.key]} 项`">
            <strong>{{ totals[quadrant.key] }}</strong>
            <span>项</span>
          </div>
        </header>

        <draggable
          v-model="board[quadrant.key]"
          class="quadrant__list"
          :class="{ 'is-empty': !board[quadrant.key].length }"
          :data-quadrant="quadrant.key"
          :group="{ name: 'task-board', pull: true, put: true }"
          item-key="taskId"
          :disabled="!boardEditable"
          :filter="'.task-card--readonly'"
          :prevent-on-filter="false"
          handle=".task-card__handle"
          ghost-class="task-card--ghost"
          @end="(event) => onDragEnd(event, quadrant.key)"
        >
          <template #item="{ element: task }">
            <article
              class="task-card"
              :class="{
                'task-card--readonly': !task.canEdit,
                'task-card--compact': compact,
                'task-card--overdue': task.overdue,
              }"
              :data-task-id="task.taskId"
            >
              <div class="task-card__top">
                <span class="task-card__handle" :aria-hidden="task.canEdit ? undefined : 'true'" title="拖拽调整象限">
                  <AppIcon name="grip" :size="14" :stroke-width="1.8" />
                </span>
                <strong>{{ task.title }}</strong>
                <el-dropdown
                  trigger="click"
                  @command="(command: string) => onCommand(task, command)"
                >
                  <button type="button" class="task-card__more" aria-label="任务操作" title="任务操作">
                    <AppIcon name="more" :size="15" :stroke-width="1.8" />
                  </button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        v-for="option in QUADRANTS"
                        :key="option.key"
                        :command="option.key"
                        :disabled="!task.canEdit || option.key === task.quadrant"
                      >
                        移到{{ option.label }}
                      </el-dropdown-item>
                      <el-dropdown-item command="download" divided>下载任务包</el-dropdown-item>
                      <el-dropdown-item v-if="canDraft(task)" command="draft" divided>
                        生成草稿教案
                      </el-dropdown-item>
                      <el-dropdown-item v-if="task.canEdit" command="discard" divided>标记废弃</el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
              <p class="task-card__meta">
                {{ task.course }}<span v-if="task.className"> / {{ task.className }}</span>
                <span v-if="!compact && task.teacher"> / {{ task.teacher }}</span>
              </p>
              <div class="task-card__bottom">
                <span class="task-status" :class="`task-status--${task.status}`">{{ taskStatusLabel(task) }}</span>
                <span class="task-card__due" :class="{ 'is-overdue': task.overdue }">{{ dueText(task) }}</span>
              </div>
            </article>
          </template>
        </draggable>
      </section>
    </div>
  </section>
</template>

<style scoped>
.quadrant-board {
  min-width: 0;
}

.board-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}

.board-head h3 {
  color: var(--lpp-text);
  font-family: var(--lpp-font-serif);
  font-size: var(--lpp-font-lg);
  font-weight: 600;
  letter-spacing: 0.01em;
  line-height: 1.25;
}

.board-head p {
  margin-top: 2px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

.board-link {
  flex: 0 0 auto;
  padding: 0 0 1px;
  border: 0;
  border-bottom: 1px solid var(--lpp-brass);
  background: transparent;
  color: var(--lpp-brass-ink);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.board-link:hover {
  color: var(--lpp-primary);
  border-bottom-color: var(--lpp-primary);
}

.quadrant-sheet {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1px;
  min-height: 360px;
  height: auto;
  max-height: none;
  margin: 4px 0 18px;
  overflow: hidden;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-border);
  box-shadow: var(--lpp-shadow-paper);
}

.quadrant {
  --quadrant-tone: var(--lpp-border-strong);
  --quadrant-tint: var(--lpp-surface-2);
  display: flex;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
  background: var(--lpp-surface);
  box-shadow: inset 0 3px 0 var(--quadrant-tone);
}

.quadrant--danger {
  --quadrant-tone: var(--lpp-accent);
  --quadrant-tint: var(--lpp-accent-soft);
}

.quadrant--primary {
  --quadrant-tone: var(--lpp-primary);
  --quadrant-tint: var(--lpp-primary-soft);
}

.quadrant--warning {
  --quadrant-tone: var(--lpp-warning);
  --quadrant-tint: var(--lpp-warning-soft);
}

.quadrant--muted {
  --quadrant-tone: var(--lpp-text-muted);
  --quadrant-tint: var(--lpp-surface-2);
}

.quadrant__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  padding: 15px 14px 12px;
  border-bottom: 2px double var(--lpp-border-strong);
  background: var(--lpp-surface-2);
}

.quadrant__heading {
  min-width: 0;
}

.quadrant__head h4 {
  overflow: hidden;
  color: var(--lpp-text);
  font-family: var(--lpp-font-display);
  font-size: 16px;
  font-weight: 600;
  letter-spacing: 0.01em;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.quadrant__head p {
  margin-top: 3px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-hand);
  font-size: var(--lpp-font-xs);
  line-height: 1.4;
}

.quadrant__count {
  display: flex;
  flex: 0 0 auto;
  align-items: baseline;
  gap: 3px;
  padding: 2px 7px 3px;
  border-radius: var(--lpp-radius-tag);
  background: var(--quadrant-tint);
  color: var(--quadrant-tone);
}

.quadrant__count strong {
  font-family: var(--lpp-font-numeric);
  font-size: 20px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.05;
}

.quadrant__count span {
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.quadrant__list {
  flex: 1;
  min-height: 0;
  padding: 12px;
  overflow: auto;
  background: var(--lpp-surface);
}

.quadrant-board--compact .quadrant-sheet {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  min-height: 0;
  max-height: none;
  height: auto;
}

.quadrant-board--compact .quadrant__head {
  padding: 10px 10px 9px;
}

.quadrant-board--compact .quadrant__head h4 {
  font-size: 15px;
}

.quadrant-board--compact .quadrant__count strong {
  font-size: 17px;
}

.quadrant-board--compact .quadrant__list {
  min-height: 96px;
  max-height: none;
  padding: 10px 10px 12px;
}

.quadrant-board--compact .quadrant__list.is-empty {
  min-height: 0;
}

.quadrant__list.is-empty {
  display: grid;
  flex: 1;
  min-height: 180px;
  margin: 12px;
  padding: 16px 12px;
  place-items: center;
  border: 1px dashed var(--lpp-border-strong);
  border-radius: var(--lpp-radius-control);
  background: repeating-linear-gradient(
    to bottom,
    transparent,
    transparent 23px,
    var(--lpp-paper-line) 24px
  );
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  letter-spacing: 0.02em;
}

.quadrant__list.is-empty::before {
  color: var(--lpp-text-muted);
  opacity: 0.78;
  content: '拖到这里';
}

.quadrant-board--compact .quadrant__list.is-empty {
  margin: 8px 9px 10px;
}

.task-card {
  padding: 11px 12px 10px;
  border: 1px solid var(--lpp-border);
  border-left: 3px solid var(--quadrant-tone);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface);
  box-shadow: 0 1px 2px rgba(30, 42, 36, 0.04);
  transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}

.task-card + .task-card {
  margin-top: 9px;
}

.task-card:hover {
  border-color: var(--lpp-border-strong);
  border-left-color: var(--quadrant-tone);
  background: var(--lpp-row-hover);
  box-shadow: 0 4px 12px -6px rgba(30, 42, 36, 0.16);
}

.task-card--overdue,
.task-card--overdue:hover {
  border-left-color: var(--lpp-danger);
  background: color-mix(in srgb, var(--lpp-accent-soft) 28%, var(--lpp-surface));
}

.task-card--ghost {
  opacity: 0.45;
  box-shadow: var(--lpp-shadow-flyout);
}

.task-card--compact {
  padding: 8px 9px 7px;
}

.task-card__top {
  display: flex;
  min-width: 0;
  align-items: flex-start;
  gap: 5px;
}

.task-card__handle {
  flex: 0 0 auto;
  color: var(--lpp-text-muted);
  font-size: 12px;
  line-height: 1.45;
  cursor: grab;
  letter-spacing: -2px;
  opacity: 0.45;
  user-select: none;
}

.task-card:hover .task-card__handle {
  opacity: 0.85;
}

.task-card--readonly .task-card__handle {
  cursor: default;
  opacity: 0.22;
}

.task-card__top strong {
  display: -webkit-box;
  min-width: 0;
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.task-card--compact .task-card__top strong {
  font-size: var(--lpp-font-xs);
  line-height: 1.45;
  -webkit-line-clamp: 1;
}

.task-card__top :deep(.el-dropdown) {
  flex: 0 0 auto;
  margin-left: auto;
}

.task-card__more {
  display: inline-grid;
  flex: 0 0 auto;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: var(--lpp-radius-tag);
  background: transparent;
  color: var(--lpp-text-muted);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  opacity: 0.55;
  transition: opacity 140ms ease, background-color 140ms ease, border-color 140ms ease;
}

.task-card:hover .task-card__more,
.task-card__more:focus-visible {
  border-color: var(--lpp-border);
  background: var(--lpp-surface);
  color: var(--lpp-text);
  opacity: 1;
}

.task-card__more:focus-visible,
.board-link:focus-visible {
  outline: 2px solid var(--lpp-focus);
  outline-offset: 2px;
}

.task-card__meta {
  margin-top: 5px;
  overflow: hidden;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.45;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-card--compact .task-card__meta {
  margin-top: 3px;
  font-size: var(--lpp-font-xs);
}

.task-card__bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 9px;
  padding-top: 7px;
  border-top: 1px solid var(--lpp-paper-line);
}

.task-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 6px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-layer);
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.4;
  white-space: nowrap;
}

.task-status::before {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  content: '';
  opacity: 0.8;
}

.task-status--reviewing {
  border-color: color-mix(in srgb, var(--lpp-warning) 26%, var(--lpp-surface));
  background: var(--lpp-warning-soft);
  color: var(--lpp-warning);
}

.task-status--passed,
.task-status--exported {
  border-color: color-mix(in srgb, var(--lpp-success) 24%, var(--lpp-surface));
  background: var(--lpp-success-soft);
  color: var(--lpp-success);
}

.task-card__due {
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.task-card__due.is-overdue {
  color: var(--lpp-danger);
  font-weight: 600;
}

@media (max-width: 1180px) {
  .quadrant-sheet {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    height: auto;
  }

  .quadrant-board--compact .quadrant-sheet {
    height: auto;
  }
}

@media (max-width: 900px) {
  .quadrant-sheet,
  .quadrant-board--compact .quadrant-sheet {
    grid-template-columns: minmax(0, 1fr);
    height: auto;
  }

  .quadrant__list,
  .quadrant-board--compact .quadrant__list {
    min-height: 120px;
    max-height: none;
  }

  .quadrant__list.is-empty,
  .quadrant-board--compact .quadrant__list.is-empty {
    min-height: 92px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .task-card,
  .task-card__more,
  .board-link {
    transition: none;
  }
}
</style>

