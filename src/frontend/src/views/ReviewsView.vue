<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'

import { listReviews, getReview, runAiReview, type ReviewQuery } from '@/api/reviews'
import { listPlans } from '@/api/plans'
import type { Finding, PlanListItem, ReviewDetail, ReviewListItem } from '@/api/models'
import { useApiRequest } from '@/composables/useApiRequest'
import { useMeta } from '@/composables/useMeta'
import AiProgressBox, { type AiStage } from '@/components/AiProgressBox.vue'
import AppIcon from '@/components/AppIcon.vue'
import PaginationBar from '@/components/PaginationBar.vue'
import StatusTag from '@/components/StatusTag.vue'
import StatePanel from '@/components/StatePanel.vue'
import { copyText } from '@/utils/clipboard'
import { formatDateTime } from '@/utils/datetime'
import { formatFieldText, resolveFieldLabel } from '@/utils/field-labels'
import { reviewModeLabel } from '@/utils/labels'

const router = useRouter()
const ALL_FILTER = '__all__'
const LLM_STORAGE_KEY = 'lpp_studio_llm_override'

const filters = reactive({
  status: ALL_FILTER,
  severity: ALL_FILTER,
  q: '',
  page: 1,
  pageSize: 20,
})

const query = computed<ReviewQuery>(() => {
  const payload: ReviewQuery = { page: filters.page, pageSize: filters.pageSize }
  if (filters.status && filters.status !== ALL_FILTER) payload.status = filters.status
  if (filters.severity && filters.severity !== ALL_FILTER) payload.severity = filters.severity
  const trimmedQ = filters.q.trim()
  if (trimmedQ) payload.q = trimmedQ
  return payload
})

const { data, loading, error, load } = useApiRequest(() => listReviews(query.value), {
  immediate: true,
})

const rows = computed<ReviewListItem[]>(() => data.value?.items ?? [])
const total = computed(() => data.value?.total ?? 0)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / filters.pageSize)))

// 审查状态以后端 report_rules.ALLOWED_STATUS 为准（6 态）；
// 原来用的 blocked/waived 后端从不产生，点筛选永远 0 行。
const { meta, loadMeta } = useMeta()
void loadMeta()
const REVIEW_STATUS_OPTIONS = computed(() =>
  (meta.value?.reviewStatuses ?? []).map((item) => ({ value: item.code, label: item.label })),
)

const statusOptions = computed(() => [
  { value: ALL_FILTER, label: '全部状态' },
  ...REVIEW_STATUS_OPTIONS.value,
])

const severityOptions = [
  { value: ALL_FILTER, label: '全部级别' },
  { value: 'blocker', label: '阻断' },
  { value: 'major', label: '主要' },
  { value: 'minor', label: '次要' },
]

watch(
  () => [filters.status, filters.severity, filters.q],
  () => {
    filters.page = 1
  },
)

watch(query, () => {
  void load()
})

function openPlan(row: ReviewListItem): void {
  void router.push(`/plans/${row.planId}`)
}

function reviewRowClass({ row }: { row: ReviewListItem }): string {
  if (row.status === 'needs_repair' || row.status === 'structure_invalid') return 'review-row--attention'
  if (row.status === 'passed') return 'review-row--passed'
  return ''
}

// 按钮态只是乐观提示；真正的导出许可仍由 export_service 门禁判定。
const EXPORT_DISABLED_REASON = '仅通过类状态且证据链完整时可点导出；最终以导出结果为准'

function canExport(row: ReviewListItem): boolean {
  return Boolean(row.exportable && row.planVersionId)
}

async function copyId(value: number | undefined, label: string): Promise<void> {
  if (!value) return
  const copied = await copyText(value)
  if (copied) sealSuccess(`${label} 已复制：${value}`)
  else ElMessage.error('复制失败，请手动选择文本复制')
}

function copyPlanId(row: ReviewListItem): void {
  void copyId(row.planId, '教案 ID')
}

function copyVersionId(row: ReviewListItem): void {
  void copyId(row.planVersionId, '版本 ID')
}

function goExport(row: ReviewListItem): void {
  if (!canExport(row)) return
  void router.push({ path: '/exports', query: { planVersionId: String(row.planVersionId) } })
}

const scrollRef = ref<HTMLElement | null>(null)

const drawerOpen = ref(false)
const reviewLoading = ref(false)
const reviewError = ref('')
const reviewDetail = ref<ReviewDetail | null>(null)

const SEVERITY_LABELS: Record<string, string> = {
  blocker: '阻断',
  major: '主要',
  minor: '次要',
}

function severityLabel(severity: string): string {
  return SEVERITY_LABELS[severity] ?? severity
}

function findingTone(finding: Finding): string {
  return finding.status === 'open' ? 'open' : 'closed'
}

async function openReview(row: ReviewListItem): Promise<void> {
  drawerOpen.value = true
  reviewLoading.value = true
  reviewError.value = ''
  reviewDetail.value = null
  try {
    reviewDetail.value = await getReview(row.reviewId)
  } catch (caught) {
    reviewError.value = caught instanceof Error ? caught.message : '批注加载失败'
  } finally {
    reviewLoading.value = false
  }
}

const runDialogOpen = ref(false)
const planOptions = ref<PlanListItem[]>([])
const planOptionsLoading = ref(false)
const selectedPlanId = ref<number | null>(null)
const runningReview = ref(false)
const reviewElapsed = ref(0)
let reviewTimer: ReturnType<typeof setInterval> | null = null

const REVIEW_STAGES: AiStage[] = [
  { at: 0, label: '读取目标教案版本与校标结构' },
  { at: 3, label: '执行硬规则结构校验与哈希计算' },
  { at: 8, label: '调用 AI 模型开展独立审校与反例检索' },
  { at: 20, label: '整理问题证据链与定位字段' },
  { at: 34, label: '写入审查记录并更新证据状态' },
]

function startReviewTimer(): void {
  stopReviewTimer()
  reviewElapsed.value = 0
  reviewTimer = setInterval(() => {
    reviewElapsed.value += 1
  }, 1000)
}

function stopReviewTimer(): void {
  if (reviewTimer !== null) {
    clearInterval(reviewTimer)
    reviewTimer = null
  }
}

function readSessionLlm(): { baseUrl: string; apiKey: string; model: string } | null {
  try {
    const raw = window.sessionStorage.getItem(LLM_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { baseUrl?: string; apiKey?: string; model?: string }
    if (!parsed.baseUrl && !parsed.apiKey && !parsed.model) return null
    return {
      baseUrl: parsed.baseUrl ?? '',
      apiKey: parsed.apiKey ?? '',
      model: parsed.model ?? '',
    }
  } catch {
    return null
  }
}

async function openRunReviewDialog(): Promise<void> {
  runDialogOpen.value = true
  planOptionsLoading.value = true
  try {
    const page = await listPlans({ page: 1, pageSize: 50 })
    planOptions.value = page.items ?? []
    if (!selectedPlanId.value && planOptions.value.length > 0) {
      selectedPlanId.value = planOptions.value[0].planId
    }
  } catch (caught) {
    ElMessage.error(caught instanceof Error ? caught.message : '加载教案列表失败')
  } finally {
    planOptionsLoading.value = false
  }
}

async function submitAiReview(): Promise<void> {
  if (!selectedPlanId.value) {
    ElMessage.warning('请先选择一份要审查的教案')
    return
  }
  runningReview.value = true
  startReviewTimer()
  try {
    const result = await runAiReview({
      planId: selectedPlanId.value,
      llm: readSessionLlm(),
    })
    runDialogOpen.value = false
    if (result.fallback && result.warning) {
      ElMessage.warning(result.warning)
    } else {
      sealSuccess('AI 审查完成，已生成审查记录')
    }
    await load()
    reviewDetail.value = result
    reviewError.value = ''
    drawerOpen.value = true
  } catch (caught) {
    ElMessage.error(caught instanceof Error ? caught.message : '发起审查失败')
  } finally {
    stopReviewTimer()
    runningReview.value = false
  }
}

function goPlans(): void {
  void router.push('/plans')
}

function repairFindingInStudio(finding: Finding): void {
  const planId = reviewDetail.value?.review.planId
  if (!planId) return
  const field = finding.affectedPaths?.[0] ?? ''
  const hint = formatFieldText(finding.repair || finding.hypothesis || '', field)
  drawerOpen.value = false
  void router.push({
    path: '/studio',
    query: {
      planId: String(planId),
      ...(field ? { field } : {}),
      ...(hint ? { hint } : {}),
    },
  })
}
</script>

<template>
  <section class="reviews">
    <header class="reviews-head">
      <div class="head__title">
        <h1>审查中心</h1>
        <el-tooltip content="按状态与级别筛选，点行查看证据链。" placement="top" :show-after="120">
          <button type="button" class="tip-icon" aria-label="审查中心说明">
            <AppIcon name="info" :size="14" />
          </button>
        </el-tooltip>
      </div>
      <div class="filters">
        <el-input
          v-model="filters.q"
          class="filter filter--search"
          placeholder="搜索课题 / 课程 / 教师"
          clearable
          aria-label="搜索审查记录"
        />
        <el-select v-model="filters.status" class="filter" aria-label="按审查状态筛选">
          <el-option
            v-for="option in statusOptions"
            :key="option.value"
            :value="option.value"
            :label="option.label"
          />
        </el-select>
        <el-select v-model="filters.severity" class="filter" aria-label="按问题级别筛选">
          <el-option
            v-for="option in severityOptions"
            :key="option.value"
            :value="option.value"
            :label="option.label"
          />
        </el-select>
        <el-button type="primary" size="small" @click="openRunReviewDialog">
          发起 AI 审查
        </el-button>
      </div>
    </header>

    <el-alert
      v-if="error"
      type="error"
      :closable="false"
      show-icon
      :title="error.message"
      :description="error.traceId ? `traceId: ${error.traceId}` : ''"
    />

    <div ref="scrollRef" class="table-wrap" v-loading="loading">
      <el-table
        v-if="rows.length"
        :data="rows"
        row-key="reviewId"
        :row-class-name="reviewRowClass"
        @row-click="openPlan"
      >
        <el-table-column label="课题" min-width="220">
          <template #default="{ row }">
            <span class="review-title">
              <strong>{{ row.contentTitle }}</strong>
              <span>{{ row.course }} · 第 {{ row.versionNo }} 稿</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="teacher" label="教师" width="110" />
        <el-table-column label="位置" width="140">
          <template #default="{ row }">
            第 {{ row.week }} 周 · 第 {{ row.session }} 次
          </template>
        </el-table-column>
        <el-table-column label="轮次" width="100">
          <template #default="{ row }">
            <span class="round-node"><i aria-hidden="true" />第 {{ row.round }} 轮</span>
          </template>
        </el-table-column>
        <el-table-column label="结论" width="130">
          <template #default="{ row }">
            <StatusTag :code="row.status" :status="row.status" />
          </template>
        </el-table-column>
        <el-table-column label="证据链" width="140">
          <template #default="{ row }">
            <span
              class="evidence-cell"
              :class="{ 'is-gap': !row.evidence.complete }"
              role="img"
              :aria-label="`证据 ${row.evidence.passed}/${row.evidence.total}${row.evidence.complete ? '' : '，不完整'}`"
            >
              <span class="evidence-dots" aria-hidden="true">
                <i v-for="index in row.evidence.total" :key="index" :class="{ 'is-passed': index <= row.evidence.passed }" />
              </span>
              {{ row.evidence.passed }} / {{ row.evidence.total }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="审查时间" width="190">
          <template #default="{ row }">
            <span :title="row.reviewedAt">{{ formatDateTime(row.reviewedAt) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="320" fixed="right">
          <template #default="{ row }">
            <div class="actions">
              <el-button link type="primary" size="small" @click.stop="openReview(row)">
                批注
              </el-button>
              <el-button link type="primary" size="small" @click.stop="copyPlanId(row)">
                复制教案 ID
              </el-button>
              <el-button
                v-if="row.planVersionId"
                link
                type="primary"
                size="small"
                @click.stop="copyVersionId(row)"
              >
                复制版本 ID
              </el-button>
              <el-tooltip
                :disabled="canExport(row)"
                :content="EXPORT_DISABLED_REASON"
                placement="top"
              >
                <span class="export-slot">
                  <el-button
                    link
                    type="primary"
                    size="small"
                    :disabled="!canExport(row)"
                    @click.stop="goExport(row)"
                  >
                    导出
                  </el-button>
                </span>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-else-if="!loading" class="empty-wrap">
        <StatePanel
          state="empty"
          title="暂无审查记录"
          description="可选择教案库中的教案发起 AI 审查，或从插件端导入审查契约包。"
          illustration="/illustrations/empty-reviews.jpg"
        />
        <div class="empty-actions">
          <el-button type="primary" @click="openRunReviewDialog">发起 AI 审查</el-button>
          <el-button @click="goPlans">去教案库查看</el-button>
        </div>
      </div>
    </div>

    <el-drawer v-model="drawerOpen" title="审查批注" size="min(540px, 94vw)" class="review-drawer">
      <div v-if="reviewLoading" class="drawer-state">加载中…</div>
      <div v-else-if="reviewError" class="drawer-state drawer-state--error">
        <p>{{ reviewError }}</p>
        <el-button type="primary" @click="drawerOpen = false">关闭</el-button>
      </div>
      <template v-else-if="reviewDetail">
        <header class="drawer-head">
          <div>
            <p class="drawer-kicker">第 {{ reviewDetail.review.round }} 轮 · {{ reviewDetail.review.teacher }}</p>
            <h2>{{ reviewDetail.review.contentTitle }}</h2>
            <p class="drawer-meta">
              {{ reviewDetail.review.course }} · 第 {{ reviewDetail.review.week }} 周第
              {{ reviewDetail.review.session }} 次
            </p>
          </div>
          <div class="drawer-stamp">
            <StatusTag :code="reviewDetail.review.status" :status="reviewDetail.review.status" />
          </div>
        </header>

        <section class="drawer-section" aria-label="轮次">
          <h3>轮次</h3>
          <ol class="round-timeline">
            <li class="is-current">
              <span class="round-dot" aria-hidden="true" />
              <div>
                <strong>第 {{ reviewDetail.review.round }} 轮</strong>
                <p>
                  {{ formatDateTime(reviewDetail.review.reviewedAt) }} ·
                  {{ reviewModeLabel(reviewDetail.review.reviewerMode) }}
                  <span v-if="reviewDetail.report?.reviewer"> · {{ reviewDetail.report.reviewer }}</span>
                </p>
                <p v-if="reviewDetail.report?.conclusion" class="drawer-conclusion">
                  {{ formatFieldText(String(reviewDetail.report.conclusion)) }}
                </p>
              </div>
            </li>
          </ol>
        </section>

        <section class="drawer-section" aria-label="问题">
          <h3>问题 {{ reviewDetail.findings.length }}</h3>
          <article
            v-for="finding in reviewDetail.findings"
            :key="finding.id"
            class="finding-card"
            :class="[`finding-card--${finding.severity}`, `is-${findingTone(finding)}`]"
          >
            <header>
              <span class="finding-severity">{{ severityLabel(finding.severity) }}</span>
              <StatusTag :code="finding.status" :status="finding.status" />
            </header>
            <p class="finding-title">{{ formatFieldText(finding.hypothesis || '未命名问题') }}</p>
            <p v-if="finding.repair" class="finding-repair">修复：{{ formatFieldText(finding.repair) }}</p>
            <p v-if="finding.evidence?.length" class="finding-meta">
              证据：{{ finding.evidence.map((item) => formatFieldText(item)).join('；') }}
            </p>
            <p v-if="finding.affectedPaths?.length" class="finding-meta">
              位置：{{ finding.affectedPaths.map((p) => resolveFieldLabel(p)).join('、') }}
            </p>
            <div v-if="finding.affectedPaths?.length" class="finding-actions">
              <el-button
                link
                type="primary"
                size="small"
                @click="repairFindingInStudio(finding)"
              >
                定位并 AI 修复此字段
              </el-button>
            </div>
          </article>
          <p v-if="!reviewDetail.findings.length" class="drawer-empty">
            <template v-if="reviewDetail.review.status === 'pending_reviewer'">
              未执行 AI 深度审校，当前仅通过硬规则校验。请在工作台「AI 配置」填入 API Key 后重新发起 AI 审查。
            </template>
            <template v-else>
              这一轮没有未关闭问题。可以回到教案详情查看证据链并决定是否导出。
            </template>
          </p>
        </section>

        <p class="drawer-note">如对某一项不满意，点「定位并 AI 修复此字段」可直达工作室单字段改写。</p>
      </template>
    </el-drawer>

    <el-dialog v-model="runDialogOpen" title="发起 AI 审查" width="min(480px, 92vw)">
      <p class="dialog-hint">
        选择一份教案的当前版本，系统会先执行硬规则校验，再调用已配置的 AI 模型生成结构化问题与证据链并入库。
      </p>
      <el-form label-position="top">
        <el-form-item label="目标教案">
          <el-select
            v-model="selectedPlanId"
            filterable
            style="width: 100%"
            :loading="planOptionsLoading"
            placeholder="请选择教案"
          >
            <el-option
              v-for="item in planOptions"
              :key="item.planId"
              :value="item.planId"
              :label="`${item.contentTitle}（${item.course} · 第${item.week}周第${item.session}次 · v${item.versionNo}）`"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <AiProgressBox
        :active="runningReview"
        title="正在执行 AI 独立审查…"
        :stages="REVIEW_STAGES"
        :elapsed="reviewElapsed"
      />
      <template #footer>
        <el-button :disabled="runningReview" @click="runDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="runningReview" @click="submitAiReview">
          {{ runningReview ? `审查中（${reviewElapsed}s）` : '开始审查' }}
        </el-button>
      </template>
    </el-dialog>

    <footer v-if="total > filters.pageSize" class="pager">
      <PaginationBar
        :page="filters.page"
        :page-size="filters.pageSize"
        :total="total"
        layout="prev, pager, next"
        @update:page="(next: number) => { filters.page = next }"
      />
    </footer>
  </section>
</template>

<style scoped>
.reviews {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.reviews-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  justify-content: space-between;
}

.reviews-head h1 {
  margin: 0 0 4px;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-xl);
  letter-spacing: 0.01em;
}

.lead {
  margin: 0;
  font-size: 13px;
  color: var(--lpp-text-muted);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.filter {
  width: 132px;
}

.filter--search {
  width: 196px;
}

.empty-wrap {
  padding-bottom: 24px;
}

.empty-actions {
  display: flex;
  justify-content: center;
  gap: 10px;
  margin-top: -8px;
}

.finding-actions {
  margin-top: 6px;
}

.dialog-hint {
  margin: 0 0 14px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
}

.filters :deep(.el-select__wrapper) {
  min-height: 32px;
  background: var(--lpp-surface);
}

.table-wrap {
  min-height: 240px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
  overflow: hidden;
}

.table-wrap :deep(.el-table th.el-table__cell) {
  height: 38px;
  border-bottom: 2px double var(--lpp-border-strong);
  background: var(--lpp-surface-2);
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  font-weight: 500;
}

.table-wrap :deep(.el-table td.el-table__cell) {
  height: 48px;
  border-bottom: 1px solid var(--lpp-border);
}

.table-wrap :deep(.el-table__row:hover > td.el-table__cell) {
  background: var(--lpp-row-hover);
}

.table-wrap :deep(.review-row--attention td.el-table__cell:first-child) {
  box-shadow: inset 3px 0 var(--lpp-accent);
}

.table-wrap :deep(.review-row--passed td.el-table__cell:first-child) {
  box-shadow: inset 3px 0 var(--lpp-success);
}

.review-title {
  display: grid;
  gap: 2px;
}

.review-title strong {
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.review-title span {
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.round-node {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
}

.round-node i {
  width: 7px;
  height: 7px;
  border: 1px solid var(--lpp-accent);
  border-radius: 50%;
  background: var(--lpp-accent-soft);
}

.evidence-cell {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
}

.evidence-cell.is-gap {
  color: var(--lpp-accent-ink);
}

.evidence-dots {
  display: inline-flex;
  gap: 2px;
}

.evidence-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--lpp-border-strong);
}

.evidence-dots i.is-passed {
  background: var(--lpp-success);
}

.empty {
  display: grid;
  place-content: center;
  gap: 6px;
  min-height: 220px;
  text-align: center;
}

.empty-title {
  margin: 0;
  font-size: 15px;
  color: var(--lpp-text);
}

.empty-desc {
  margin: 0;
  font-size: 13px;
  color: var(--lpp-text-muted);
}

.gap {
  margin-left: 6px;
  color: var(--lpp-warning);
  font-size: 12px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.export-slot {
  display: inline-flex;
}

.pager {
  display: flex;
  justify-content: flex-end;
}

.drawer-state {
  padding: 28px 8px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-sm);
}

.drawer-state--error {
  color: var(--lpp-danger);
}

.drawer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--lpp-border);
}

.drawer-kicker {
  color: var(--lpp-accent-ink);
  font-family: var(--lpp-font-hand);
  font-size: var(--lpp-font-xs);
  letter-spacing: 0.08em;
}

.drawer-head h2 {
  margin-top: 4px;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-xl);
  font-weight: 600;
}

.drawer-meta {
  margin-top: 4px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.drawer-stamp {
  display: grid;
  place-items: center;
  width: 76px;
  height: 76px;
  border: 3px double var(--lpp-seal);
  border-radius: 50%;
  transform: rotate(-4deg);
}

.drawer-section {
  margin-top: 20px;
}

.drawer-section h3 {
  margin-bottom: 10px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-family);
  font-size: var(--lpp-font-xs);
  font-weight: 500;
  letter-spacing: 0.04em;
}

.round-timeline {
  margin: 0;
  padding: 0;
  list-style: none;
}

.round-timeline li {
  display: flex;
  gap: 10px;
  padding: 4px 0;
}

.round-dot {
  width: 9px;
  height: 9px;
  margin-top: 5px;
  border: 1px solid var(--lpp-accent);
  border-radius: 50%;
  background: var(--lpp-accent-soft);
}

.round-timeline strong {
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
}

.round-timeline p {
  margin-top: 2px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.finding-card {
  margin-bottom: 10px;
  padding: 10px 12px;
  border: 1px solid var(--lpp-border);
  border-left: 3px solid var(--lpp-accent);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface);
}

.finding-card--blocker {
  border-left-color: var(--lpp-danger);
}

.finding-card--minor {
  border-left-color: var(--lpp-brass);
}

.finding-card.is-closed {
  opacity: 0.65;
}

.finding-card header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.finding-severity {
  color: var(--lpp-accent-ink);
  font-size: var(--lpp-font-xs);
}

.finding-title {
  margin-top: 6px;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  line-height: 1.5;
}

.finding-repair {
  margin-top: 5px;
  color: var(--lpp-primary);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

.finding-meta {
  margin-top: 4px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.drawer-empty,
.drawer-note {
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
}

.drawer-conclusion {
  margin-top: 4px;
  color: var(--lpp-accent-ink);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

.drawer-note {
  margin-top: 18px;
  padding-top: 10px;
  border-top: 1px solid var(--lpp-border);
}

</style>
