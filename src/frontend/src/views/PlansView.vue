<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'

import { RequestError, toApiError } from '@/api/client-error'
import type { PlanListItem } from '@/api/models'
import { importPlan, listPlans } from '@/api/plans'
import AppIcon from '@/components/AppIcon.vue'
import DataTable from '@/components/DataTable.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusTag from '@/components/StatusTag.vue'
import type { TableColumn } from '@/components/table-types'
import { usePagedQuery } from '@/composables/usePagedQuery'
import { useSessionStore } from '@/stores/session'
import { formatShortDateTime } from '@/utils/datetime'
import { UNREVIEWED_STATUS } from '@/utils/labels'

const router = useRouter()
const route = useRoute()
const session = useSessionStore()
const canImport = computed(() => session.role === 'teacher' || session.role === 'lead')

const filters = reactive({
  q: '',
  course: '',
  week: null as number | null,
  session: null as number | null,
  status: '',
  teacher: '',
})

const query = usePagedQuery((page, pageSize) =>
  listPlans({
    page,
    pageSize,
    q: filters.q.trim() || undefined,
    course: filters.course.trim() || undefined,
    week: filters.week ?? undefined,
    session: filters.session ?? undefined,
    status: filters.status || undefined,
    teacher: filters.teacher.trim() || undefined,
  }),
)
const { items, total, page, pageSize, loading, error, load, setPage, setPageSize } = query
const state = computed<'ready' | 'loading' | 'error'>(() =>
  loading.value ? 'loading' : error.value ? 'error' : 'ready',
)

const columns: TableColumn[] = [
  { key: 'title', label: '课题', minWidth: 210, tooltip: true },
  { key: 'course', label: '课程', width: 104 },
  { key: 'week', label: '周 / 次', width: 82 },
  { key: 'teacher', label: '教师', width: 92 },
  { key: 'versionNo', label: '稿次', width: 76, align: 'right' },
  { key: 'reviewStatus', label: '状态', width: 108 },
  { key: 'versionCreatedAt', label: '更新', width: 112 },
  { key: 'actions', label: '操作', width: 76, align: 'right' },
]

const statusOptions = [
  { value: 'pending_reviewer', label: '待审' },
  { value: 'needs_repair', label: '待修复' },
  { value: 'passed', label: '通过' },
  { value: 'passed_with_override', label: '放行通过' },
  { value: 'passed_with_accepted_minor', label: '接受轻微' },
  { value: 'structure_invalid', label: '结构失败' },
]

function handleError(caught: unknown, fallback: string): RequestError {
  const requestError = caught instanceof RequestError ? caught : toApiError(caught)
  if (requestError.status === 401) {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
  } else if (requestError.status === 403) {
    void router.replace('/403')
  } else {
    ElMessage.error(`${requestError.message || fallback}（${requestError.code}）`)
  }
  return requestError
}

const filterPopoverOpen = ref(false)

interface ActiveChip {
  key: 'course' | 'week' | 'session' | 'status' | 'teacher'
  label: string
}

const activeChips = computed<ActiveChip[]>(() => {
  const chips: ActiveChip[] = []
  if (filters.course.trim()) chips.push({ key: 'course', label: `课程：${filters.course.trim()}` })
  if (filters.week !== null) chips.push({ key: 'week', label: `第 ${filters.week} 周` })
  if (filters.session !== null) chips.push({ key: 'session', label: `第 ${filters.session} 次` })
  if (filters.status) {
    const label = statusOptions.find((item) => item.value === filters.status)?.label ?? filters.status
    chips.push({ key: 'status', label })
  }
  if (filters.teacher.trim()) chips.push({ key: 'teacher', label: `教师：${filters.teacher.trim()}` })
  return chips
})

const hasAnyFilter = computed(() => Boolean(filters.q.trim()) || activeChips.value.length > 0)

async function applyFilters(): Promise<void> {
  filterPopoverOpen.value = false
  page.value = 1
  await load()
}

async function clearChip(key: ActiveChip['key']): Promise<void> {
  if (key === 'week' || key === 'session') filters[key] = null
  else filters[key] = ''
  page.value = 1
  await load()
}

async function resetFilters(): Promise<void> {
  filters.q = ''
  filters.course = ''
  filters.week = null
  filters.session = null
  filters.status = ''
  filters.teacher = ''
  filterPopoverOpen.value = false
  page.value = 1
  await load()
}

const fileInput = ref<HTMLInputElement | null>(null)
const importButtonRef = ref<{ $el?: HTMLElement } | null>(null)
const importing = ref(false)

function pickFile(): void {
  fileInput.value?.click()
}

async function onFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.zip')) {
    ElMessage.error('只接受 .zip 契约包')
    input.value = ''
    return
  }
  importing.value = true
  try {
    const result = await importPlan(file)
    await router.push(`/plans/${result.planId}`)
    // 先导航后提示：路由切换会清掉上一页的 toast
    sealSuccess(
      result.duplicate ? `契约包已存在，打开第 ${result.versionNo} 版` : '契约包已导入',
    )
  } catch (caught) {
    handleError(caught, '导入契约包失败')
  } finally {
    importing.value = false
    input.value = ''
  }
}

function openPlan(plan: PlanListItem): void {
  void router.push(`/plans/${plan.planId}`)
}

onMounted(async () => {
  await load()
  if (route.query.upload !== '1' || error.value) return
  await nextTick()
  if (canImport.value) {
    importButtonRef.value?.$el?.focus?.()
    ElMessage.info('点“导入契约包”选择文件；浏览器不允许自动打开文件框。')
  } else {
    ElMessage.info('当前角色没有导入权限。')
  }
  await router.replace({ path: '/plans' })
})
</script>

<template>
  <div class="plans page">
    <PageHeader title="教案库" description="按课程与周次检索。">
      <template #meta>
        <div class="meta-line">
          <span class="muted">教师 / 教研组长 / 管理员</span>
          <el-tooltip content="同课题再次导入会生成新版本，不覆盖旧稿。" placement="top" :show-after="120">
            <button type="button" class="tip-icon" aria-label="版本说明">
              <AppIcon name="info" :size="14" />
            </button>
          </el-tooltip>
        </div>
      </template>
      <template #actions>
        <input
          ref="fileInput"
          class="hidden-file"
          type="file"
          accept=".zip,application/zip"
          aria-label="导入契约包"
          @change="onFile"
        />
        <el-button v-if="canImport" type="primary" @click="router.push('/studio')">
          <AppIcon name="plus" :size="15" class="btn-icon" />
          新建
        </el-button>
        <el-button
          v-if="canImport"
          ref="importButtonRef"
          class="icon-btn"
          title="导入契约包"
          aria-label="导入契约包"
          :loading="importing"
          @click="pickFile"
        >
          <AppIcon v-if="!importing" name="upload" :size="15" />
          <span class="sr-only">导入契约包</span>
        </el-button>
      </template>
    </PageHeader>

    <DataTable
      :rows="items"
      :columns="columns"
      :state="state"
      :error="error"
      :total="total"
      :page="page"
      :page-size="pageSize"
      row-key="planId"
      show-pagination
      aria-label="教案列表"
      empty-title="暂无教案"
      empty-text="导入契约包后会出现在这里。"
      empty-illustration="/illustrations/empty-plans.jpg"
      @update:page="setPage"
      @update:page-size="setPageSize"
      @retry="load"
    >
      <template #toolbar>
        <div class="toolbar-stack">
          <div class="filters">
            <el-input
              v-model="filters.q"
              class="filters__query"
              placeholder="搜索课题、教师或班级…"
              clearable
              aria-label="按关键词检索"
              @keyup.enter="applyFilters"
              @clear="applyFilters"
            >
              <template #prefix>
                <AppIcon name="search" :size="14" class="search-prefix" />
              </template>
            </el-input>

            <el-popover
              v-model:visible="filterPopoverOpen"
              placement="bottom-end"
              :width="300"
              trigger="click"
            >
              <template #reference>
                <el-button class="filter-trigger" :class="{ 'is-active': activeChips.length > 0 }">
                  <AppIcon name="filter" :size="14" />
                  <span>筛选</span>
                  <span v-if="activeChips.length" class="filter-badge">{{ activeChips.length }}</span>
                </el-button>
              </template>

              <div class="filter-panel">
                <label class="filter-field">
                  <span>课程</span>
                  <el-input v-model="filters.course" placeholder="如：信息技术" clearable @keyup.enter="applyFilters" />
                </label>
                <div class="filter-row">
                  <label class="filter-field">
                    <span>周次</span>
                    <el-input-number v-model="filters.week" :min="1" :max="30" :controls="false" placeholder="不限" />
                  </label>
                  <label class="filter-field">
                    <span>课次</span>
                    <el-input-number v-model="filters.session" :min="1" :max="10" :controls="false" placeholder="不限" />
                  </label>
                </div>
                <label class="filter-field">
                  <span>状态</span>
                  <el-select v-model="filters.status" placeholder="全部状态" clearable aria-label="按状态筛选">
                    <el-option v-for="option in statusOptions" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </label>
                <label v-if="session.isAdmin" class="filter-field">
                  <span>教师</span>
                  <el-input v-model="filters.teacher" placeholder="教师姓名" clearable @keyup.enter="applyFilters" />
                </label>
                <div class="filter-panel__foot">
                  <el-button text size="small" @click="resetFilters">清空</el-button>
                  <el-button type="primary" size="small" @click="applyFilters">应用</el-button>
                </div>
              </div>
            </el-popover>

            <el-button
              v-if="hasAnyFilter"
              class="icon-btn"
              text
              title="重置筛选"
              aria-label="重置"
              @click="resetFilters"
            >
              <AppIcon name="rotate" :size="14" />
              <span class="sr-only">重置</span>
            </el-button>
          </div>

          <div v-if="activeChips.length" class="active-chips" aria-label="已启用筛选">
            <button
              v-for="chip in activeChips"
              :key="chip.key"
              type="button"
              class="filter-chip"
              @click="clearChip(chip.key)"
            >
              <span>{{ chip.label }}</span>
              <AppIcon name="close" :size="12" />
            </button>
          </div>
        </div>
      </template>

      <template #cell-title="{ row }">
        <button type="button" class="plan-title plan-title--link" @click="openPlan(row)">
          <strong>{{ row.contentTitle }}</strong>
          <span>{{ row.planHash.slice(0, 12) }}…</span>
        </button>
      </template>
      <template #cell-week="{ row }">{{ row.week }} / {{ row.session }}</template>
      <template #cell-versionNo="{ row }">
        <span class="version-tag" :class="{ 'is-new': row.versionNo > 1 }">第 {{ row.versionNo }} 稿</span>
      </template>
      <template #cell-reviewStatus="{ row }">
        <StatusTag
          :code="row.reviewStatus || UNREVIEWED_STATUS"
          :status="row.reviewStatus || UNREVIEWED_STATUS"
        />
      </template>
      <template #cell-versionCreatedAt="{ row }">
        <span class="muted">{{ formatShortDateTime(row.versionCreatedAt) }}</span>
      </template>
      <template #cell-actions="{ row }">
        <el-button
          class="icon-action"
          link
          type="primary"
          title="查看"
          aria-label="查看"
          @click="openPlan(row)"
        >
          <AppIcon name="eye" :size="16" />
          <span class="sr-only">查看</span>
        </el-button>
      </template>

      <template #empty>
        <el-button v-if="canImport" type="primary" :loading="importing" @click="pickFile">
          <AppIcon name="upload" :size="15" class="btn-icon" />
          导入契约包
        </el-button>
        <span v-else class="muted">暂无教案</span>
      </template>
    </DataTable>
  </div>
</template>

<style scoped>
.plans {
  gap: 18px;
}

.hidden-file {
  display: none;
}

.meta-line {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
}

.tip-icon {
  display: inline-grid;
  place-items: center;
  width: 20px;
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--lpp-text-muted);
  opacity: 0.72;
  cursor: help;
}

.tip-icon:hover,
.tip-icon:focus-visible {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
  opacity: 1;
}

.btn-icon {
  margin-right: 4px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.icon-btn {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
}

.icon-action {
  display: inline-grid;
  place-items: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border-radius: var(--lpp-radius-control);
}

.icon-action:hover {
  background: var(--lpp-primary-soft);
}

.toolbar-stack {
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 8px;
}

.filters {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
}

.filters__query {
  flex: 1 1 180px;
  max-width: 340px;
}

.search-prefix {
  color: var(--lpp-text-muted);
}

.filter-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: 0 0 auto;
  height: 32px;
  padding: 0 11px;
  font-size: var(--lpp-font-xs);
}

.filter-trigger.is-active {
  border-color: var(--lpp-primary);
  background: var(--lpp-primary-soft);
  color: var(--lpp-primary);
}

.filter-badge {
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--lpp-primary);
  color: var(--lpp-surface);
  font-family: var(--lpp-font-numeric);
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
}

.filter-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.filter-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.filter-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

.filter-field :deep(.el-input-number),
.filter-field :deep(.el-select) {
  width: 100%;
}

.filter-panel__foot {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  padding-top: 6px;
  border-top: 1px solid var(--lpp-paper-line);
}

.active-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-chip {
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

.filter-chip:hover {
  border-color: var(--lpp-border-strong);
  background: var(--lpp-row-hover);
}

.plan-title {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.plan-title--link {
  border: 0;
  padding: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
  color: inherit;
}

.plan-title--link:hover strong {
  color: var(--lpp-accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.plan-title strong {
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.plan-title span {
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: 12px;
}

.version-tag {
  position: relative;
  display: inline-block;
}

.version-tag.is-new::after {
  content: '';
  position: absolute;
  top: -2px;
  right: -4px;
  border-top: 5px solid var(--lpp-brass);
  border-left: 5px solid transparent;
}

.footnote {
  color: var(--lpp-text-muted);
  font-size: 12px;
  line-height: 1.6;
}

@media (max-width: 767px) {
  .filters__query {
    max-width: none;
  }
}
</style>
