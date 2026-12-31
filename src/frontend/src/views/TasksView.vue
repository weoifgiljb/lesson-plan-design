<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'
import type { FormInstance, FormRules } from 'element-plus'

import { RequestError, toApiError } from '@/api/client-error'
import { conflictText, isTaskCreateConflict } from '@/api/errors'
import type { TaskItem, TaskQuadrant } from '@/api/models'
import {
  createTask,
  discardTask,
  downloadTaskPackage,
  draftTask,
  getTaskBoard,
  listTasks,
  moveTask,
  restoreTask,
} from '@/api/tasks'
import type { TaskCreatePayload } from '@/api/tasks'
import AppIcon from '@/components/AppIcon.vue'
import DataTable from '@/components/DataTable.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusTag from '@/components/StatusTag.vue'
import TaskQuadrantBoard from '@/components/tasks/TaskQuadrantBoard.vue'
import { QUADRANTS, canDraftPlan, taskStatusLabel } from '@/components/tasks/quadrants'
import type { TableColumn } from '@/components/table-types'
import { useApiRequest } from '@/composables/useApiRequest'
import { usePagedQuery } from '@/composables/usePagedQuery'
import { useSessionStore } from '@/stores/session'
import { formatDate, formatOverdue } from '@/utils/datetime'
import { saveBlob, taskPackageFilename } from '@/utils/download'

const router = useRouter()
const route = useRoute()
const viewMode = ref<'board' | 'list'>('board')

const filters = reactive({
  course: '',
  week: null as number | null,
  status: '',
})

const query = usePagedQuery((page, pageSize) =>
  listTasks({
    page,
    pageSize,
    course: filters.course.trim() || undefined,
    week: filters.week ?? undefined,
    status: filters.status || undefined,
  }),
)
const { items, total, page, pageSize, loading, error, load, setPage, setPageSize } = query

const boardQuery = useApiRequest(() =>
  getTaskBoard({
    course: filters.course.trim() || undefined,
    week: filters.week ?? undefined,
  }),
)
const boardTasks = computed(() => boardQuery.data.value?.items ?? [])

const state = computed<'ready' | 'loading' | 'error'>(() =>
  loading.value ? 'loading' : error.value ? 'error' : 'ready',
)
const boardState = computed<'ready' | 'loading' | 'error'>(() =>
  boardQuery.loading.value ? 'loading' : boardQuery.error.value ? 'error' : 'ready',
)

const columns: TableColumn[] = [
  { key: 'title', label: '课题', minWidth: 220 },
  { key: 'course', label: '课程', width: 104 },
  { key: 'week', label: '周 / 次', width: 82 },
  { key: 'className', label: '班级', width: 110 },
  { key: 'teacher', label: '教师', width: 90 },
  { key: 'status', label: '状态', width: 96 },
  { key: 'dueDate', label: '截止', width: 150 },
  { key: 'actions', label: '操作', width: 120, align: 'right' },
]

const statusOptions = [
  { value: 'draft', label: '待开始' },
  { value: 'reviewing', label: '进行中' },
  { value: 'passed', label: '已完成' },
  { value: 'exported', label: '已导出' },
]

function dueText(task: TaskItem): string {
  if (!task.dueDate) return '未设置截止'
  return task.overdue ? formatOverdue(task.dueDate) : formatDate(task.dueDate)
}

const session = useSessionStore()

function handleError(caught: unknown, fallback: string, silent = false): RequestError {
  const requestError = caught instanceof RequestError ? caught : toApiError(caught)
  if (requestError.status === 401) {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
  } else if (requestError.status === 403) {
    void router.replace('/403')
  } else if (!silent) {
    ElMessage.error(`${requestError.message || fallback}（${requestError.code}）`)
  }
  return requestError
}

/** 同身份任务已存在：本人可确认覆盖，他人/他组只能换课题或找管理员。 */
interface TaskConflict {
  message: string
  ownerName: string
  canOverwrite: boolean
  /** 产生这次冲突的任务身份，用来判断用户点「确认覆盖」前有没有改过表单 */
  identity: string
  /** 产生冲突时提交的原始内容：确认覆盖时按它重放，避免拿改过的表单去覆盖别的任务 */
  payload: TaskCreatePayload
}

const conflict = ref<TaskConflict | null>(null)

// 身份字段必须与后端 repo.find_task / task_rules.validate 一致：课程+周次+课次+班级+课题
function taskIdentity(payload: TaskCreatePayload): string {
  return JSON.stringify([
    payload.course,
    payload.week,
    payload.session,
    payload.className,
    payload.title,
  ])
}

function readConflict(requestError: RequestError, payload: TaskCreatePayload): TaskConflict | null {
  if (!isTaskCreateConflict(requestError.code)) return null
  const details = requestError.details as {
    ownerName?: unknown
    ownerId?: unknown
    canOverwrite?: unknown
  }
  const ownerName = typeof details.ownerName === 'string' ? details.ownerName : ''
  const canOverwrite = details.canOverwrite === true
  const isSelf = Number(details.ownerId) === Number(session.user?.id)
  return {
    // 不用后端 message：那里带 "confirm=true" 这类接口层措辞，教师看不懂
    message: conflictText(canOverwrite, ownerName, isSelf),
    ownerName,
    canOverwrite,
    identity: taskIdentity(payload),
    payload,
  }
}

// 卡片下方那句说明：能否覆盖决定是"确认"还是"换课题"
const conflictHint = computed(() => {
  if (!conflict.value) return ''
  if (conflict.value.canOverwrite) {
    return '确认后只更新该任务的截止日期（留空会清空原截止日期）；若该任务已废弃，确认后会一并恢复。'
  }
  return conflict.value.ownerName
    ? `该任务由${conflict.value.ownerName}创建，请换一个课题，或联系管理员处理。`
    : '请换一个课题，或联系管理员处理。'
})

async function loadAll(): Promise<void> {
  await Promise.allSettled([load(), boardQuery.load()])
}

async function applyFilters(): Promise<void> {
  page.value = 1
  await loadAll()
}

async function resetFilters(): Promise<void> {
  filters.course = ''
  filters.week = null
  filters.status = ''
  page.value = 1
  await loadAll()
}

function switchView(mode: 'board' | 'list'): void {
  viewMode.value = mode
}

const downloadingId = ref<number | null>(null)
const draftingId = ref<number | null>(null)
/** 确认框阶段单独占位：避免双击叠出两个确认框，又不让列表提前显示"生成中" */
const confirmingDraftId = ref<number | null>(null)

async function download(task: TaskItem): Promise<void> {
  downloadingId.value = task.taskId
  try {
    const blob = await downloadTaskPackage(task.taskId)
    saveBlob(blob, taskPackageFilename(task))
    sealSuccess('任务包已下载')
  } catch (caught) {
    handleError(caught, '下载任务包失败')
  } finally {
    downloadingId.value = null
  }
}

/** 无 Agent 环境下的降级路径：把任务落成平台内 v1 草稿（未审查），直接进教案详情。 */
async function onDraft(task: TaskItem): Promise<void> {
  if (confirmingDraftId.value !== null || draftingId.value !== null) {
    ElMessage.info('正在生成草稿教案，请稍候')
    return
  }
  if (!canDraftPlan(task, session.user?.id)) {
    // 后端只允许任务归属人代建草稿（管理员/组长点他人任务会 403），入口先挡
    ElMessage.warning('只能为自己创建的任务生成草稿教案')
    return
  }
  confirmingDraftId.value = task.taskId
  let planId: number | null = null
  let duplicate = false
  try {
    try {
      await ElMessageBox.confirm(
        `将为「${task.title}」创建未审查占位模板（不推进任务状态）；已有教案则直接打开。`,
        '生成草稿教案',
        { type: 'info', confirmButtonText: '生成草稿', cancelButtonText: '取消' },
      )
    } catch {
      return
    }
    draftingId.value = task.taskId
    const result = await draftTask(task.taskId)
    planId = result.planId
    duplicate = result.duplicate
  } catch (caught) {
    handleError(caught, '生成草稿教案失败')
  } finally {
    confirmingDraftId.value = null
    draftingId.value = null
  }
  if (planId === null) return
  const openedElsewhere = duplicate ? '教案已存在，请到教案库手动打开' : '草稿已生成，请到教案库手动打开'
  try {
    // push 被取消/重定向时只 resolve NavigationFailure 不 reject：不能提示"已打开"
    const navFailure = await router.push(`/plans/${planId}`)
    if (navFailure) {
      ElMessage.warning(openedElsewhere)
      return
    }
    sealSuccess(duplicate ? '该任务已有教案，已打开原版本' : '已生成草稿教案（未审查），任务状态不变')
  } catch {
    // 草稿已经落库：跳转失败只能提示去教案库打开，不能报成"生成失败"
    ElMessage.warning(openedElsewhere)
  }
}

async function onMove(payload: {
  taskId: number
  quadrant: TaskQuadrant
  position: number
  boardVersion: number
}): Promise<void> {
  try {
    await moveTask(payload.taskId, {
      quadrant: payload.quadrant,
      position: payload.position,
      boardVersion: payload.boardVersion,
    })
    await boardQuery.load({ keepData: true })
  } catch (caught) {
    handleError(caught, '移动任务失败')
    await boardQuery.load({ keepData: true })
  }
}

async function onDiscard(task: TaskItem): Promise<void> {
  try {
    await ElMessageBox.confirm(`将「${task.title}」标记为已废弃？`, '废弃任务', {
      type: 'warning',
      confirmButtonText: '废弃',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await discardTask(task.taskId)
    sealSuccess('任务已废弃')
    await loadAll()
  } catch (caught) {
    handleError(caught, '废弃任务失败')
  }
}

async function onRestore(task: TaskItem): Promise<void> {
  try {
    await restoreTask(task.taskId)
    sealSuccess('任务已恢复')
    await loadAll()
  } catch (caught) {
    handleError(caught, '恢复任务失败')
  }
}

const dialogVisible = ref(false)
const saving = ref(false)
const formError = ref('')
const formRef = ref<FormInstance>()
const form = reactive({
  course: '信息技术',
  week: 1,
  session: 1,
  title: '',
  className: '',
  dueDate: null as string | null,
  quadrant: 'important_not_urgent' as TaskQuadrant,
})
const rules: FormRules = {
  course: [{ required: true, message: '填写课程', trigger: 'blur' }],
  title: [{ required: true, message: '填写课题', trigger: 'blur' }],
  week: [{ required: true, type: 'number', min: 1, message: '周次从 1 开始', trigger: 'change' }],
  session: [{ required: true, type: 'number', min: 1, message: '课次从 1 开始', trigger: 'change' }],
}

function openCreate(): void {
  formError.value = ''
  conflict.value = null
  dialogVisible.value = true
}

function buildPayload(): TaskCreatePayload {
  return {
    course: form.course.trim(),
    week: form.week,
    session: form.session,
    title: form.title.trim(),
    className: form.className.trim(),
    dueDate: form.dueDate,
    quadrant: form.quadrant,
  }
}

/** confirm=true 只在用户点了「确认覆盖已有任务」时传，避免手滑覆盖别人的课。 */
async function submitCreate(confirm = false): Promise<void> {
  // saving 守卫：validate 是 await 的，必须先置位再校验，否则双击会漏出第二个请求
  if (!formRef.value || saving.value) return
  saving.value = true
  formError.value = ''
  // 确认覆盖重放冲突时的原始内容（只把教师后改的截止日期带上）；
  // 身份一致才重放，飞行中被改过的表单按普通创建重新提交
  const snapshot =
    confirm && conflict.value && conflict.value.identity === taskIdentity(buildPayload())
      ? { ...conflict.value.payload, dueDate: form.dueDate }
      : null
  const payload = snapshot ?? buildPayload()
  const pendingConflict = snapshot !== null ? conflict.value : null
  try {
    if (snapshot === null) {
      const valid = await formRef.value.validate().catch(() => false)
      if (!valid) return
    }
    const created = await createTask(payload, { confirm: snapshot !== null })
    sealSuccess(snapshot !== null ? `已保存「${created.title}」` : `已创建「${created.title}」`)
    conflict.value = null
    dialogVisible.value = false
    formRef.value?.resetFields()
    page.value = 1
    await loadAll()
  } catch (caught) {
    const requestError = caught instanceof RequestError ? caught : toApiError(caught)
    const found = readConflict(requestError, payload)
    if (found && found.identity === taskIdentity(buildPayload())) {
      // 冲突不关窗、不清表单、不弹全局提示，只在对话框内给覆盖入口（BS-10/T1）
      conflict.value = found
    } else if (found) {
      // 请求飞行期间表单被改过：卡片描述的身份已过期，不能拿它当覆盖入口
      conflict.value = null
      formError.value = `提交过程中表单被修改，本次冲突未处理：${found.message}。请确认表单内容后再次提交`
    } else {
      // 覆盖请求失败也要保留覆盖入口；但表单在飞行期间被改过时不能恢复过期卡片
      conflict.value =
        pendingConflict && pendingConflict.identity === taskIdentity(buildPayload())
          ? pendingConflict
          : null
      const handled = handleError(requestError, '创建任务失败', true)
      formError.value = `${handled.message}（${handled.code}${
        handled.traceId ? ` / ${handled.traceId}` : ''
      }）`
    }
  } finally {
    saving.value = false
  }
}

// 冲突提示对应的是当时的任务身份：用户改了课程/周次/课次/班级/课题，覆盖入口立即失效
watch(
  () => taskIdentity(buildPayload()),
  (identity) => {
    if (conflict.value && conflict.value.identity !== identity) conflict.value = null
  },
)

onMounted(() => {
  void loadAll()
})
</script>

<template>
  <div class="tasks page">
    <PageHeader
      title="任务"
      description="生成草稿后仍为“待开始”，随导入、审查与导出自动更新。"
    >
      <template #meta>
        <p class="muted">教师 / 教研组长</p>
      </template>
      <template #actions>
        <el-button type="primary" @click="openCreate">
          <AppIcon name="plus" :size="15" class="btn-icon" />
          新建任务
        </el-button>
      </template>
    </PageHeader>

    <div class="view-bar">
      <div class="view-switch" role="group" aria-label="任务视图">
        <button
          type="button"
          class="view-switch__icon"
          :class="{ 'is-active': viewMode === 'board' }"
          :aria-pressed="viewMode === 'board'"
          aria-label="看板"
          title="看板"
          @click="switchView('board')"
        >
          <AppIcon name="board" :size="15" />
          <span class="sr-only">看板</span>
        </button>
        <button
          type="button"
          class="view-switch__icon"
          :class="{ 'is-active': viewMode === 'list' }"
          :aria-pressed="viewMode === 'list'"
          aria-label="列表"
          title="列表"
          @click="switchView('list')"
        >
          <AppIcon name="list" :size="15" />
          <span class="sr-only">列表</span>
        </button>
      </div>
      <el-tooltip
        :content="viewMode === 'board' ? '拖拽调象限 · 隐藏已完成/已废弃' : '含全部状态 · 可恢复已废弃'"
        placement="top"
        :show-after="120"
      >
        <button type="button" class="tip-icon" aria-label="视图说明">
          <AppIcon name="info" :size="14" />
        </button>
      </el-tooltip>
    </div>

    <div v-if="viewMode === 'board'" class="board-filters">
      <el-input
        v-model="filters.course"
        class="filters__course"
        placeholder="课程"
        clearable
        aria-label="按课程筛选"
        @keyup.enter="applyFilters"
      />
      <el-input-number
        v-model="filters.week"
        class="filters__week"
        :min="1"
        :max="30"
        controls-position="right"
        placeholder="周次"
        aria-label="按周次筛选"
      />
      <el-button class="icon-btn" title="查询" aria-label="查询" @click="applyFilters">
        <AppIcon name="search" :size="15" />
        <span class="sr-only">查询</span>
      </el-button>
      <el-button class="icon-btn" text title="重置" aria-label="重置" @click="resetFilters">
        <AppIcon name="rotate" :size="15" />
        <span class="sr-only">重置</span>
      </el-button>
      <span class="board-total">{{ boardTasks.length }}</span>
    </div>

    <template v-if="viewMode === 'board'">
      <StatePanel
        v-if="boardState === 'loading'"
        state="loading"
        title="正在摊开任务看板…"
        description="只加载未结束任务。"
      />
      <StatePanel
        v-else-if="boardState === 'error'"
        state="error"
        :title="boardQuery.error.value?.code"
        :description="boardQuery.error.value?.message"
        :trace-id="boardQuery.error.value?.traceId"
      >
        <template #action><el-button type="primary" @click="boardQuery.load()">重试</el-button></template>
      </StatePanel>
      <TaskQuadrantBoard
        v-else
        :tasks="boardTasks"
        :show-header="false"
        :current-user-id="session.user?.id"
        draftable
        @move="onMove"
        @discard="onDiscard"
        @download="download"
        @draft="onDraft"
      />
    </template>

    <DataTable
      v-else
      :rows="items"
      :columns="columns"
      :state="state"
      :error="error"
      :total="total"
      :page="page"
      :page-size="pageSize"
      row-key="taskId"
      show-pagination
      aria-label="任务列表"
      empty-title="案头暂时没有任务"
      empty-text="调整筛选条件，或先新建一条备课任务。"
      empty-illustration="/illustrations/empty-tasks.jpg"
      @update:page="setPage"
      @update:page-size="setPageSize"
      @retry="load"
    >
      <template #toolbar>
        <div class="filters">
          <el-input
            v-model="filters.course"
            class="filters__course"
            placeholder="课程"
            clearable
            aria-label="按课程筛选"
            @keyup.enter="applyFilters"
          />
          <el-input-number
            v-model="filters.week"
            class="filters__week"
            :min="1"
            :max="30"
            controls-position="right"
            placeholder="周次"
            aria-label="按周次筛选"
          />
          <el-select v-model="filters.status" class="filters__status" placeholder="全部状态" clearable aria-label="按状态筛选">
            <el-option v-for="option in statusOptions" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
          <el-button class="icon-btn" title="查询" aria-label="查询" @click="applyFilters">
            <AppIcon name="search" :size="15" />
            <span class="sr-only">查询</span>
          </el-button>
          <el-button class="icon-btn" text title="重置" aria-label="重置" @click="resetFilters">
            <AppIcon name="rotate" :size="15" />
            <span class="sr-only">重置</span>
          </el-button>
        </div>
      </template>

      <template #cell-title="{ row }">
        <span class="task-title">
          <strong>{{ row.title }}</strong>
          <span v-if="row.overdue" class="task-title__overdue">已逾期</span>
        </span>
      </template>
      <template #cell-week="{ row }">{{ row.week }} / {{ row.session }}</template>
      <template #cell-className="{ row }">
        <span :class="{ muted: !row.className }">{{ row.className || '未指定' }}</span>
      </template>
      <template #cell-status="{ row }">
        <span v-if="row.discarded" class="task-discarded">已废弃</span>
        <StatusTag
          v-else-if="row.status"
          :code="String(row.status)"
          :status="taskStatusLabel(row)"
        />
        <span v-else class="muted">—</span>
      </template>
      <template #cell-dueDate="{ row }">
        <span :class="{ 'is-overdue': row.overdue }">{{ dueText(row) }}</span>
      </template>
      <template #cell-actions="{ row }">
        <span class="row-actions">
          <el-button
            v-if="canDraftPlan(row, session.user?.id)"
            class="icon-action"
            link
            type="primary"
            title="生成草稿教案"
            aria-label="生成草稿教案"
            :loading="draftingId === row.taskId"
            :disabled="confirmingDraftId !== null || draftingId !== null || downloadingId === row.taskId"
            @click="onDraft(row)"
          >
            <AppIcon v-if="draftingId !== row.taskId" name="file-plus" :size="16" />
            <span class="sr-only">生成草稿教案</span>
          </el-button>
          <el-button
            class="icon-action"
            link
            type="primary"
            title="下载任务包"
            aria-label="下载任务包"
            :loading="downloadingId === row.taskId"
            :disabled="draftingId === row.taskId"
            @click="download(row)"
          >
            <AppIcon v-if="downloadingId !== row.taskId" name="download" :size="16" />
            <span class="sr-only">下载任务包</span>
          </el-button>
          <el-button
            v-if="row.discarded && row.canEdit"
            class="icon-action"
            link
            type="primary"
            title="恢复任务"
            aria-label="恢复"
            @click="onRestore(row)"
          >
            <AppIcon name="restore" :size="16" />
            <span class="sr-only">恢复</span>
          </el-button>
        </span>
      </template>

      <template #empty>
        <el-button type="primary" @click="openCreate">
          <AppIcon name="plus" :size="15" class="btn-icon" />
          新建任务
        </el-button>
      </template>
    </DataTable>

    <p class="footnote">
      <AppIcon name="info" :size="13" />
      <span>草稿为未审查占位模板；经插件端完善、审查并上传通过后方可导出。</span>
    </p>

    <el-dialog v-model="dialogVisible" title="新建任务" width="min(520px, 92vw)" destroy-on-close>
      <el-alert v-if="formError" :title="formError" type="error" :closable="false" show-icon />
      <el-alert
        v-if="conflict"
        class="create-form__conflict"
        type="warning"
        :closable="false"
        show-icon
      >
        <template #title>{{ conflict.message }}</template>
        <p class="create-form__hint">{{ conflictHint }}</p>
        <div class="create-form__actions">
          <el-button
            v-if="conflict.canOverwrite"
            type="primary"
            size="small"
            :loading="saving"
            :disabled="saving"
            @click="submitCreate(true)"
          >
            确认覆盖已有任务
          </el-button>
          <el-button size="small" text :disabled="saving" @click="conflict = null">关闭提示</el-button>
        </div>
      </el-alert>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" class="create-form">
        <el-form-item label="课题" prop="title">
          <el-input v-model="form.title" maxlength="80" show-word-limit placeholder="例：一级考证辅导2" />
        </el-form-item>
        <div class="create-form__row">
          <el-form-item label="课程" prop="course">
            <el-input v-model="form.course" maxlength="40" />
          </el-form-item>
          <el-form-item label="班级">
            <el-input v-model="form.className" maxlength="40" placeholder="选填" />
          </el-form-item>
        </div>
        <div class="create-form__row">
          <el-form-item label="周次" prop="week">
            <el-input-number v-model="form.week" :min="1" :max="30" controls-position="right" />
          </el-form-item>
          <el-form-item label="课次" prop="session">
            <el-input-number v-model="form.session" :min="1" :max="10" controls-position="right" />
          </el-form-item>
          <el-form-item label="截止日期">
            <el-date-picker v-model="form.dueDate" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
          </el-form-item>
        </div>
        <el-form-item label="初始象限">
          <el-select v-model="form.quadrant" aria-label="初始象限" :disabled="Boolean(conflict)">
            <el-option v-for="option in QUADRANTS" :key="option.key" :label="option.label" :value="option.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <div class="status-readonly">
            <span>默认“待开始”，后续自动推进。</span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="Boolean(conflict) || saving" @click="submitCreate()">
          创建
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.tasks {
  gap: 16px;
}

.view-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
}

.view-switch {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface-2);
}

.view-switch button {
  height: 28px;
  padding: 0 14px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}

.view-switch button:hover:not(.is-active) {
  color: var(--lpp-text);
}

.view-switch button.is-active {
  background: var(--lpp-surface);
  color: var(--lpp-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(30, 42, 36, 0.08);
}

.view-hint {
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-hand);
  font-size: var(--lpp-font-xs);
  letter-spacing: 0.01em;
}

.board-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.filters__course {
  width: 168px;
}

.filters__week {
  width: 112px;
}

.filters__status {
  width: 132px;
}

.board-total {
  margin-left: auto;
  padding: 2px 9px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface);
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  font-variant-numeric: tabular-nums;
}

.task-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.task-title strong {
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-title__overdue {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid color-mix(in srgb, var(--lpp-danger) 28%, var(--lpp-surface));
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-danger-soft);
  color: var(--lpp-danger);
  font-size: var(--lpp-font-xs);
  font-weight: 500;
  line-height: 1.35;
}

.task-discarded {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border: 1px dashed var(--lpp-border-strong);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface-2);
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.35;
}

.is-overdue {
  color: var(--lpp-danger);
  font-family: var(--lpp-font-numeric);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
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

.view-switch button.view-switch__icon {
  display: inline-grid;
  place-items: center;
  width: 30px;
  padding: 0;
}

.icon-btn {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.icon-action {
  display: inline-grid;
  place-items: center;
  width: 28px;
  height: 28px;
  padding: 0;
  margin: 0;
  border-radius: var(--lpp-radius-control);
}

.icon-action:hover {
  background: var(--lpp-primary-soft);
}

.tip-icon {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--lpp-text-muted);
  opacity: 0.72;
  cursor: help;
  transition: color 140ms ease, background-color 140ms ease, opacity 140ms ease;
}

.tip-icon:hover,
.tip-icon:focus-visible {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
  opacity: 1;
}

.footnote {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 2px 0;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
  opacity: 0.85;
}

.create-form {
  margin-top: 14px;
}

.create-form__conflict {
  margin-bottom: 12px;
}

.create-form__conflict .el-button {
  margin-top: 6px;
}

.create-form__actions {
  display: flex;
  gap: 8px;
}

.create-form__hint {
  margin: 4px 0 0;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

.create-form__row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.create-form__row :deep(.el-form-item) {
  flex: 1 1 120px;
  min-width: 0;
}

.status-readonly {
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

@media (max-width: 767px) {
  .filters__course,
  .filters__week,
  .filters__status {
    width: calc(50% - 4px);
  }

  .filters .el-button,
  .board-filters .el-button {
    flex: 1 1 auto;
  }

  .board-total {
    width: 100%;
    margin-left: 0;
  }
}
</style>
