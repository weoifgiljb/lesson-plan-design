<script setup lang="ts">
import { computed } from 'vue'
import type { PlanDetail } from '@/api/models'
import { formatDateTime } from '@/utils/datetime'
import { reviewStatusLabel } from '@/utils/labels'
import { taskDraftKind } from '@/utils/task-draft'

const props = defineProps<{
  detail: PlanDetail
}>()

const STEP_DEFS = [
  { key: 'introduction', label: '一、复习与导入', color: '#3b82f6' },
  { key: 'learningGoals', label: '二、明确学习目标', color: '#06b6d4' },
  { key: 'knowledgeLearning', label: '三、知识学习', color: '#8b5cf6' },
  { key: 'taskImplementation', label: '四、工作任务实施', color: '#10b981' },
  { key: 'assessment', label: '五、课程考核', color: '#f59e0b' },
  { key: 'summary', label: '六、课堂小结', color: '#6366f1' },
  { key: 'homework', label: '七、布置作业', color: '#ec4899' },
  { key: 'reflection', label: '八、教学反思', color: '#64748b' },
] as const

interface ActivityRow {
  key: string
  label: string
  color: string
  mainContent: string
  teacherActivity: string
  studentActivity: string
  minutes: number | null
  evidence: string
}

const plan = computed(() => props.detail.plan)
const draft = computed(() => taskDraftKind(props.detail))
const rawContent = computed<Record<string, unknown>>(() => {
  if (draft.value === 'legacy') return {}
  return (props.detail.currentVersion?.content ?? {}) as Record<string, unknown>
})

function textOf(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value.trim()
  if (Array.isArray(value)) return value.map((item) => textOf(item)).filter(Boolean).join('\n')
  if (typeof value === 'object') {
    const rec = value as Record<string, unknown>
    return textOf(rec.mainContent ?? rec.text ?? rec.content ?? '')
  }
  return String(value)
}

function fieldOf(key: string, fallback = '—'): string {
  const val = rawContent.value[key]
  const text = textOf(val)
  return text || fallback
}

const schoolTitle = computed(() => fieldOf('school', '东莞经贸学校'))
const plannedHours = computed(() => {
  const num = Number(rawContent.value.plannedHours)
  return Number.isFinite(num) && num > 0 ? num : 2
})
const targetMinutes = computed(() => plannedHours.value * 45)

function normalizeStep(key: string, label: string, color: string): ActivityRow {
  const flow = rawContent.value.activityFlow
  const rec = flow && typeof flow === 'object' && !Array.isArray(flow) ? (flow as Record<string, unknown>) : {}
  const raw = rec[key]
  if (Array.isArray(raw)) {
    let mins = 0
    let hasMin = false
    const mainParts: string[] = []
    const teacherParts: string[] = []
    const studentParts: string[] = []
    const evidenceParts: string[] = []
    for (const item of raw) {
      if (item && typeof item === 'object') {
        const entry = item as Record<string, unknown>
        if (entry.mainContent) mainParts.push(textOf(entry.mainContent))
        if (entry.teacherActivity) teacherParts.push(textOf(entry.teacherActivity))
        if (entry.studentActivity) studentParts.push(textOf(entry.studentActivity))
        if (entry.evidence) evidenceParts.push(textOf(entry.evidence))
        const m = Number(entry.minutes)
        if (Number.isFinite(m) && m > 0) {
          mins += m
          hasMin = true
        }
      } else {
        const t = textOf(item)
        if (t) mainParts.push(t)
      }
    }
    return {
      key,
      label,
      color,
      mainContent: mainParts.join('\n') || '—',
      teacherActivity: teacherParts.join('\n') || '—',
      studentActivity: studentParts.join('\n') || '—',
      minutes: hasMin ? mins : null,
      evidence: evidenceParts.join('\n'),
    }
  }
  if (raw && typeof raw === 'object') {
    const entry = raw as Record<string, unknown>
    const m = Number(entry.minutes)
    return {
      key,
      label,
      color,
      mainContent: textOf(entry.mainContent ?? entry.content ?? entry.text) || '—',
      teacherActivity: textOf(entry.teacherActivity) || '—',
      studentActivity: textOf(entry.studentActivity) || '—',
      minutes: Number.isFinite(m) && m > 0 ? m : null,
      evidence: textOf(entry.evidence),
    }
  }
  return {
    key,
    label,
    color,
    mainContent: textOf(raw) || '—',
    teacherActivity: '—',
    studentActivity: '—',
    minutes: null,
    evidence: '',
  }
}

const steps = computed<ActivityRow[]>(() =>
  STEP_DEFS.map((def) => normalizeStep(def.key, def.label, def.color)),
)
const flowRows = computed(() => steps.value.filter((s) => s.key !== 'reflection'))
const reflectionStep = computed(() => steps.value.find((s) => s.key === 'reflection'))

const allocatedMinutes = computed(() =>
  steps.value.reduce((sum, s) => sum + (s.minutes ?? 0), 0),
)
const hasMinutes = computed(() => allocatedMinutes.value > 0)
const durationDelta = computed(() => allocatedMinutes.value - targetMinutes.value)
const durationStatus = computed(() => {
  if (!hasMinutes.value) return { label: '暂未填写各环节时长', tone: 'muted' as const }
  if (Math.abs(durationDelta.value) <= 5) return { label: `节奏匹配（${allocatedMinutes.value} / ${targetMinutes.value} 分钟）`, tone: 'ok' as const }
  if (durationDelta.value < 0) return { label: `偏少 ${Math.abs(durationDelta.value)} 分钟（${allocatedMinutes.value} / ${targetMinutes.value}）`, tone: 'warn' as const }
  return { label: `超时 ${durationDelta.value} 分钟（${allocatedMinutes.value} / ${targetMinutes.value}）`, tone: 'danger' as const }
})

const shortHash = computed(() => {
  const h = plan.value.planHash || ''
  return h.length > 12 ? h.slice(0, 12) : h || '—'
})
</script>

<template>
  <div class="paper-wrap">
    <!-- 课时时间轴（预览辅助条，打印时自动隐藏） -->
    <section class="timeline-bar no-print" aria-label="课时时长分布">
      <div class="timeline-head">
        <span class="timeline-title">课时时长分布</span>
        <span class="timeline-badge" :class="`tone-${durationStatus.tone}`">
          {{ durationStatus.label }}
        </span>
      </div>
      <div v-if="hasMinutes" class="timeline-track" role="img" :aria-label="`已分配 ${allocatedMinutes} 分钟`">
        <div
          v-for="step in steps.filter((s) => (s.minutes ?? 0) > 0)"
          :key="step.key"
          class="timeline-segment"
          :style="{
            width: `${Math.max(4, ((step.minutes ?? 0) / Math.max(allocatedMinutes, targetMinutes)) * 100)}%`,
            background: step.color,
          }"
          :title="`${step.label}：${step.minutes} 分钟`"
        >
          <span>{{ step.minutes }}m</span>
        </div>
      </div>
      <div v-if="hasMinutes" class="timeline-legend">
        <span v-for="step in steps.filter((s) => (s.minutes ?? 0) > 0)" :key="step.key" class="legend-item">
          <i :style="{ background: step.color }" />
          {{ step.label.replace(/^.+、/, '') }} {{ step.minutes }}分
        </span>
      </div>
    </section>

    <!-- A4 仿真校标纸面 -->
    <article class="a4-sheet" aria-label="校标教案纸面预览">
      <header id="sec-meta" class="sheet-header">
        <p class="sheet-school">{{ schoolTitle }}</p>
        <h1 class="sheet-title">教 案 首 页</h1>
        <p class="sheet-subtitle">{{ plan.contentTitle }}</p>
        <div class="sheet-status-row no-print">
          <span>版本：v{{ plan.versionNo }}</span>
          <span>状态：{{ reviewStatusLabel(plan.reviewStatus) }}</span>
          <span>入库：{{ formatDateTime(plan.versionCreatedAt) }}</span>
        </div>
      </header>

      <p v-if="draft" class="draft-banner">
        {{ draft === 'legacy'
          ? '旧版占位模板可能包含其他课程样例，已隐藏样例内容；可点击上方「编辑新版本」重新生成或完善。'
          : '当前为占位模板，尚未完善教学正文；可点击上方「编辑新版本」进入工作台使用样例套用或 AI 起草。' }}
      </p>

      <!-- 元信息网格表 -->
      <table class="meta-grid">
        <tbody>
          <tr>
            <th>课程名称</th>
            <td>{{ plan.course }}</td>
            <th>学年 / 学期</th>
            <td>{{ fieldOf('academicYear', '待填写') }} · 第 {{ fieldOf('semester', '1') }} 学期</td>
          </tr>
          <tr>
            <th>教研组</th>
            <td>{{ fieldOf('teachingGroup', '待填写') }}</td>
            <th>教案编号</th>
            <td>{{ fieldOf('planNumber', '—') }}</td>
          </tr>
          <tr>
            <th>任课教师</th>
            <td>{{ fieldOf('teacher', plan.teacher || '待填写') }}</td>
            <th>授课日期</th>
            <td>{{ fieldOf('teachDate', '待填写') }}</td>
          </tr>
          <tr>
            <th>教学对象</th>
            <td>{{ fieldOf('teachingObject', '待填写') }}</td>
            <th>周次 / 课次 / 学时</th>
            <td>第 {{ plan.week }} 周 第 {{ plan.session }} 次 · {{ plannedHours }} 学时</td>
          </tr>
          <tr>
            <th>教学内容标题</th>
            <td colspan="3" class="cell-strong">{{ plan.contentTitle }}</td>
          </tr>
          <tr v-if="rawContent.contentDetail && !draft">
            <th>内容补充</th>
            <td colspan="3" class="pre-wrap">{{ fieldOf('contentDetail') }}</td>
          </tr>
        </tbody>
      </table>

      <!-- 教学目的 -->
      <section id="sec-purpose" class="sheet-block">
        <h2 class="block-title">一、教学目的</h2>
        <p class="block-body pre-wrap">{{ fieldOf('teachingPurpose') }}</p>
      </section>

      <!-- 三维教学目标 -->
      <section id="sec-goals" class="sheet-block">
        <h2 class="block-title">二、三维教学目标</h2>
        <div class="goals-grid">
          <div class="goal-card">
            <h3 class="goal-head goal-knowledge">知识目标</h3>
            <p class="pre-wrap">{{ fieldOf('knowledgeGoals') }}</p>
          </div>
          <div class="goal-card">
            <h3 class="goal-head goal-ability">能力目标</h3>
            <p class="pre-wrap">{{ fieldOf('abilityGoals') }}</p>
          </div>
          <div class="goal-card">
            <h3 class="goal-head goal-quality">素质目标</h3>
            <p class="pre-wrap">{{ fieldOf('qualityGoals') }}</p>
          </div>
        </div>
      </section>

      <!-- 重难点 / 方法 / 资源 -->
      <section id="sec-resources" class="sheet-block">
        <table class="meta-grid">
          <tbody>
            <tr>
              <th>重点与难点</th>
              <td colspan="3" class="pre-wrap">{{ fieldOf('keyPoints') }}</td>
            </tr>
            <tr>
              <th>教学方法</th>
              <td class="pre-wrap">{{ fieldOf('teachingMethods') }}</td>
              <th>教学资源</th>
              <td class="pre-wrap">{{ fieldOf('teachingResources') }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- 八步教学流程四栏表 -->
      <section id="sec-flow" class="sheet-block">
        <h2 class="block-title">三、教学过程设计（八步流程）</h2>
        <table class="flow-table">
          <thead>
            <tr>
              <th class="col-step">教学环节</th>
              <th class="col-main">主要内容</th>
              <th class="col-teacher">教师活动</th>
              <th class="col-student">学生活动</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in flowRows" :id="`step-${row.key}`" :key="row.key">
              <td class="col-step">
                <div class="step-name">{{ row.label }}</div>
                <span v-if="row.minutes" class="step-minutes">{{ row.minutes }} 分钟</span>
              </td>
              <td class="col-main pre-wrap">
                <div>{{ row.mainContent }}</div>
                <div v-if="row.evidence" class="evidence-tag">
                  <strong>佐证：</strong>{{ row.evidence }}
                </div>
              </td>
              <td class="col-teacher pre-wrap">{{ row.teacherActivity }}</td>
              <td class="col-student pre-wrap">{{ row.studentActivity }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- 教学反思 -->
      <section id="sec-reflection" class="sheet-block reflection-box">
        <h2 class="block-title">四、教学反思</h2>
        <p class="block-body pre-wrap">{{ reflectionStep?.mainContent || '课后根据学生实际达成情况记录亮点、不足与改进措施。' }}</p>
      </section>

      <!-- 纸面页脚 -->
      <footer class="sheet-footer">
        <span>{{ schoolTitle }} · {{ plan.course }}</span>
        <span>v{{ plan.versionNo }} · hash: {{ shortHash }}</span>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.paper-wrap {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.timeline-bar {
  padding: 14px 18px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
}

.timeline-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.timeline-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--lpp-ink);
}

.timeline-badge {
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 999px;
}

.tone-ok {
  background: rgba(16, 185, 129, 0.14);
  color: #047857;
}

.tone-warn {
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}

.tone-danger {
  background: rgba(239, 68, 68, 0.14);
  color: #b91c1c;
}

.tone-muted {
  background: rgba(100, 116, 139, 0.12);
  color: #475569;
}

.timeline-track {
  display: flex;
  height: 22px;
  border-radius: 6px;
  overflow: hidden;
  background: #f1f5f9;
}

.timeline-segment {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  min-width: 24px;
  border-right: 1px solid rgba(255, 255, 255, 0.35);
}

.timeline-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--lpp-muted);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.legend-item i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

/* A4 仿真纸张 */
.a4-sheet {
  background: #fff;
  color: #1e293b;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  box-shadow: 0 8px 28px rgba(15, 23, 42, 0.08);
  padding: 36px 40px;
  font-family: 'Songti SC', 'SimSun', 'Noto Serif SC', Georgia, serif;
  line-height: 1.65;
}

.sheet-header {
  text-align: center;
  margin-bottom: 20px;
  padding-bottom: 14px;
  border-bottom: 2px solid #0f172a;
}

.sheet-school {
  margin: 0;
  font-size: 14px;
  letter-spacing: 0.2em;
  color: #334155;
}

.sheet-title {
  margin: 6px 0 4px;
  font-size: 24px;
  letter-spacing: 0.3em;
  font-weight: 700;
  color: #0f172a;
}

.sheet-subtitle {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #1e3a8a;
}

.sheet-status-row {
  margin-top: 10px;
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 16px;
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 12px;
  color: #64748b;
}

.draft-banner {
  margin: 0 0 16px;
  padding: 10px 14px;
  border-left: 3px solid #f59e0b;
  background: #fffbeb;
  color: #92400e;
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 13px;
}

.meta-grid,
.flow-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  table-layout: fixed;
}

.meta-grid th,
.meta-grid td,
.flow-table th,
.flow-table td {
  border: 1px solid #334155;
  padding: 8px 10px;
  vertical-align: top;
  word-break: break-word;
}

.meta-grid th {
  width: 16%;
  background: #f8fafc;
  font-weight: 700;
  text-align: center;
  color: #0f172a;
}

.cell-strong {
  font-weight: 700;
}

.sheet-block {
  margin-top: 20px;
}

.block-title {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
  padding-left: 8px;
  border-left: 3px solid #1e3a8a;
}

.block-body {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  background: #fcfcfd;
  font-size: 13.5px;
}

.goals-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.goal-card {
  border: 1px solid #cbd5e1;
  padding: 10px 12px;
  background: #fcfcfd;
  font-size: 13px;
}

.goal-card p {
  margin: 0;
}

.goal-head {
  margin: 0 0 6px;
  font-size: 13px;
  font-weight: 700;
  padding-bottom: 4px;
  border-bottom: 1px dashed #cbd5e1;
}

.goal-knowledge { color: #1d4ed8; }
.goal-ability { color: #047857; }
.goal-quality { color: #7c3aed; }

.flow-table thead th {
  background: #f1f5f9;
  font-weight: 700;
  text-align: center;
}

.col-step { width: 17%; }
.col-main { width: 35%; }
.col-teacher { width: 24%; }
.col-student { width: 24%; }

.step-name {
  font-weight: 700;
  color: #0f172a;
}

.step-minutes {
  display: inline-block;
  margin-top: 6px;
  padding: 1px 6px;
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 11px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
}

.evidence-tag {
  margin-top: 8px;
  padding: 5px 8px;
  border-left: 2px solid #0284c7;
  background: #f0f9ff;
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 12px;
  color: #0c4a6e;
}

.reflection-box .block-body {
  min-height: 76px;
}

.sheet-footer {
  margin-top: 26px;
  padding-top: 10px;
  border-top: 1px solid #cbd5e1;
  display: flex;
  justify-content: space-between;
  font-family: system-ui, -apple-system, sans-serif;
  font-size: 11.5px;
  color: #64748b;
}

.pre-wrap {
  white-space: pre-wrap;
}

@media (max-width: 900px) {
  .a4-sheet {
    padding: 20px 16px;
  }
  .goals-grid {
    grid-template-columns: 1fr;
  }
}

@media print {
  .no-print {
    display: none !important;
  }
  .a4-sheet {
    border: none;
    box-shadow: none;
    padding: 0;
  }
}
</style>
