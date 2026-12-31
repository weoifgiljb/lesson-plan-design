<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'

import { RequestError, toApiError } from '@/api/client-error'
import type { DiffResult, PlanVersion } from '@/api/models'
import { deletePlan, diffPlan, downloadPlanDiff, getPlan, importPlan, listPlanVersions } from '@/api/plans'
import { requestDeletion } from '@/api/deletions'
import { getReview, listReviews } from '@/api/reviews'
import AppIcon from '@/components/AppIcon.vue'
import DataTable from '@/components/DataTable.vue'
import PageHeader from '@/components/PageHeader.vue'
import SectionHeader from '@/components/SectionHeader.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusTag from '@/components/StatusTag.vue'
import StructurePanel from '@/components/StructurePanel.vue'
import type { TableColumn } from '@/components/table-types'
import { useApiRequest } from '@/composables/useApiRequest'
import { useSessionStore } from '@/stores/session'
import { formatDateTime } from '@/utils/datetime'
import { saveBlob } from '@/utils/download'
import { toLessonStructure } from '@/utils/plan-structure'
import { taskDraftKind } from '@/utils/task-draft'
import { UNREVIEWED_STATUS } from '@/utils/labels'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const planId = Number(route.params.id)
const canImport = computed(() => session.role === 'teacher' || session.role === 'lead')
const isReviewer = computed(() => session.role === 'teacher' || session.role === 'lead')

const detail = useApiRequest(() => getPlan(planId))
const versionsRequest = useApiRequest(() => listPlanVersions(planId))
const reviews = useApiRequest(() => listReviews({ page: 1, pageSize: 50 }))
const reviewId = ref<number | null>(null)
const reviewDetail = useApiRequest(() => getReview(reviewId.value as number))
const booting = ref(true)

const plan = computed(() => detail.data.value?.plan ?? null)
const draftKind = computed(() => taskDraftKind(detail.data.value))
const structure = computed(() =>
  detail.data.value ? toLessonStructure(detail.data.value, reviewDetail.data.value) : null,
)
const versions = computed(() => versionsRequest.data.value?.items ?? [])
const loading = computed(() => booting.value)
const error = computed(() => detail.error.value)
const versionsState = computed<'ready' | 'loading' | 'error'>(() =>
  versionsRequest.loading.value ? 'loading' : versionsRequest.error.value ? 'error' : 'ready',
)

const fromVersion = ref<number | null>(null)
const toVersion = ref<number | null>(null)
const diff = ref<DiffResult | null>(null)
const diffError = ref<RequestError | null>(null)
const diffLoading = ref(false)
const diffExporting = ref(false)
const deleting = ref(false)
const importing = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const versionColumns: TableColumn[] = [
  { key: 'versionNo', label: '版本', width: 72 },
  { key: 'planHash', label: 'planHash', minWidth: 150 },
  { key: 'status', label: '审查', width: 96 },
  { key: 'round', label: '轮次', width: 64, align: 'right' },
  { key: 'createdAt', label: '入库时间', width: 156 },
  { key: 'actions', label: '操作', width: 76, align: 'right' },
]

const diffColumns: TableColumn[] = [
  { key: 'path', label: '路径', minWidth: 210 },
  { key: 'before', label: '旧值', minWidth: 220 },
  { key: 'after', label: '新值', minWidth: 220 },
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

function syncVersions(): void {
  const numbers = versions.value.map((item) => item.versionNo)
  if (numbers.length >= 2) {
    fromVersion.value = numbers[numbers.length - 2]
    toVersion.value = numbers[numbers.length - 1]
  } else {
    fromVersion.value = numbers[0] ?? null
    toVersion.value = numbers[0] ?? null
  }
}

watch(versions, syncVersions, { immediate: true })
watch([fromVersion, toVersion], () => {
  diff.value = null
  diffError.value = null
})

async function exportDiff(): Promise<void> {
  if (!fromVersion.value || !toVersion.value || fromVersion.value === toVersion.value) return
  diffExporting.value = true
  try {
    const blob = await downloadPlanDiff(planId, fromVersion.value, toVersion.value)
    saveBlob(blob, `plan-${planId}-v${fromVersion.value}-v${toVersion.value}-diff.csv`)
  } catch (caught) {
    handleError(caught, '导出差异失败')
  } finally {
    diffExporting.value = false
  }
}

async function runDiff(): Promise<void> {
  if (!fromVersion.value || !toVersion.value || fromVersion.value === toVersion.value) return
  diffLoading.value = true
  diffError.value = null
  try {
    diff.value = await diffPlan(planId, fromVersion.value, toVersion.value)
  } catch (caught) {
    diff.value = null
    diffError.value = handleError(caught, '版本对比失败')
  } finally {
    diffLoading.value = false
  }
}

async function requestRemovePlan(): Promise<void> {
  if (!plan.value) return
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      '填写删除原因，管理员将在 7 个工作日内处理。',
      '申请删除教案',
      { confirmButtonText: '提交申请', cancelButtonText: '取消', inputPlaceholder: '例如：重复导入' },
    )
    reason = result.value || ''
  } catch {
    return
  }
  try {
    await requestDeletion(planId, reason)
    sealSuccess('删除申请已提交，管理员将在 7 个工作日内处理')
  } catch (caught) {
    handleError(caught, '提交删除申请失败')
  }
}

async function removePlan(): Promise<void> {
  if (!plan.value) return
  try {
    await ElMessageBox.confirm(
      `删除《${plan.value.contentTitle}》？删除后列表与详情都不再展示。`,
      '删除教案',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  deleting.value = true
  try {
    await deletePlan(planId)
    // 先导航后提示：路由切换会清掉上一页的 toast，提示必须落在导航之后
    await router.push('/plans')
    sealSuccess('教案已删除')
  } catch (caught) {
    handleError(caught, '删除教案失败')
  } finally {
    deleting.value = false
  }
}

function shortHash(hash: string | null | undefined): string {
  if (!hash) return '—'
  return hash.length > 16 ? `${hash.slice(0, 16)}…` : hash
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  const text = typeof value === 'string' ? value : JSON.stringify(value)
  return text.length > 180 ? `${text.slice(0, 180)}…` : text
}

function versionStatus(version: PlanVersion): string {
  // 草稿版本没有审查记录：与标题栏一致显示「未审查」，不要退化成 —（看起来像数据缺失）
  return version.status ? String(version.status) : UNREVIEWED_STATUS
}

function openVersionPicker(): void {
  fileInput.value?.click()
}

async function onVersionFile(event: Event): Promise<void> {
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
    if (result.planId === planId) await loadAll()
    else await router.push(`/plans/${result.planId}`)
    // 先导航后提示：路由切换会清掉上一页的 toast
    sealSuccess(
      result.duplicate
        ? `契约包已存在，当前为第 ${result.versionNo} 版`
        : `新版本 v${result.versionNo} 已入库`,
    )
  } catch (caught) {
    handleError(caught, '上传新版本失败')
  } finally {
    importing.value = false
    input.value = ''
  }
}

function onHeaderCommand(command: string): void {
  if (command === 'request-delete') {
    void requestRemovePlan()
  } else if (command === 'delete') {
    void removePlan()
  }
}

function backToList(): void {
  void router.push('/plans')
}

function openContent(): void {
  void router.push(`/plans/${planId}/content`)
}

function openVersion(versionNo: number): void {
  void router.push({ path: `/plans/${planId}/content`, query: { version: String(versionNo) } })
}

async function loadAll(): Promise<void> {
  booting.value = true
  try {
    await Promise.allSettled([detail.load(), versionsRequest.load()])
    if (!isReviewer.value) return
    await reviews.load()
    const matched = reviews.data.value?.items.find((review) => review.planId === planId)
    const nextReviewId = matched?.reviewId ?? null
    if (reviewId.value !== nextReviewId) {
      reviewId.value = nextReviewId
      reviewDetail.data.value = null
      reviewDetail.error.value = null
    }
    if (reviewId.value) await reviewDetail.load()
  } finally {
    booting.value = false
  }
}

onMounted(() => {
  if (!Number.isFinite(planId)) {
    void router.replace('/plans')
    return
  }
  void loadAll()
})
</script>

<template>
  <div class="plan-detail page">
    <PageHeader
      :title="plan?.contentTitle ?? '教案详情'"
      :description="
        plan
          ? `${plan.course} · 第 ${plan.week} 周第 ${plan.session} 次课 · ${plan.teacher}`
          : ''
      "
    >
      <template #back>
        <button type="button" class="back-link" @click="backToList">
          <AppIcon name="arrow-left" :size="14" />
          <span>教案库</span>
        </button>
      </template>
      <template #meta>
        <div v-if="plan" class="detail-meta">
          <span class="meta-chip">第 {{ plan.versionNo }} 版</span>
          <span class="meta-chip mono" :title="plan.planHash">
            <span class="meta-chip__label">planHash</span>
            {{ shortHash(plan.planHash) }}
          </span>
        </div>
      </template>
      <template #actions>
        <input
          ref="fileInput"
          class="hidden-file"
          type="file"
          accept=".zip,application/zip"
          aria-label="上传新版本"
          @change="onVersionFile"
        />
        <el-button v-if="plan" type="primary" @click="openContent">教案预览</el-button>
        <el-button v-if="plan && canImport" @click="router.push(`/studio?planId=${planId}`)">
          编辑新版本
        </el-button>
        <el-button v-if="plan && canImport" :loading="importing" @click="openVersionPicker">
          上传新版本
        </el-button>
        <el-dropdown v-if="plan" trigger="click" @command="onHeaderCommand">
          <el-button class="more-btn" aria-label="更多操作" title="更多操作" :loading="deleting">
            <AppIcon v-if="!deleting" name="more" :size="16" />
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="request-delete">申请删除</el-dropdown-item>
              <el-dropdown-item command="delete" divided class="danger-item">删除</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </template>
    </PageHeader>

    <StatePanel v-if="loading" state="loading" title="加载中…" />

    <StatePanel
      v-else-if="error"
      state="error"
      :title="error.code"
      :description="error.message"
      :trace-id="error.traceId"
    >
      <template #action>
        <el-button @click="backToList">返回教案库</el-button>
        <el-button type="primary" @click="loadAll">重试</el-button>
      </template>
    </StatePanel>

    <template v-else-if="plan">
      <section class="hero" aria-label="教案结构与信息">
        <div v-if="draftKind" data-plan-placeholder="true" class="structure-empty">
          <StatePanel
            state="empty"
            :title="draftKind === 'legacy' ? '旧版占位模板，样例内容已隐藏' : '占位模板，教学内容待填写'"
            description="未审查占位模板；经插件端完善并审查后上传新版本。"
          />
        </div>
        <StructurePanel
          v-else-if="structure"
          :structure="structure"
          height="380px"
        />
        <div v-else class="structure-empty">
          <StatePanel
            state="empty"
            title="当前版本没有可展示的内容"
            description="契约包缺少 currentVersion.content，请检查导入文件。"
          />
        </div>

        <aside class="meta-block" aria-label="教案信息">
          <SectionHeader title="教案信息" />
          <dl class="meta-list">
            <div>
              <dt>状态</dt>
              <dd>
                <StatusTag
                  :code="plan.reviewStatus || UNREVIEWED_STATUS"
                  :status="plan.reviewStatus || UNREVIEWED_STATUS"
                />
              </dd>
            </div>
            <div>
              <dt>课程</dt>
              <dd>{{ plan.course }}</dd>
            </div>
            <div>
              <dt>周 / 次</dt>
              <dd>{{ plan.week }} / {{ plan.session }}</dd>
            </div>
            <div>
              <dt>教师</dt>
              <dd>{{ plan.teacher }}</dd>
            </div>
            <div>
              <dt>当前版本</dt>
              <dd>
                v{{ plan.versionNo }}
                <template v-if="plan.reviewRound"> · 第 {{ plan.reviewRound }} 轮</template>
              </dd>
            </div>
            <div>
              <dt>最新审查</dt>
              <dd>
                <template v-if="detail.data.value?.latestReview">
                  <StatusTag
                    :code="String(detail.data.value.latestReview.status)"
                    :status="String(detail.data.value.latestReview.status)"
                  />
                  <span class="meta-inline">SHA {{ shortHash(detail.data.value.latestReview.reportSha256) }}</span>
                </template>
                <span v-else class="muted">暂无审查记录</span>
              </dd>
            </div>
            <div>
              <dt>入库时间</dt>
              <dd class="mono">{{ formatDateTime(plan.versionCreatedAt) }}</dd>
            </div>
          </dl>
        </aside>
      </section>

      <section class="section" aria-labelledby="versions-title">
        <div class="section-head">
          <div class="section-head__title">
            <h2 id="versions-title">版本历史</h2>
            <el-tooltip content="再次导入同一课题会追加版本，旧版本保留供差异对比。" placement="top" :show-after="120">
              <button type="button" class="tip-icon" aria-label="版本历史说明">
                <AppIcon name="info" :size="14" />
              </button>
            </el-tooltip>
          </div>
          <span class="count">{{ versions.length }} 个版本</span>
        </div>
        <DataTable
          :rows="versions"
          :columns="versionColumns"
          :state="versionsState"
          :error="versionsRequest.error.value"
          row-key="versionNo"
          aria-label="版本历史"
          empty-title="还没有版本记录"
          empty-text="导入新版本后，这里会显示版本链与哈希。"
          @retry="versionsRequest.load()"
        >
          <template #cell-versionNo="{ row }">
            <el-button link type="primary" @click="openVersion(row.versionNo)">
              v{{ row.versionNo }}
            </el-button>
          </template>
          <template #cell-planHash="{ row }">
            <span class="mono" :title="row.planHash">{{ shortHash(row.planHash) }}</span>
          </template>
          <template #cell-status="{ row }">
            <StatusTag :code="versionStatus(row)" :status="versionStatus(row)" />
          </template>
          <template #cell-round="{ row }">{{ row.round ?? '—' }}</template>
          <template #cell-createdAt="{ row }">{{ formatDateTime(row.createdAt) }}</template>
          <template #cell-actions="{ row }">
            <el-button link type="primary" @click="openVersion(row.versionNo)">查看</el-button>
          </template>
        </DataTable>
      </section>

      <section class="section" aria-labelledby="diff-title">
        <div class="section-head">
          <div class="section-head__title">
            <h2 id="diff-title">版本差异</h2>
            <el-tooltip content="选择两个版本，逐路径查看字段变化；默认对比最近两版。" placement="top" :show-after="120">
              <button type="button" class="tip-icon" aria-label="版本差异说明">
                <AppIcon name="info" :size="14" />
              </button>
            </el-tooltip>
          </div>
          <div class="diff-controls">
            <el-select v-model="fromVersion" class="version-select" placeholder="旧版本" aria-label="旧版本">
              <el-option v-for="version in versions" :key="version.versionNo" :label="`v${version.versionNo}`" :value="version.versionNo" />
            </el-select>
            <span class="arrow" aria-hidden="true">→</span>
            <el-select v-model="toVersion" class="version-select" placeholder="新版本" aria-label="新版本">
              <el-option v-for="version in versions" :key="version.versionNo" :label="`v${version.versionNo}`" :value="version.versionNo" />
            </el-select>
            <el-tooltip
              :disabled="versions.length >= 2 && fromVersion !== toVersion"
              :content="versions.length < 2 ? '至少需要两个版本才能对比' : '请选择两个不同的版本'"
              placement="top"
            >
              <span>
                <el-button
                  type="primary"
                  :loading="diffLoading"
                  :disabled="versions.length < 2 || fromVersion === toVersion"
                  @click="runDiff"
                >
                  对比
                </el-button>
              </span>
            </el-tooltip>
            <el-button
              :loading="diffExporting"
              :disabled="versions.length < 2 || fromVersion === toVersion"
              @click="exportDiff"
            >
              导出差异
            </el-button>
          </div>
        </div>

        <p v-if="diffError" class="inline-error" role="alert">
          {{ diffError.code }}：{{ diffError.message }}
        </p>
        <DataTable
          v-if="diff"
          :rows="diff.changes"
          :columns="diffColumns"
          row-key="path"
          aria-label="版本差异"
          empty-title="没有字段差异"
          empty-text="两个版本内容相同，没有字段变化。"
        >
          <template #cell-path="{ row }"><span class="mono">{{ row.path }}</span></template>
          <template #cell-before="{ row }"><span class="value">{{ formatValue(row.before) }}</span></template>
          <template #cell-after="{ row }"><span class="value">{{ formatValue(row.after) }}</span></template>
        </DataTable>
      </section>
    </template>
  </div>
</template>

<style scoped>
.plan-detail {
  gap: 24px;
}

.hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 20px;
  align-items: start;
}

.structure-empty {
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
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
  transition: color 140ms ease, background-color 140ms ease;
}

.back-link:hover {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
}

.detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.meta-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface-2);
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.4;
}

.meta-chip__label {
  color: var(--lpp-text-muted);
  opacity: 0.78;
}

.more-btn {
  display: inline-grid;
  place-items: center;
  width: 32px;
  padding: 0;
}

:global(.danger-item) {
  color: var(--lpp-danger);
}

.section-head__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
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
  transition: color 140ms ease, background-color 140ms ease, opacity 140ms ease;
}

.tip-icon:hover,
.tip-icon:focus-visible {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
  opacity: 1;
}

.meta-block {
  min-width: 0;
}

.meta-list {
  margin: 0;
}

.meta-list > div {
  display: grid;
  grid-template-columns: 82px minmax(0, 1fr);
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid var(--lpp-border);
}

.meta-list > div:last-child {
  border-bottom: 0;
}

.meta-list dt {
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.meta-list dd {
  min-width: 0;
  color: var(--lpp-text);
  font-size: var(--lpp-font-xs);
  overflow-wrap: anywhere;
}

.meta-inline {
  margin-left: 6px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: 12px;
}

.section-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 10px;
}

.section-head h2 {
  font-size: var(--lpp-font-md);
  font-weight: 600;
}

.section-head p {
  margin-top: 2px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.5;
}

.count {
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  white-space: nowrap;
}

.diff-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.version-select {
  width: 104px;
}

.arrow {
  color: var(--lpp-text-muted);
}

.hint {
  padding: 12px 0;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
}

.hidden-file {
  display: none;
}

.inline-error {
  margin-bottom: 8px;
  color: var(--lpp-danger);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
}

.mono {
  font-family: var(--lpp-font-numeric);
  font-size: 12px;
}

.value {
  display: block;
  max-width: 420px;
  color: var(--lpp-text);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.footnote {
  color: var(--lpp-text-muted);
  font-size: 12px;
  line-height: 1.6;
}

@media (max-width: 1180px) {
  .hero {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 767px) {
  .section-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }

  .diff-controls {
    width: 100%;
  }

  .version-select {
    flex: 1 1 96px;
    width: auto;
  }
}
</style>

