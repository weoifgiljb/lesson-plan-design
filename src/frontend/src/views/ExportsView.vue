<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { RequestError, isForbidden, isUnauthorized } from '@/api/client-error'
import { createExports, downloadExport, getExport, EXPORT_BATCH_LIMIT } from '@/api/exports'
import { errorMessage } from '@/api/errors'
import { listReviews } from '@/api/reviews'
import type { ExportJob, ReviewListItem } from '@/api/models'
import AppIcon from '@/components/AppIcon.vue'
import StatusTag from '@/components/StatusTag.vue'
import StatePanel from '@/components/StatePanel.vue'
import { copyText } from '@/utils/clipboard'
import { docxFilename, saveBlob } from '@/utils/download'
import { EXPORT_STATUS_LABELS } from '@/utils/labels'

// 候选清单最多渲染的行数，超出提示用手填 ID
const MAX_CANDIDATE_ROWS = 50
// 候选最多翻几页审查记录（每页 100 条），避免极端数据下无限翻页
const MAX_CANDIDATE_PAGES = 5

const route = useRoute()
const router = useRouter()
const versionInput = ref('')
// 从审查中心「导出」跳过来时带的版本 ID；只手填入框，不自动提交
const prefilledId = ref<number | null>(null)
const jobs = ref<ExportJob[]>([])
const creating = ref(false)
const message = ref('')
const error = ref('')
const notice = ref('')

const candidates = ref<ReviewListItem[]>([])
const candidatesTotal = ref(0)
const candidatesLoading = ref(false)
const candidatesError = ref('')
const candidatesMoreFailed = ref(false)
const selected = ref<number[]>([])

let timer: number | undefined
// 候选加载轮次：刷新/卸载时自增，作废在途的补页请求
let loadToken = 0

const pending = computed(() => jobs.value.filter((job) => job.status !== 'succeeded' && job.status !== 'failed'))
const finishedCount = computed(() => jobs.value.filter((job) => job.status === 'succeeded' || job.status === 'failed').length)
const failedCount = computed(() => jobs.value.filter((job) => job.status === 'failed').length)
const progressPercent = computed(() =>
  jobs.value.length ? Math.round((finishedCount.value / jobs.value.length) * 100) : 0,
)

// 同一版本可能有多轮审查：按 round 取最新一轮，再看它是否可导出，
// 与后端 LATEST_REVIEW_JOIN / export_service 的"最大 round 为准"口径一致（不依赖列表顺序）。
function latestByVersion(items: ReviewListItem[]): ReviewListItem[] {
  const latest = new Map<number, ReviewListItem>()
  for (const item of items) {
    const current = latest.get(item.planVersionId)
    if (!current || item.round > current.round) latest.set(item.planVersionId, item)
  }
  return [...latest.values()]
}
const latestRows = computed(() => latestByVersion(candidates.value))
const exportableRows = computed(() => latestRows.value.filter((item) => item.exportable))
const candidateRows = computed(() => exportableRows.value.slice(0, MAX_CANDIDATE_ROWS))
// 截断（可导出项超过渲染上限）与"审查记录没翻完"是两个不同状态，提示语必须分开
const candidatesCapped = computed(() => exportableRows.value.length > candidateRows.value.length)
const candidatesPartial = computed(() => candidatesTotal.value > candidates.value.length)
// 只有这些码重试无意义（版本已不存在/无权）；其余（含未来新增码）默认保留给用户重试
const NON_RETRYABLE_FAILURE_CODES = new Set(['NOT_FOUND', 'FORBIDDEN'])

function readVersionId(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  if (raw === null || raw === undefined || raw === '') return null
  const id = Number(raw)
  return Number.isInteger(id) && id > 0 ? id : null
}

function applyVersionQuery(value: unknown): void {
  const id = readVersionId(value)
  const previous = prefilledId.value
  prefilledId.value = id
  if (id !== null) {
    versionInput.value = String(id)
    return
  }
  // 查询参数被清掉时只清上一次自动带入的值，不动用户手输的批量 ID
  if (previous !== null && versionInput.value === String(previous)) versionInput.value = ''
}

applyVersionQuery(route.query.planVersionId)

watch(
  () => route.query.planVersionId,
  (value) => {
    applyVersionQuery(value)
  },
)

function parseIds(text: string): number[] {
  return text
    .split(/[,，\s]+/)
    .map((item) => Number(item.trim()))
    .filter((item) => Number.isInteger(item) && item > 0)
}

function collectIds(): number[] {
  const ids: number[] = []
  for (const id of [...selected.value, ...parseIds(versionInput.value)]) {
    if (!ids.includes(id)) ids.push(id)
  }
  return ids
}

async function submit(): Promise<void> {
  const ids = collectIds()
  error.value = ''
  message.value = ''
  notice.value = ''
  if (ids.length === 0) {
    error.value = '请勾选候选版本，或填写教案版本 ID（逗号分隔）'
    return
  }
  if (ids.length > EXPORT_BATCH_LIMIT) {
    error.value = `单次最多导出 ${EXPORT_BATCH_LIMIT} 份，请减少勾选或手填的版本 ID`
    return
  }
  creating.value = true
  try {
    const result = await createExports(ids)
    const rawItems = result.items ?? []
    // 创建/复用项后端返回完整 ExportJob（export_service._job_payload），ExportItem 只声明了子集；
    // 门禁拒绝项没有 exportId，只带 planVersionId/code/message，不能当任务卡片渲染。
    const created = rawItems.filter((item) => typeof item.exportId === 'number') as unknown as ExportJob[]
    const rejected = rawItems.filter((item) => typeof item.exportId !== 'number')
    if (created.length) {
      jobs.value = [...created, ...jobs.value.filter((job) => !created.some((it) => it.exportId === job.exportId))]
      message.value = `已提交 ${created.length} 个导出任务`
      const submitted = new Set(created.map((item) => item.planVersionId))
      selected.value = selected.value.filter((id) => !submitted.has(id))
      // 手填框里的成功项也清掉，避免再点一次把同一批 ID 原样重发
      const typed = parseIds(versionInput.value)
      const remaining = typed.filter((id) => !submitted.has(id))
      if (remaining.length !== typed.length) {
        versionInput.value = remaining.join(',')
        if (prefilledId.value !== null && !remaining.includes(prefilledId.value)) prefilledId.value = null
      }
      startPolling()
    }
    if (rejected.length) {
      // 明确不可重试的（版本不存在/无权）才丢弃；其余码默认保留给用户重试
      const blocked = new Set(
        rejected
          .filter((item) => NON_RETRYABLE_FAILURE_CODES.has(String(item.code ?? '')))
          .map((item) => item.planVersionId),
      )
      const retryableCount = rejected.filter((item) => !blocked.has(item.planVersionId)).length
      selected.value = selected.value.filter((id) => !blocked.has(id))
      const attempted = parseIds(versionInput.value)
      const kept = attempted.filter((id) => !blocked.has(id))
      if (kept.length !== attempted.length) {
        versionInput.value = kept.join(',')
        if (prefilledId.value !== null && !kept.includes(prefilledId.value)) prefilledId.value = null
      }
      // 按 code+message 分组：同码不同原因（如各版本缺不同媒体）也要分别说清
      const grouped = new Map<string, { message: string; ids: number[] }>()
      for (const item of rejected) {
        const code = String(item.code ?? 'UNKNOWN')
        const message = item.message || errorMessage(code)
        const key = `${code}|${message}`
        const group = grouped.get(key) ?? { message, ids: [] }
        group.ids.push(item.planVersionId)
        grouped.set(key, group)
      }
      const detail = [...grouped.values()].map((group) => `${group.message}（版本 ${group.ids.join(', ')}）`).join('；')
      error.value = `有 ${rejected.length} 份导出失败：${detail}`
      if (retryableCount) error.value += `（${retryableCount} 份可修正后重试，已保留勾选）`
      // 有失败时不保留纯成功提示：失败明细已含成功/失败口径，避免两个 alert 并列误读
      message.value = ''
    }
  } catch (caught) {
    if (redirectOnAuthError(caught)) return
    if (caught instanceof RequestError && caught.code === 'PAYLOAD_REJECTED') {
      error.value = `提交失败：${caught.message}`
    } else {
      error.value = caught instanceof Error ? caught.message : '创建导出任务失败'
    }
  } finally {
    creating.value = false
  }
}

async function refresh(): Promise<void> {
  const active = pending.value
  if (active.length === 0) return
  for (const job of active) {
    try {
      const fresh = await getExport(job.exportId)
      jobs.value = jobs.value.map((item) => (item.exportId === fresh.exportId ? fresh : item))
    } catch {
      /* 单个任务失败不打断轮询 */
    }
  }
}

function startPolling(): void {
  if (timer !== undefined) return
  timer = window.setInterval(() => {
    void refresh()
    if (pending.value.length === 0) stopPolling()
  }, 4000)
}

function stopPolling(): void {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
}

onUnmounted(() => {
  stopPolling()
  // 作废在途的首屏/补页请求，避免离开页面后继续翻页并写回已卸载组件
  loadToken += 1
})

async function download(job: ExportJob): Promise<void> {
  error.value = ''
  try {
    const blob = await downloadExport(job.exportId)
    saveBlob(blob, docxFilename(job))
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '下载失败'
  }
}

/** 只保留仍可勾选（已加载）的勾选，并把被取消的数量说清楚，避免静默丢弃。 */
function trimSelection(): void {
  // 补页失败时候选本就不完整，此时裁剪会把仍有效的勾选当成失效清掉
  if (candidatesMoreFailed.value) return
  const available = new Set(exportableRows.value.map((item) => item.planVersionId))
  const before = selected.value.length
  selected.value = selected.value.filter((id) => available.has(id))
  const dropped = before - selected.value.length
  if (dropped > 0) notice.value = `有 ${dropped} 个勾选因候选变化已取消`
}

async function loadCandidates(): Promise<void> {
  const token = (loadToken += 1)
  candidatesLoading.value = true
  candidatesError.value = ''
  candidatesMoreFailed.value = false
  error.value = ''
  notice.value = ''
  message.value = ''
  try {
    // 先渲染第 1 页，避免可导出项很少时首屏被串行翻页阻塞；
    // 勾选裁剪要等补页结束再做，否则第 2..N 页的合法勾选会被当成失效清掉
    const first = await listReviews({ pageSize: 100, page: 1 })
    if (token !== loadToken) return
    candidates.value = first.items
    candidatesTotal.value = first.total
    if (first.items.length < first.total) {
      // 补页结束前保持"读取中"，避免空态先给出"暂无可导出"的假结论
      void loadMorePages(token, first.items).finally(() => {
        if (token !== loadToken) return
        candidatesLoading.value = false
        trimSelection()
      })
    } else {
      candidatesLoading.value = false
      trimSelection()
    }
  } catch (caught) {
    if (token !== loadToken) return
    candidatesLoading.value = false
    // 与其他页面一致：会话失效回登录、真越权回 403，而不是只留红字
    if (redirectOnAuthError(caught)) return
    // 刷新失败就别让过期候选继续可勾选/可提交
    candidates.value = []
    candidatesTotal.value = 0
    selected.value = []
    candidatesError.value = caught instanceof Error ? caught.message : '加载候选版本失败'
  }
}

/** 401 回登录、改密未完成回改密页、403 回越权页；返回 true 表示已跳转，调用方不要再展示行内错误。 */
function redirectOnAuthError(caught: unknown): boolean {
  if (isUnauthorized(caught)) {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
    return true
  }
  if (caught instanceof RequestError && caught.code === 'PASSWORD_CHANGE_REQUIRED') {
    void router.replace({ path: '/change-password', query: { redirect: route.fullPath } })
    return true
  }
  if (isForbidden(caught)) {
    void router.replace('/403')
    return true
  }
  return false
}

async function loadMorePages(token: number, loaded: ReviewListItem[]): Promise<void> {
  let items = loaded
  for (let page = 2; page <= MAX_CANDIDATE_PAGES; page += 1) {
    if (items.length >= candidatesTotal.value) return
    // 首屏已到渲染上限就没必要再翻页
    if (exportableRows.value.length >= MAX_CANDIDATE_ROWS) return
    try {
      const data = await listReviews({ pageSize: 100, page })
      if (token !== loadToken) return
      items = items.concat(data.items)
      candidates.value = items
      candidatesTotal.value = data.total
      if (items.length >= data.total) return
    } catch (caught) {
      if (token !== loadToken) return
      if (redirectOnAuthError(caught)) return
      candidatesMoreFailed.value = true
      return /* 后台补页失败不打断已渲染的候选，但要提示候选可能不完整 */
    }
  }
}

onMounted(() => {
  void loadCandidates()
})

// 后端导出任务只有 pending / succeeded / failed 三态（export_service），
// 以前写死的 queued/running 永远不会出现，导致 pending 直接显示英文。
const statusLabel = EXPORT_STATUS_LABELS

async function copyHash(job: ExportJob): Promise<void> {
  if (!job.reportHash) return
  const copied = await copyText(job.reportHash)
  if (copied) message.value = `报告哈希已复制：${job.reportHash.slice(0, 12)}…`
  else error.value = '复制失败，请手动选择文本复制'
}
</script>

<template>
  <section class="exports">
    <header class="head">
      <div class="head__title">
        <h1>导出中心</h1>
        <el-tooltip content="勾选已通过的教案版本批量导出 DOCX；同一版本 + 引擎 + 报告哈希只会生成一次。" placement="top" :show-after="120">
          <button type="button" class="tip-icon" aria-label="导出说明">
            <AppIcon name="info" :size="14" />
          </button>
        </el-tooltip>
      </div>
    </header>

    <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" />
    <el-alert v-if="notice" type="warning" :closable="false" show-icon :title="notice" />
    <el-alert v-if="message" type="success" :closable="false" show-icon :title="message" />

    <section class="candidates" aria-label="候选版本">
      <div class="candidates__head">
        <h2>候选版本</h2>
        <div class="candidates__side">
          <span class="candidates__count">
            <template v-if="candidatesLoading">读取中…</template>
            <template v-else>
              <span class="sr-only">已勾选 </span>{{ selected.length }} / <span class="sr-only">可导出 </span>{{ exportableRows.length }}<span class="sr-only"> 份</span>
            </template>
          </span>
          <el-button
            class="icon-btn"
            text
            title="刷新候选"
            aria-label="刷新候选"
            :loading="candidatesLoading"
            @click="loadCandidates"
          >
            <AppIcon v-if="!candidatesLoading" name="rotate" :size="14" />
            <span class="sr-only">刷新候选</span>
          </el-button>
        </div>
      </div>
      <el-alert v-if="candidatesError" type="error" :closable="false" show-icon :title="candidatesError" />
      <el-checkbox-group v-model="selected" class="candidates__list">
        <el-checkbox
          v-for="item in candidateRows"
          :key="item.planVersionId"
          :value="item.planVersionId"
          class="candidate"
        >
          <span class="candidate__body">
            <span class="candidate__title">{{ item.contentTitle }}</span>
            <span class="candidate__meta">
              第 {{ item.week }} 周第 {{ item.session }} 次 · 第 {{ item.versionNo }} 稿
              <template v-if="item.teacher"> · {{ item.teacher }}</template>
            </span>
          </span>
          <StatusTag :code="item.status" :status="item.status" />
        </el-checkbox>
      </el-checkbox-group>
      <p v-if="!candidatesLoading && !candidatesError && !candidateRows.length" class="hint">
        {{ candidatesPartial ? `最近 ${candidates.length} 条审查暂无可导出版本。` : '暂无可导出版本，也可在下方手填版本 ID。' }}
      </p>
      <p v-if="candidatesCapped" class="hint">
        仅展示最近 {{ MAX_CANDIDATE_ROWS }} 份，更早版本请在下方手填 ID。
      </p>
      <p v-if="candidatesMoreFailed" class="hint">候选补页失败，可点「刷新候选」重试。</p>
      <p v-else-if="candidatesPartial && candidateRows.length" class="hint">
        仅检索最近 {{ candidates.length }} 条，更早版本请在下方手填 ID。
      </p>
    </section>

    <p v-if="prefilledId" class="hint">
      已带入版本 #{{ prefilledId }}。
    </p>

    <div class="form">
      <el-input
        v-model="versionInput"
        class="ids"
        placeholder="版本 ID（逗号分隔，如 12,15）"
        aria-label="教案版本 ID"
      />
      <el-button type="primary" :loading="creating" @click="submit">创建导出</el-button>
    </div>

    <div class="file-list">
      <article v-for="job in jobs" :key="job.exportId" class="file-card" :class="{ 'is-failed': job.status === 'failed' }">
        <div class="file-icon" aria-hidden="true">DOCX</div>
        <div class="file-main">
          <strong class="file-title">{{ job.contentTitle }}</strong>
          <p class="file-meta">v{{ job.versionNo }} · 引擎 {{ job.engineVersion }} · 任务 #{{ job.exportId }}</p>
          <p class="file-hash">
            报告哈希
            <span class="mono" :title="job.reportHash">{{ job.reportHash ? `${job.reportHash.slice(0, 12)}…` : '未记录' }}</span>
            <el-button v-if="job.reportHash" link type="primary" size="small" @click="copyHash(job)">复制</el-button>
          </p>
        </div>
        <div class="file-side">
          <span class="file-stamp" :class="`file-stamp--${job.status}`">
            {{ statusLabel[job.status] ?? job.status }}
          </span>
          <el-button
            link
            type="primary"
            :disabled="job.status !== 'succeeded'"
            @click="download(job)"
          >
            下载
          </el-button>
        </div>
      </article>

      <StatePanel
        v-if="!jobs.length"
        state="empty"
        title="暂无导出任务"
        description="勾选上方候选版本后创建导出。"
        illustration="/illustrations/empty-exports.jpg"
      />
    </div>

    <p v-if="pending.length" class="hint">{{ pending.length }} 个导出进行中…</p>

    <section v-if="jobs.length" class="batch-progress" aria-label="批量导出进度">
      <div class="batch-progress__head">
        <span>已完成 {{ finishedCount }} / {{ jobs.length }}</span>
        <span v-if="failedCount" class="batch-progress__failed">失败 {{ failedCount }}</span>
        <span v-else class="batch-progress__percent">{{ progressPercent }}%</span>
      </div>
      <div
        class="batch-progress__track"
        role="progressbar"
        :aria-valuenow="progressPercent"
        aria-valuemin="0"
        aria-valuemax="100"
      >
        <span class="batch-progress__fill" :style="{ transform: `scaleX(${progressPercent / 100})` }" />
      </div>
    </section>
  </section>
</template>

<style scoped>
.exports {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--lpp-border);
}

.head__title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.head h1 {
  margin: 0;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-xl);
  letter-spacing: 0.01em;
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
}

.tip-icon:hover,
.tip-icon:focus-visible {
  background: var(--lpp-nav-hover);
  color: var(--lpp-primary);
  opacity: 1;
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
  width: 28px;
  height: 28px;
  padding: 0;
}

.candidates {
  display: grid;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.candidates__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.candidates__head h2 {
  margin: 0;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-md);
}

.candidates__side {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.candidates__count {
  padding: 1px 8px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface);
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  font-variant-numeric: tabular-nums;
}

.candidates__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 6px;
}

.candidate {
  display: flex;
  width: 100%;
  margin-right: 0;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface);
  min-height: 44px;
  height: auto;
  white-space: normal;
  transition: border-color 140ms ease, background-color 140ms ease;
}

.candidate:hover {
  border-color: var(--lpp-border-strong);
  background: var(--lpp-row-hover);
}

.candidate :deep(.el-checkbox__label) {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
  padding-left: 8px;
}

.candidate__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.candidate__title {
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.candidate__meta {
  overflow: hidden;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.form {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.ids {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 420px;
}

.form :deep(.el-button) {
  flex: 0 0 auto;
}

.form :deep(.el-input__wrapper) {
  min-height: 32px;
  background: var(--lpp-surface);
}

.file-list {
  display: grid;
  gap: 10px;
}

.file-card {
  display: grid;
  grid-template-columns: 58px minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  padding: 14px 16px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
}

.file-card.is-failed {
  border-color: color-mix(in srgb, var(--lpp-danger) 30%, var(--lpp-border));
  background: var(--lpp-danger-soft);
}

.batch-progress {
  padding: 10px 12px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface-2);
}

.batch-progress__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
}

.batch-progress__failed {
  color: var(--lpp-danger);
}

.batch-progress__percent {
  color: var(--lpp-primary);
}

.batch-progress__track {
  height: 6px;
  border: 1px solid var(--lpp-border);
  border-radius: 999px;
  background: var(--lpp-surface);
  overflow: hidden;
}

.batch-progress__fill {
  display: block;
  width: 100%;
  height: 100%;
  border-radius: inherit;
  background: var(--lpp-primary);
  transform-origin: left center;
  transition: transform 180ms ease;
}

.file-icon {
  display: grid;
  place-items: center;
  width: 58px;
  height: 46px;
  border: 1px solid var(--lpp-border-strong);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface-2);
  color: var(--lpp-brass-ink);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
  letter-spacing: 0.04em;
}

.file-main {
  min-width: 0;
}

.file-title {
  display: block;
  overflow: hidden;
  color: var(--lpp-text);
  font-size: var(--lpp-font-sm);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-meta,
.file-hash {
  margin-top: 3px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.file-hash .mono {
  color: var(--lpp-text);
}

.file-side {
  display: flex;
  align-items: center;
  gap: 10px;
}

.file-stamp {
  padding: 3px 8px;
  border: 1px double currentColor;
  border-radius: var(--lpp-radius-tag);
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-xs);
  transform: rotate(-1.5deg);
  animation: seal-in 220ms ease-out both;
}

.file-stamp--succeeded {
  color: var(--lpp-success);
}

.file-stamp--failed {
  color: var(--lpp-danger);
}

.file-stamp--pending {
  color: var(--lpp-warning);
}

.empty {
  display: grid;
  place-content: center;
  gap: 6px;
  min-height: 200px;
  padding: 24px;
  border: 1px dashed var(--lpp-border-strong);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  text-align: center;
}

.empty-title {
  margin: 0;
  color: var(--lpp-text);
  font-size: var(--lpp-font-md);
}

.empty-desc {
  margin: 0;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.hint {
  margin: 0;
  font-size: 12px;
  color: var(--lpp-text-muted);
}

@media (max-width: 767px) {
  .ids {
    max-width: none;
  }

  .file-card {
    grid-template-columns: 46px minmax(0, 1fr);
  }

  .file-icon {
    width: 46px;
    height: 40px;
  }

  .file-side {
    grid-column: 2;
    justify-content: space-between;
  }
}
</style>
