<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'

import {
  generateAiPlan,
  generateDraft,
  getAiStatus,
  rewriteFieldWithAi,
  saveStudioPlan,
  validateAndScorePlan,
  type AiStatus,
  type RewriteFieldResult,
  type ScoreResult,
  type ValidationResult,
} from '@/api/authoring'
import { RequestError, toApiError } from '@/api/client-error'
import type { SampleItem } from '@/api/models'
import { getPlan } from '@/api/plans'
import { listSamples } from '@/api/samples'
import AiProgressBox, { type AiStage } from '@/components/AiProgressBox.vue'
import AppIcon from '@/components/AppIcon.vue'
import PageHeader from '@/components/PageHeader.vue'
import { formatFieldText, resolveFieldLabel } from '@/utils/field-labels'
import { useSessionStore } from '@/stores/session'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()

const LLM_STORAGE_KEY = 'lpp_studio_llm_override'

const STEP_DEFS = [
  { key: 'introduction', label: '一、复习与导入', placeholder: '联系旧知、创设任务情境或抛出核心问题' },
  { key: 'learningGoals', label: '二、明确学习目标', placeholder: '向学生说明三维目标与达成标准' },
  { key: 'knowledgeLearning', label: '三、知识学习', placeholder: '核心概念讲解、操作示范、易错提醒' },
  { key: 'taskImplementation', label: '四、工作任务实施', placeholder: '必做任务、步骤分解、巡回指导与成果标准' },
  { key: 'assessment', label: '五、课程考核', placeholder: '评价方式、评分要点与可查证据' },
  { key: 'summary', label: '六、课堂小结', placeholder: '知识梳理、共性问题复盘' },
  { key: 'homework', label: '七、布置作业', placeholder: '分层课后任务与提交要求' },
  { key: 'reflection', label: '八、教学反思', placeholder: '课后依据真实学习表现记录改进方向' },
] as const

interface StepForm {
  mainContent: string
  teacherActivity: string
  studentActivity: string
  minutes: number | null
  evidence: string
}

const form = reactive({
  school: '东莞经贸学校',
  academicYear: '2026-2027',
  semester: 1 as 1 | 2,
  course: '信息技术',
  planNumber: '',
  teachingGroup: '计算机教研组',
  teacher: session.user?.displayName ?? '',
  teachingObject: '',
  teachDate: '',
  week: 1,
  session: 1,
  plannedHours: 2,
  contentTitle: '',
  contentDetail: '',
  teachingPurpose: '',
  knowledgeGoals: '',
  abilityGoals: '',
  qualityGoals: '',
  keyPoints: '',
  teachingMethods: '',
  teachingResources: '',
})

const steps = reactive<Record<string, StepForm>>(
  Object.fromEntries(
    STEP_DEFS.map((d) => [
      d.key,
      { mainContent: '', teacherActivity: '', studentActivity: '', minutes: null, evidence: '' },
    ]),
  ),
)

const activeTab = ref<'meta' | 'goals' | 'resources' | 'flow'>('meta')
const targetPlanId = ref<number | null>(null)
const currentSource = ref('manual')

const samples = ref<SampleItem[]>([])
const selectedSampleId = ref<number | null>(null)

const aiStatus = ref<AiStatus>({ configured: false, baseUrl: '', model: 'gpt-4o-mini' })
const aiDialogOpen = ref(false)
const aiConfigOpen = ref(false)
const extraRequirements = ref('')
const llmOverride = reactive({
  baseUrl: '',
  apiKey: '',
  model: '',
})

const loadingInit = ref(false)
const generating = ref(false)
const validating = ref(false)
const saving = ref(false)
const lastWarning = ref('')
const aiElapsed = ref(0)
let aiTimer: ReturnType<typeof setInterval> | null = null

const AI_STAGES = [
  { at: 0, label: '连接模型并发送课题要求' },
  { at: 4, label: '构建教学目的与三维目标' },
  { at: 12, label: '编排八步教学流程与时间分配' },
  { at: 24, label: '等待模型输出完整结构化 JSON' },
  { at: 38, label: '执行校标结构校验与规则自检' },
]

const aiCurrentStageIndex = computed(() => {
  let idx = 0
  for (let i = 0; i < AI_STAGES.length; i++) {
    if (aiElapsed.value >= AI_STAGES[i].at) idx = i
  }
  return idx
})

const aiProgressPercent = computed(() => {
  if (!generating.value) return 0
  return Math.min(94, Math.round(12 + aiElapsed.value * 2.1))
})

function startAiTimer(): void {
  stopAiTimer()
  aiElapsed.value = 0
  aiTimer = setInterval(() => {
    aiElapsed.value += 1
  }, 1000)
}

function stopAiTimer(): void {
  if (aiTimer !== null) {
    clearInterval(aiTimer)
    aiTimer = null
  }
}

const validation = ref<ValidationResult | null>(null)
const score = ref<ScoreResult | null>(null)

const allocatedMinutes = computed(() =>
  STEP_DEFS.reduce((sum, d) => sum + (Number(steps[d.key]?.minutes) || 0), 0),
)
const targetMinutes = computed(() => (Number(form.plannedHours) || 2) * 45)
const durationDelta = computed(() => allocatedMinutes.value - targetMinutes.value)

const isValid = computed(() => Boolean(validation.value?.ok ?? validation.value?.valid))

const issuesList = computed(() => {
  if (!validation.value) return []
  return validation.value.issues ?? validation.value.errors ?? []
})

const hasLlmReady = computed(
  () => aiStatus.value.configured || Boolean(llmOverride.baseUrl.trim() && llmOverride.apiKey.trim()),
)

function loadLlmFromSession(): void {
  try {
    const raw = sessionStorage.getItem(LLM_STORAGE_KEY)
    if (!raw) return
    const parsed = JSON.parse(raw) as Partial<typeof llmOverride>
    llmOverride.baseUrl = parsed.baseUrl ?? ''
    llmOverride.apiKey = parsed.apiKey ?? ''
    llmOverride.model = parsed.model ?? ''
  } catch {
    // 忽略损坏的会话缓存
  }
}

function saveLlmConfig(): void {
  try {
    sessionStorage.setItem(LLM_STORAGE_KEY, JSON.stringify(llmOverride))
  } catch {
    // 忽略隐私模式写入失败
  }
  aiConfigOpen.value = false
  sealSuccess('AI 参数已保存至当前浏览器会话（不写入服务端）')
}

function textOf(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map((i) => textOf(i)).filter(Boolean).join('\n')
  if (typeof value === 'object') {
    const rec = value as Record<string, unknown>
    return textOf(rec.mainContent ?? rec.text ?? rec.content ?? '')
  }
  return String(value)
}

function applyPlanJson(plan: Record<string, unknown>): void {
  const stringKeys = [
    'school',
    'academicYear',
    'course',
    'planNumber',
    'teachingGroup',
    'teacher',
    'teachingObject',
    'teachDate',
    'contentTitle',
    'contentDetail',
    'teachingPurpose',
    'knowledgeGoals',
    'abilityGoals',
    'qualityGoals',
    'keyPoints',
    'teachingMethods',
    'teachingResources',
  ] as const
  for (const key of stringKeys) {
    if (plan[key] !== undefined && plan[key] !== null) {
      form[key] = textOf(plan[key])
    }
  }
  if (plan.semester !== undefined) form.semester = Number(plan.semester) === 2 ? 2 : 1
  if (plan.week !== undefined) form.week = Math.max(1, Number(plan.week) || 1)
  if (plan.session !== undefined) form.session = Math.max(1, Number(plan.session) || 1)
  if (plan.plannedHours !== undefined) form.plannedHours = Math.max(1, Number(plan.plannedHours) || 2)

  const flow =
    plan.activityFlow && typeof plan.activityFlow === 'object' && !Array.isArray(plan.activityFlow)
      ? (plan.activityFlow as Record<string, unknown>)
      : {}
  for (const def of STEP_DEFS) {
    const raw = flow[def.key]
    const target = steps[def.key]
    if (Array.isArray(raw)) {
      let mins = 0
      let hasMin = false
      const main: string[] = []
      const teacher: string[] = []
      const student: string[] = []
      const evidence: string[] = []
      for (const item of raw) {
        if (item && typeof item === 'object') {
          const entry = item as Record<string, unknown>
          if (entry.mainContent) main.push(textOf(entry.mainContent))
          if (entry.teacherActivity) teacher.push(textOf(entry.teacherActivity))
          if (entry.studentActivity) student.push(textOf(entry.studentActivity))
          if (entry.evidence) evidence.push(textOf(entry.evidence))
          const m = Number(entry.minutes)
          if (Number.isFinite(m) && m > 0) {
            mins += m
            hasMin = true
          }
        } else {
          const t = textOf(item)
          if (t) main.push(t)
        }
      }
      target.mainContent = main.join('\n')
      target.teacherActivity = teacher.join('\n')
      target.studentActivity = student.join('\n')
      target.minutes = hasMin ? mins : null
      target.evidence = evidence.join('\n')
    } else if (raw && typeof raw === 'object') {
      const entry = raw as Record<string, unknown>
      const m = Number(entry.minutes)
      target.mainContent = textOf(entry.mainContent ?? entry.content ?? entry.text)
      target.teacherActivity = textOf(entry.teacherActivity)
      target.studentActivity = textOf(entry.studentActivity)
      target.minutes = Number.isFinite(m) && m > 0 ? m : null
      target.evidence = textOf(entry.evidence)
    } else {
      target.mainContent = textOf(raw)
      target.teacherActivity = ''
      target.studentActivity = ''
      target.minutes = null
      target.evidence = ''
    }
  }
}

function buildPlanPayload(): Record<string, unknown> {
  const activityFlow: Record<string, unknown> = {}
  for (const def of STEP_DEFS) {
    const s = steps[def.key]
    activityFlow[def.key] = {
      mainContent: s.mainContent,
      teacherActivity: s.teacherActivity,
      studentActivity: s.studentActivity,
      ...(s.minutes && s.minutes > 0 ? { minutes: Number(s.minutes) } : {}),
      ...(s.evidence ? { evidence: s.evidence } : {}),
    }
  }
  return {
    school: form.school,
    academicYear: form.academicYear,
    semester: form.semester,
    course: form.course,
    planNumber: form.planNumber,
    teachingGroup: form.teachingGroup,
    teacher: form.teacher,
    teachingObject: form.teachingObject,
    teachDate: form.teachDate,
    week: Number(form.week) || 1,
    session: Number(form.session) || 1,
    plannedHours: Number(form.plannedHours) || 2,
    contentTitle: form.contentTitle,
    contentDetail: form.contentDetail,
    teachingPurpose: form.teachingPurpose,
    knowledgeGoals: form.knowledgeGoals,
    abilityGoals: form.abilityGoals,
    qualityGoals: form.qualityGoals,
    keyPoints: form.keyPoints,
    teachingMethods: form.teachingMethods,
    teachingResources: form.teachingResources,
    activityFlow,
  }
}

function handleError(caught: unknown, fallback: string): void {
  const err = caught instanceof RequestError ? caught : toApiError(caught)
  ElMessage.error(`${err.message || fallback}（${err.code}）`)
}

async function applySample(): Promise<void> {
  if (!selectedSampleId.value) {
    ElMessage.warning('请先选择一份金标准样例')
    return
  }
  generating.value = true
  lastWarning.value = ''
  try {
    const res = await generateDraft({
      mode: 'sample',
      sampleId: selectedSampleId.value,
      course: form.course,
      week: form.week,
      session: form.session,
      contentTitle: form.contentTitle || '未命名课题',
      school: form.school,
      academicYear: form.academicYear,
      semester: form.semester,
      teachingGroup: form.teachingGroup,
      teacher: form.teacher,
      teachingObject: form.teachingObject,
      teachDate: form.teachDate,
      plannedHours: form.plannedHours,
      planNumber: form.planNumber,
      contentDetail: form.contentDetail,
    })
    applyPlanJson(res.plan)
    validation.value = res.validation
    score.value = res.score
    currentSource.value = 'sample'
    sealSuccess(`已套用样例（${res.source}）`)
  } catch (caught) {
    handleError(caught, '套用样例失败')
  } finally {
    generating.value = false
  }
}

async function resetSkeleton(): Promise<void> {
  generating.value = true
  lastWarning.value = ''
  try {
    const res = await generateDraft({
      mode: 'skeleton',
      course: form.course,
      week: form.week,
      session: form.session,
      contentTitle: form.contentTitle || '未命名课题',
      school: form.school,
      academicYear: form.academicYear,
      semester: form.semester,
      teachingGroup: form.teachingGroup,
      teacher: form.teacher,
      teachingObject: form.teachingObject,
      teachDate: form.teachDate,
      plannedHours: form.plannedHours,
      planNumber: form.planNumber,
      contentDetail: form.contentDetail,
    })
    applyPlanJson(res.plan)
    validation.value = res.validation
    score.value = res.score
    currentSource.value = 'studio'
    sealSuccess('已生成空白校标骨架')
  } catch (caught) {
    handleError(caught, '生成骨架失败')
  } finally {
    generating.value = false
  }
}

async function runAiGenerate(): Promise<void> {
  if (!form.contentTitle.trim()) {
    ElMessage.warning('请先填写课题名称再使用 AI 起草')
    return
  }
  generating.value = true
  lastWarning.value = ''
  startAiTimer()
  try {
    const res = await generateAiPlan({
      course: form.course,
      week: form.week,
      session: form.session,
      contentTitle: form.contentTitle,
      school: form.school,
      academicYear: form.academicYear,
      semester: form.semester,
      teachingGroup: form.teachingGroup,
      teacher: form.teacher,
      teachingObject: form.teachingObject,
      teachDate: form.teachDate,
      plannedHours: form.plannedHours,
      planNumber: form.planNumber,
      contentDetail: form.contentDetail,
      extraRequirements: extraRequirements.value,
      sampleId: selectedSampleId.value,
      llm:
        llmOverride.baseUrl.trim() || llmOverride.apiKey.trim() || llmOverride.model.trim()
          ? {
              baseUrl: llmOverride.baseUrl.trim(),
              apiKey: llmOverride.apiKey.trim(),
              model: llmOverride.model.trim(),
            }
          : null,
    })
    applyPlanJson(res.plan)
    validation.value = res.validation
    score.value = res.score
    aiDialogOpen.value = false
    if (res.aiUsed) {
      currentSource.value = 'ai'
      sealSuccess(`AI 已生成教案初稿（${res.source}）`)
    } else {
      currentSource.value = 'studio'
      lastWarning.value = res.warning || '未启用 AI，已降级为模板草稿。'
      ElMessage.warning(lastWarning.value)
    }
  } catch (caught) {
    handleError(caught, 'AI 起草失败')
  } finally {
    stopAiTimer()
    generating.value = false
  }
}

async function runValidate(): Promise<void> {
  validating.value = true
  try {
    const res = await validateAndScorePlan(buildPlanPayload())
    validation.value = res.validation
    score.value = res.score
    if (res.validation.ok ?? res.validation.valid) {
      sealSuccess(`校标校验通过，当前评分 ${res.score.score} 分`)
    } else {
      ElMessage.warning(`校标校验未通过，发现 ${issuesList.value.length} 项待完善`)
    }
  } catch (caught) {
    handleError(caught, '校验失败')
  } finally {
    validating.value = false
  }
}

async function saveVersion(): Promise<void> {
  if (!form.course.trim() || !form.contentTitle.trim()) {
    ElMessage.warning('课程与课题不能为空')
    activeTab.value = 'meta'
    return
  }
  saving.value = true
  try {
    const res = await saveStudioPlan({
      plan: buildPlanPayload(),
      planId: targetPlanId.value,
      source: currentSource.value,
    })
    targetPlanId.value = res.planId
    validation.value = res.validation
    score.value = res.score
    await router.push(`/plans/${res.planId}/content`)
    sealSuccess(`已保存为 v${res.versionNo}（未审查稿），已进入高保真预览`)
  } catch (caught) {
    handleError(caught, '保存新版本失败')
  } finally {
    saving.value = false
  }
}

const rewriteDialogOpen = ref(false)
const rewriteFieldPath = ref('')
const rewriteFieldLabel = ref('')
const rewriteInstruction = ref('')
const rewriteLoading = ref(false)
const rewriteResult = ref<RewriteFieldResult | null>(null)
const rewriteElapsed = ref(0)
let rewriteTimer: ReturnType<typeof setInterval> | null = null

const REWRITE_STAGES: AiStage[] = [
  { at: 0, label: '提取当前字段与整份教案上下文' },
  { at: 4, label: '按修改要求生成单字段修订建议' },
  { at: 15, label: '整理修改前后对比与修订说明' },
]

function startRewriteTimer(): void {
  stopRewriteTimer()
  rewriteElapsed.value = 0
  rewriteTimer = setInterval(() => {
    rewriteElapsed.value += 1
  }, 1000)
}

function stopRewriteTimer(): void {
  if (rewriteTimer !== null) {
    clearInterval(rewriteTimer)
    rewriteTimer = null
  }
}

function jumpToIssue(path: string): void {
  if (!path) return
  focusTabForField(path)
}

function formatPreviewValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  return JSON.stringify(value, null, 2)
}

function focusTabForField(path: string): void {
  if (['teachingPurpose', 'knowledgeGoals', 'abilityGoals', 'qualityGoals'].includes(path)) {
    activeTab.value = 'goals'
  } else if (['keyPoints', 'teachingMethods', 'teachingResources'].includes(path)) {
    activeTab.value = 'resources'
  } else if (path.startsWith('activityFlow')) {
    activeTab.value = 'flow'
  } else {
    activeTab.value = 'meta'
  }
}

function openRewrite(fieldPath: string, label?: string, initialHint = ''): void {
  rewriteFieldPath.value = fieldPath
  rewriteFieldLabel.value = label || resolveFieldLabel(fieldPath)
  rewriteInstruction.value = formatFieldText(initialHint, fieldPath)
  rewriteResult.value = null
  focusTabForField(fieldPath)
  rewriteDialogOpen.value = true
}

function currentLlmOverride(): { baseUrl: string; apiKey: string; model: string } | null {
  if (!llmOverride.baseUrl && !llmOverride.apiKey && !llmOverride.model) return null
  return {
    baseUrl: llmOverride.baseUrl,
    apiKey: llmOverride.apiKey,
    model: llmOverride.model,
  }
}

async function submitRewrite(): Promise<void> {
  const hint = rewriteInstruction.value.trim()
  if (!hint) {
    ElMessage.warning('请填写希望 AI 如何修改这个字段')
    return
  }
  rewriteLoading.value = true
  startRewriteTimer()
  try {
    rewriteResult.value = await rewriteFieldWithAi({
      plan: buildPlanPayload(),
      fieldPath: rewriteFieldPath.value,
      instruction: hint,
      llm: currentLlmOverride(),
    })
  } catch (caught) {
    handleError(caught, 'AI 单字段改写失败')
  } finally {
    stopRewriteTimer()
    rewriteLoading.value = false
  }
}

function applyRewrite(): void {
  if (!rewriteResult.value) return
  const path = rewriteResult.value.fieldPath
  const next = rewriteResult.value.after
  if (path in form && typeof next === 'string') {
    ;(form as Record<string, unknown>)[path] = next
  } else {
    const match = /^activityFlow\.([a-zA-Z]+)(?:\.([a-zA-Z]+))?$/.exec(path)
    if (match && steps[match[1]]) {
      const targetStep = steps[match[1]]
      const subKey = match[2] as keyof StepForm | undefined
      if (subKey) {
        if (subKey === 'minutes') {
          targetStep.minutes = next === null || next === '' ? null : Number(next)
        } else {
          targetStep[subKey] = typeof next === 'string' ? next : JSON.stringify(next)
        }
      } else if (next && typeof next === 'object') {
        const obj = next as Record<string, unknown>
        if (typeof obj.mainContent === 'string') targetStep.mainContent = obj.mainContent
        if (typeof obj.teacherActivity === 'string') targetStep.teacherActivity = obj.teacherActivity
        if (typeof obj.studentActivity === 'string') targetStep.studentActivity = obj.studentActivity
        if (typeof obj.evidence === 'string') targetStep.evidence = obj.evidence
        if (obj.minutes !== undefined && obj.minutes !== null && obj.minutes !== '') {
          const parsedMin = Number(obj.minutes)
          if (Number.isFinite(parsedMin)) targetStep.minutes = parsedMin
        }
      } else if (typeof next === 'string') {
        targetStep.mainContent = next
      }
    }
  }
  rewriteDialogOpen.value = false
  sealSuccess(`已采纳对「${rewriteFieldLabel.value}」的修改，记得保存新版本`)
}

onMounted(async () => {
  loadLlmFromSession()
  loadingInit.value = true
  try {
    const [sampleRes, statusRes] = await Promise.allSettled([
      listSamples({ page: 1, pageSize: 50 }),
      getAiStatus(),
    ])
    if (sampleRes.status === 'fulfilled') samples.value = sampleRes.value.items
    if (statusRes.status === 'fulfilled') aiStatus.value = statusRes.value

    const qPlanId = Number(route.query.planId)
    if (Number.isFinite(qPlanId) && qPlanId > 0) {
      targetPlanId.value = qPlanId
      const detail = await getPlan(qPlanId)
      const content = (detail.currentVersion?.content ?? {}) as Record<string, unknown>
      applyPlanJson(content)
      if (!form.contentTitle) form.contentTitle = detail.plan.contentTitle
      if (!form.course) form.course = detail.plan.course
      const check = await validateAndScorePlan(buildPlanPayload())
      validation.value = check.validation
      score.value = check.score
      const qField = typeof route.query.field === 'string' ? route.query.field.trim() : ''
      const qHint = typeof route.query.hint === 'string' ? route.query.hint.trim() : ''
      if (qField) {
        openRewrite(qField, undefined, qHint)
      }
    } else {
      if (typeof route.query.course === 'string' && route.query.course) form.course = route.query.course
      if (typeof route.query.title === 'string' && route.query.title) form.contentTitle = route.query.title
      if (route.query.week) form.week = Math.max(1, Number(route.query.week) || 1)
      if (route.query.session) form.session = Math.max(1, Number(route.query.session) || 1)
    }
  } catch (caught) {
    handleError(caught, '加载工作台初始数据失败')
  } finally {
    loadingInit.value = false
  }
})
</script>

<template>
  <div class="studio-page page">
    <PageHeader
      title="教案生成工作台"
      description="支持样例套用、AI 起草（OpenAI 兼容，自动降级）、分区编辑、实时校标校验与五维评分"
    >
      <template #back>
        <button type="button" class="back-link" @click="router.push('/plans')">
          <AppIcon name="arrow-left" :size="14" />
          <span>教案库</span>
        </button>
      </template>
      <template #meta>
        <div class="studio-meta">
          <span class="studio-chip">{{ targetPlanId ? `修订 #${targetPlanId}` : '新建教案' }}</span>
          <span class="studio-chip" :class="{ 'is-ready': hasLlmReady }">
            <i class="studio-dot" aria-hidden="true" />
            AI {{ hasLlmReady ? '已就绪' : '未配置' }}
          </span>
        </div>
      </template>
      <template #actions>
        <el-button @click="aiConfigOpen = true">AI 设置</el-button>
        <el-button :loading="validating" @click="runValidate">校验</el-button>
        <el-button type="primary" :loading="saving" @click="saveVersion">保存新版本</el-button>
      </template>
    </PageHeader>

    <!-- 快捷起草条 -->
    <section class="quickstart-bar">
      <div class="qs-left">
        <el-select
          v-model="selectedSampleId"
          placeholder="选择样例套用…"
          clearable
          filterable
          class="qs-sample-select"
        >
          <el-option
            v-for="item in samples"
            :key="item.sampleId"
            :label="`${item.course} · 第${item.week}周第${item.session}次 · ${item.title}`"
            :value="item.sampleId"
          />
        </el-select>
        <el-button :loading="generating" @click="applySample">套用</el-button>
        <el-button text :loading="generating" @click="resetSkeleton">空白</el-button>
      </div>
      <div class="qs-divider" aria-hidden="true" />
      <div class="qs-right">
        <el-button type="primary" :loading="generating" @click="aiDialogOpen = true">
          <AppIcon name="design" :size="14" class="btn-icon" />
          AI 起草
        </el-button>
      </div>
    </section>

    <el-alert
      v-if="lastWarning"
      :title="lastWarning"
      type="warning"
      show-icon
      closable
      @close="lastWarning = ''"
    />

    <div class="studio-layout">
      <!-- 左侧分区表单编辑器 -->
      <section class="editor-panel" v-loading="loadingInit">
        <el-tabs v-model="activeTab">
          <el-tab-pane label="1. 基本信息" name="meta">
            <div class="form-grid">
              <el-form-item label="课题名称 *">
                <el-input v-model="form.contentTitle" placeholder="例如：一级考证辅导2" />
              </el-form-item>
              <el-form-item label="课程名称 *">
                <el-input v-model="form.course" placeholder="例如：信息技术" />
              </el-form-item>
              <el-form-item label="学校">
                <el-input v-model="form.school" />
              </el-form-item>
              <el-form-item label="教研组">
                <el-input v-model="form.teachingGroup" />
              </el-form-item>
              <el-form-item label="任课教师">
                <el-input v-model="form.teacher" />
              </el-form-item>
              <el-form-item label="教学对象 / 班级">
                <el-input v-model="form.teachingObject" placeholder="例如：计算机2301" />
              </el-form-item>
              <el-form-item label="学年">
                <el-input v-model="form.academicYear" placeholder="2026-2027" />
              </el-form-item>
              <el-form-item label="学期">
                <el-select v-model="form.semester">
                  <el-option :value="1" label="第 1 学期" />
                  <el-option :value="2" label="第 2 学期" />
                </el-select>
              </el-form-item>
              <el-form-item label="周次">
                <el-input-number v-model="form.week" :min="1" :max="30" />
              </el-form-item>
              <el-form-item label="课次">
                <el-input-number v-model="form.session" :min="1" :max="20" />
              </el-form-item>
              <el-form-item label="计划学时">
                <el-input-number v-model="form.plannedHours" :min="1" :max="12" />
              </el-form-item>
              <el-form-item label="授课日期">
                <el-input v-model="form.teachDate" placeholder="2026-11-10" />
              </el-form-item>
              <el-form-item label="教案编号">
                <el-input v-model="form.planNumber" placeholder="可选" />
              </el-form-item>
            </div>
            <el-form-item label="内容补充">
              <el-input v-model="form.contentDetail" type="textarea" :autosize="{ minRows: 2, maxRows: 12 }" placeholder="可选补充说明" />
            </el-form-item>
          </el-tab-pane>

          <el-tab-pane label="2. 目的与三维目标" name="goals">
            <div class="stack-form">
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>教学目的</span>
                    <el-button link type="primary" size="small" @click="openRewrite('teachingPurpose', '教学目的')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.teachingPurpose" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>知识目标（可测）</span>
                    <el-button link type="primary" size="small" @click="openRewrite('knowledgeGoals', '知识目标（可测）')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.knowledgeGoals" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>能力目标（可操作）</span>
                    <el-button link type="primary" size="small" @click="openRewrite('abilityGoals', '能力目标（可操作）')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.abilityGoals" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>素质目标（可观察）</span>
                    <el-button link type="primary" size="small" @click="openRewrite('qualityGoals', '素质目标（可观察）')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.qualityGoals" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
            </div>
          </el-tab-pane>

          <el-tab-pane label="3. 重难点 / 方法 / 资源" name="resources">
            <div class="stack-form">
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>教学重点与难点</span>
                    <el-button link type="primary" size="small" @click="openRewrite('keyPoints', '教学重点与难点')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.keyPoints" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>教学方法</span>
                    <el-button link type="primary" size="small" @click="openRewrite('teachingMethods', '教学方法')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.teachingMethods" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
              <el-form-item>
                <template #label>
                  <span class="field-label-row">
                    <span>教学资源</span>
                    <el-button link type="primary" size="small" @click="openRewrite('teachingResources', '教学资源')">AI 改写</el-button>
                  </span>
                </template>
                <el-input v-model="form.teachingResources" type="textarea" :autosize="{ minRows: 3, maxRows: 16 }" />
              </el-form-item>
            </div>
          </el-tab-pane>

          <el-tab-pane label="4. 八步流程" name="flow">
            <div class="minutes-summary">
              <span>已分配时长：<strong>{{ allocatedMinutes }}</strong> 分钟</span>
              <span>参考总时长（{{ form.plannedHours }} 学时 × 45）：<strong>{{ targetMinutes }}</strong> 分钟</span>
              <span
                class="delta-pill"
                :class="Math.abs(durationDelta) <= 5 ? 'is-ok' : durationDelta > 0 ? 'is-over' : 'is-under'"
              >
                {{ durationDelta === 0 ? '恰好匹配' : durationDelta > 0 ? `超时 ${durationDelta}m` : `差 ${Math.abs(durationDelta)}m` }}
              </span>
            </div>

            <div class="steps-list">
              <article v-for="def in STEP_DEFS" :key="def.key" class="step-card">
                <header class="step-card-head">
                  <h4>{{ def.label }}</h4>
                  <div class="step-head-actions">
                    <el-button
                      link
                      type="primary"
                      size="small"
                      @click="openRewrite(`activityFlow.${def.key}`, def.label)"
                    >
                      AI 改写
                    </el-button>
                    <div class="step-min-input">
                      <span>预计</span>
                      <el-input-number v-model="steps[def.key].minutes" :min="0" :max="180" size="small" />
                      <span>分钟</span>
                    </div>
                  </div>
                </header>
                <el-input
                  v-model="steps[def.key].mainContent"
                  type="textarea"
                  :autosize="{ minRows: 2, maxRows: 12 }"
                  :placeholder="def.placeholder"
                />
                <div v-if="def.key !== 'reflection'" class="step-sub-grid">
                  <el-input
                    v-model="steps[def.key].teacherActivity"
                    type="textarea"
                    :autosize="{ minRows: 2, maxRows: 10 }"
                    placeholder="教师活动"
                  />
                  <el-input
                    v-model="steps[def.key].studentActivity"
                    type="textarea"
                    :autosize="{ minRows: 2, maxRows: 10 }"
                    placeholder="学生活动"
                  />
                </div>
                <el-input
                  v-if="def.key !== 'reflection'"
                  v-model="steps[def.key].evidence"
                  placeholder="学习证据 / 可检查产物（如截图、评分表、答题记录）"
                  size="small"
                />
              </article>
            </div>
          </el-tab-pane>
        </el-tabs>
      </section>

      <!-- 右侧校验与评分面板 -->
      <aside class="studio-side">
        <section class="side-card">
          <div class="side-head">
            <div class="side-title-group">
              <h3>结构自检分</h3>
              <span class="rule-badge">规则初评 · 非终审</span>
            </div>
            <strong class="score-num">{{ score ? score.score : '—' }}</strong>
          </div>
          <p v-if="!score" class="muted">点击上方「校验与评分」或套用样例后显示得分。</p>
          <div v-else class="dim-list">
            <div v-for="dim in score.dimensions ?? []" :key="dim.id ?? dim.key ?? dim.name" class="dim-item">
              <div class="dim-row">
                <span>{{ dim.name ?? dim.label ?? dim.id ?? dim.key }}</span>
                <span>{{ dim.score ?? 0 }} / {{ dim.weight ?? dim.maxScore ?? 25 }}</span>
              </div>
              <el-progress
                :percentage="Math.round(((dim.score ?? 0) / (dim.weight || dim.maxScore || 25)) * 100)"
                :show-text="false"
                :stroke-width="6"
              />
              <p
                v-if="(dim.reasons ?? dim.deductions ?? []).length"
                class="dim-reason"
              >
                {{ (dim.reasons ?? dim.deductions ?? []).join('；') }}
              </p>
            </div>
            <p v-if="score.score >= 95" class="nearest-sample">
              规则项已全部命中；教学深度、内容准确性与闭环质量仍需对抗审校或人工把关。
            </p>
            <p v-if="score.nearestSample?.file" class="nearest-sample">
              <template v-if="(score.nearestSample.overlap ?? 0) >= 0.05">
                最接近样例：{{ score.nearestSample.file }}（相似度 {{ Math.round((score.nearestSample.overlap ?? 0) * 100) }}%）
              </template>
              <template v-else>
                跨学科课题：库内暂无高相似样例（{{ score.nearestSample.file }} 相似度 &lt;5%）
              </template>
            </p>
          </div>
        </section>

        <section class="side-card">
          <div class="side-head">
            <h3>校标校验</h3>
            <el-tag v-if="validation" :type="isValid ? 'success' : 'warning'" size="small">
              {{ isValid ? '通过' : `${issuesList.length} 项待改` }}
            </el-tag>
          </div>
          <p v-if="!validation" class="muted">保存前建议执行一次校标校验。</p>
          <p v-else-if="isValid" class="ok-text">结构完整，可直接保存为新版本并在预览页查看仿真校标纸面。</p>
          <ul v-else class="issue-list">
            <li v-for="(item, idx) in issuesList" :key="idx">
              <strong>{{ resolveFieldLabel(item.field || item.path || '') || item.code || '待完善项' }}</strong>：{{ formatFieldText(item.message, item.field || item.path || '') }}
              <el-button
                v-if="item.field || item.path"
                link
                type="primary"
                size="small"
                class="issue-jump"
                @click="jumpToIssue(item.field || item.path || '')"
              >
                去修改
              </el-button>
            </li>
          </ul>
        </section>
      </aside>
    </div>

    <!-- AI 起草弹窗 -->
    <el-dialog v-model="aiDialogOpen" title="AI 智能起草教案" width="520px">
      <p class="dialog-hint">
        {{ hasLlmReady
          ? '将调用已配置的 OpenAI 兼容模型生成完整三维目标与八步流程初稿。'
          : '当前未配置 LLM API Key。点击「开始起草」会自动降级为选中的样例或校标骨架；你也可以先点「AI 设置」填入密钥。' }}
      </p>
      <el-form label-position="top">
        <el-form-item label="当前课题">
          <el-input v-model="form.contentTitle" placeholder="例如：Excel 函数综合练习" />
        </el-form-item>
        <el-form-item label="补充要求（学情 / 重点任务 / 实训环境 / 考核方式）">
          <el-input
            v-model="extraRequirements"
            type="textarea"
            :rows="4"
            placeholder="例如：中职一年级计算机班，学生打字较慢；本课重点练习 VLOOKUP 与 IF 嵌套，机房断网环境下完成实操并截图提交。"
          />
        </el-form-item>
      </el-form>
      <div v-if="generating" class="ai-progress-box">
        <div class="ai-progress-head">
          <span>正在生成教案初稿…</span>
          <span class="ai-elapsed">已耗时 {{ aiElapsed }}s</span>
        </div>
        <el-progress :percentage="aiProgressPercent" :stroke-width="8" :show-text="false" striped striped-flow />
        <ul class="ai-stage-list">
          <li
            v-for="(stage, idx) in AI_STAGES"
            :key="stage.label"
            :class="{ 'is-done': idx < aiCurrentStageIndex, 'is-active': idx === aiCurrentStageIndex }"
          >
            {{ idx < aiCurrentStageIndex ? '✓' : idx === aiCurrentStageIndex ? '●' : '○' }} {{ stage.label }}
          </li>
        </ul>
      </div>
      <template #footer>
        <el-button :disabled="generating" @click="aiConfigOpen = true">AI 设置</el-button>
        <el-button :disabled="generating" @click="aiDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="generating" @click="runAiGenerate">
          {{ generating ? `生成中（${aiElapsed}s）` : '开始起草' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- AI 参数设置弹窗 -->
    <el-dialog v-model="aiConfigOpen" title="AI 接口配置（OpenAI 兼容）" width="500px">
      <p class="dialog-hint">
        服务端默认状态：{{ aiStatus.configured ? `已配置（${aiStatus.model}）` : '未配置' }}。
        此处填写的参数仅保存在当前浏览器 <code>sessionStorage</code>，不会写入数据库或审计日志。
      </p>
      <el-form label-position="top">
        <el-form-item label="Base URL（例如 https://api.deepseek.com/v1）">
          <el-input v-model="llmOverride.baseUrl" placeholder="https://api.deepseek.com/v1" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="llmOverride.apiKey" type="password" show-password placeholder="sk-..." />
        </el-form-item>
        <el-form-item label="Model 名称">
          <el-input v-model="llmOverride.model" placeholder="deepseek-chat / qwen-plus / gpt-4o-mini" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="aiConfigOpen = false">取消</el-button>
        <el-button type="primary" @click="saveLlmConfig">保存到当前会话</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="rewriteDialogOpen"
      :title="`AI 单字段改写 · ${rewriteFieldLabel}`"
      width="min(640px, 94vw)"
    >
      <p class="dialog-hint">
        目标内容：<strong>{{ rewriteFieldLabel }}</strong>。AI 只会修订这一项，不会改动其他字段。
      </p>
      <el-form label-position="top">
        <el-form-item label="修改要求">
          <el-input
            v-model="rewriteInstruction"
            type="textarea"
            :rows="3"
            placeholder="例如：写得更具体、可考核，补充学生可检查的产物"
          />
        </el-form-item>
      </el-form>
      <AiProgressBox
        :active="rewriteLoading"
        title="正在生成单字段修订建议…"
        :stages="REWRITE_STAGES"
        :elapsed="rewriteElapsed"
      />
      <div v-if="rewriteResult" class="rewrite-diff">
        <div class="rewrite-col">
          <h4>修改前</h4>
          <pre>{{ formatPreviewValue(rewriteResult.before) || '（空）' }}</pre>
        </div>
        <div class="rewrite-col rewrite-col--after">
          <h4>AI 建议新值</h4>
          <pre>{{ formatPreviewValue(rewriteResult.after) }}</pre>
        </div>
        <p v-if="rewriteResult.rationale" class="rewrite-rationale">
          修订说明：{{ rewriteResult.rationale }}
        </p>
      </div>
      <template #footer>
        <el-button :disabled="rewriteLoading" @click="rewriteDialogOpen = false">取消</el-button>
        <el-button :loading="rewriteLoading" @click="submitRewrite">
          {{ rewriteLoading ? `改写中（${rewriteElapsed}s）` : rewriteResult ? '重新生成' : '生成建议' }}
        </el-button>
        <el-button
          v-if="rewriteResult"
          type="primary"
          :disabled="rewriteLoading"
          @click="applyRewrite"
        >
          采纳到表单
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.studio-page {
  gap: 16px;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 6px 2px 2px;
  border: 0;
  border-radius: var(--lpp-radius-tag);
  background: transparent;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.back-link:hover {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
}

.studio-meta {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.studio-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 8px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface-2);
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.studio-chip.is-ready {
  border-color: color-mix(in srgb, var(--lpp-success) 24%, var(--lpp-surface));
  background: var(--lpp-success-soft);
  color: var(--lpp-success);
}

.studio-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.quickstart-bar {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
}

.qs-left {
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  align-items: center;
  flex-wrap: nowrap;
  gap: 8px;
}

.qs-sample-select {
  flex: 1 1 140px;
  min-width: 0;
  max-width: 320px;
}

.qs-divider {
  flex: 0 0 auto;
  width: 1px;
  height: 20px;
  background: var(--lpp-border);
}

.qs-right {
  flex: 0 0 auto;
}

.studio-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 290px;
  gap: 20px;
  align-items: start;
}

.editor-panel {
  padding: 16px 20px 24px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}

.stack-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.stack-form :deep(.el-form-item) {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 4px;
  margin-bottom: 6px;
}

.stack-form :deep(.el-form-item__label) {
  justify-content: flex-start;
  width: auto;
  height: auto;
  padding: 0;
  line-height: 1.4;
}

.minutes-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  padding: 10px 14px;
  margin-bottom: 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
  font-size: var(--lpp-font-sm);
}

.delta-pill {
  padding: 2px 10px;
  border-radius: 999px;
  font-size: var(--lpp-font-xs);
  font-family: var(--lpp-font-numeric);
  font-variant-numeric: tabular-nums;
}

.is-ok { background: var(--lpp-success-soft); color: var(--lpp-success); border: 1px solid color-mix(in srgb, var(--lpp-success) 24%, var(--lpp-surface)); }
.is-under { background: var(--lpp-warning-soft); color: var(--lpp-warning); border: 1px solid color-mix(in srgb, var(--lpp-warning) 26%, var(--lpp-surface)); }
.is-over { background: var(--lpp-danger-soft); color: var(--lpp-danger); border: 1px solid color-mix(in srgb, var(--lpp-danger) 24%, var(--lpp-surface)); }

.steps-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.step-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: 0 1px 2px rgba(30, 42, 36, 0.04);
}

.step-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.step-card-head h4 {
  margin: 0;
  font-size: var(--lpp-font-base);
  color: var(--lpp-text);
}

.step-min-input {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

.step-sub-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.studio-side {
  position: sticky;
  top: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.side-card {
  padding: 14px 16px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
}

.side-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}

.side-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
}

.score-num {
  font-size: 22px;
  color: var(--lpp-accent);
}

.dim-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.dim-row {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  margin-bottom: 4px;
}

.dim-reason {
  margin: 4px 0 0;
  font-size: var(--lpp-font-xs);
  line-height: 1.45;
  color: var(--lpp-warning);
}

.nearest-sample {
  margin: 6px 0 0;
  padding-top: 8px;
  border-top: 1px dashed var(--lpp-border);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
  color: var(--lpp-text-muted);
}

.side-title-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rule-badge {
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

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

.issue-list {
  margin: 0;
  padding-left: 16px;
  font-size: var(--lpp-font-xs);
  line-height: 1.55;
  color: var(--lpp-warning);
}

.issue-jump {
  margin-left: 4px;
  padding: 0;
  height: auto;
  font-size: var(--lpp-font-xs);
}

.ok-text {
  margin: 0;
  font-size: var(--lpp-font-sm);
  color: var(--lpp-success);
}

.dialog-hint {
  margin: 0 0 12px;
  font-size: var(--lpp-font-sm);
  color: var(--lpp-text-muted);
  line-height: 1.55;
}

.field-label-row {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.step-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.rewrite-diff {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 8px;
}

.rewrite-col {
  padding: 10px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface-2);
}

.rewrite-col--after {
  border-color: color-mix(in srgb, var(--lpp-success) 35%, var(--lpp-border));
  background: var(--lpp-success-soft);
}

.rewrite-col h4 {
  margin: 0 0 6px;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-text-muted);
}

.rewrite-col pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: var(--lpp-font-xs);
  line-height: 1.55;
  color: var(--lpp-text);
  max-height: 220px;
  overflow: auto;
}

.rewrite-rationale {
  grid-column: 1 / -1;
  margin: 0;
  font-size: var(--lpp-font-xs);
  color: var(--lpp-primary);
}

@media (max-width: 1080px) {
  .studio-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .studio-side {
    position: static;
  }
  .form-grid,
  .step-sub-grid {
    grid-template-columns: 1fr;
  }
}
</style>
