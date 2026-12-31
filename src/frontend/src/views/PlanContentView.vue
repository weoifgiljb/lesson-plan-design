<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { sealSuccess } from '@/utils/seal-toast'

import { RequestError, toApiError } from '@/api/client-error'
import { getPlan, importPlan } from '@/api/plans'
import MarkdownView from '@/components/MarkdownView.vue'
import PageHeader from '@/components/PageHeader.vue'
import PlanMargin from '@/components/PlanMargin.vue'
import PlanPaperPreview from '@/components/PlanPaperPreview.vue'
import StatePanel from '@/components/StatePanel.vue'
import { useApiRequest } from '@/composables/useApiRequest'
import { useSessionStore } from '@/stores/session'
import { saveBlob } from '@/utils/download'
import { buildPlanMarkdown } from '@/utils/plan-markdown'

const route = useRoute()
const router = useRouter()
const session = useSessionStore()
const planId = Number(route.params.id)
const canImport = computed(() => session.role === 'teacher' || session.role === 'lead')

type ViewMode = 'paper' | 'markdown' | 'json'

const requestedVersion = computed(() => {
  const raw = Number(route.query.version)
  return Number.isFinite(raw) && raw > 0 ? raw : undefined
})

const detail = useApiRequest(() => getPlan(planId, requestedVersion.value))
const booting = ref(true)
const viewMode = ref<ViewMode>('paper')
const marginOpen = ref(false)
const importing = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const plan = computed(() => detail.data.value?.plan ?? null)
const markdown = computed(() => (detail.data.value ? buildPlanMarkdown(detail.data.value) : ''))
const jsonText = computed(() =>
  JSON.stringify(detail.data.value?.currentVersion?.content ?? {}, null, 2),
)
const latestReview = computed(() => detail.data.value?.latestReview ?? null)
const reportHash = computed(() => latestReview.value?.reportSha256 ?? '')

const tocItems = [
  { id: 'sec-meta', label: '基本信息' },
  { id: 'sec-purpose', label: '一、教学目的' },
  { id: 'sec-goals', label: '二、三维目标' },
  { id: 'sec-flow', label: '三、八步流程' },
  { id: 'step-introduction', label: '· 复习与导入', sub: true },
  { id: 'step-learningGoals', label: '· 明确目标', sub: true },
  { id: 'step-knowledgeLearning', label: '· 知识学习', sub: true },
  { id: 'step-taskImplementation', label: '· 任务实施', sub: true },
  { id: 'step-assessment', label: '· 课程考核', sub: true },
  { id: 'step-summary', label: '· 课堂小结', sub: true },
  { id: 'step-homework', label: '· 布置作业', sub: true },
  { id: 'sec-reflection', label: '四、教学反思' },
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

async function load(): Promise<void> {
  booting.value = true
  try {
    await detail.load()
  } finally {
    booting.value = false
  }
}

function openDetail(): void {
  void router.push(`/plans/${planId}`)
}

function openStudio(): void {
  void router.push(`/studio?planId=${planId}`)
}

function jumpTo(id: string): void {
  viewMode.value = 'paper'
  requestAnimationFrame(() => {
    const el = document.getElementById(id)
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

function printPaper(): void {
  viewMode.value = 'paper'
  requestAnimationFrame(() => {
    window.print()
  })
}

async function copyJson(): Promise<void> {
  try {
    await navigator.clipboard.writeText(jsonText.value)
    sealSuccess('JSON 已复制到剪贴板')
  } catch {
    ElMessage.warning('无法自动复制，请切换至 JSON 视图手动复制')
  }
}

function downloadMarkdown(): void {
  if (!plan.value) return
  saveBlob(
    new Blob([markdown.value], { type: 'text/markdown;charset=utf-8' }),
    `plan-${plan.value.planId}-v${plan.value.versionNo}.md`,
  )
  sealSuccess('Markdown 已下载')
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
    if (result.planId === planId) await load()
    else await router.push(`/plans/${result.planId}/content`)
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

watch(requestedVersion, () => {
  void load()
})

onMounted(() => {
  if (!Number.isFinite(planId)) {
    void router.replace('/plans')
    return
  }
  void load()
})
</script>

<template>
  <div class="plan-content-page page">
    <PageHeader
      class="no-print"
      title="教案预览"
      :description="
        plan
          ? `${plan.contentTitle} · ${plan.course} · 第 ${plan.week} 周第 ${plan.session} 次课`
          : '校标纸面 / Markdown / JSON 多视图预览'
      "
    >
      <template #meta>
        <p v-if="plan" class="muted">
          v{{ plan.versionNo }}{{ requestedVersion ? '（指定历史版本）' : '' }} · 校标仿真预览 · 只读
        </p>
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
        <el-button @click="openDetail">返回详情</el-button>
        <el-button v-if="plan && canImport" type="primary" @click="openStudio">
          编辑新版本
        </el-button>
        <el-radio-group v-model="viewMode" size="default" aria-label="预览视图">
          <el-radio-button value="paper">校标纸面</el-radio-button>
          <el-radio-button value="markdown">Markdown</el-radio-button>
          <el-radio-button value="json">JSON</el-radio-button>
        </el-radio-group>
        <el-button @click="printPaper">打印 / PDF</el-button>
        <el-button :disabled="!markdown" @click="downloadMarkdown">下载 .md</el-button>
        <el-button v-if="viewMode === 'json'" @click="copyJson">复制 JSON</el-button>
        <el-button v-if="plan && canImport" :loading="importing" @click="openVersionPicker">
          上传包
        </el-button>
      </template>
    </PageHeader>

    <StatePanel
      v-if="booting"
      state="loading"
      title="正在读取教案正文…"
      description="正在构建校标纸面、时长分布与 Markdown 视图。"
    />

    <StatePanel
      v-else-if="detail.error.value"
      state="error"
      :title="detail.error.value.code"
      :description="detail.error.value.message"
      :trace-id="detail.error.value.traceId"
    >
      <template #action>
        <el-button @click="openDetail">返回详情</el-button>
        <el-button type="primary" @click="load">重试</el-button>
      </template>
    </StatePanel>

    <template v-else-if="plan && detail.data.value">
      <div class="proof-layout">
        <main class="proof-main">
          <PlanPaperPreview v-if="viewMode === 'paper'" :detail="detail.data.value" />
          <article v-else-if="viewMode === 'markdown'" class="proof-sheet" aria-label="Markdown 校样">
            <MarkdownView :markdown="markdown" />
          </article>
          <article v-else class="proof-sheet" aria-label="JSON 源码">
            <pre class="source-card"><code>{{ jsonText }}</code></pre>
          </article>
        </main>

        <aside class="proof-margin no-print" aria-label="目录、审查与证据">
          <section v-if="viewMode === 'paper'" class="toc-card">
            <h3 class="toc-title">文档大纲</h3>
            <ul class="toc-list">
              <li v-for="item in tocItems" :key="item.id">
                <button
                  type="button"
                  class="toc-link"
                  :class="{ 'is-sub': item.sub }"
                  @click="jumpTo(item.id)"
                >
                  {{ item.label }}
                </button>
              </li>
            </ul>
          </section>
          <PlanMargin
            :plan="plan"
            :latest-review="latestReview"
            :report-hash="reportHash"
            @detail="openDetail"
          />
        </aside>
      </div>

      <el-button class="margin-toggle no-print" type="primary" plain @click="marginOpen = true">
        审查与证据
      </el-button>

      <el-drawer v-model="marginOpen" title="审查与证据" size="min(420px, 92vw)">
        <div class="margin-drawer">
          <PlanMargin
            :plan="plan"
            :latest-review="latestReview"
            :report-hash="reportHash"
            @detail="openDetail"
          />
        </div>
      </el-drawer>
    </template>
  </div>
</template>

<style scoped>
.plan-content-page {
  gap: 16px;
}

.hidden-file {
  display: none;
}

.proof-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 24px;
  align-items: start;
}

.proof-main {
  min-width: 0;
}

.proof-sheet {
  min-width: 0;
  padding: 26px 32px 34px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
}

.source-card {
  margin: 0;
  padding: 16px;
  border: 1px solid var(--lpp-border-strong);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-nameplate);
  color: var(--lpp-nameplate-text);
  font-family: var(--lpp-mono);
  font-size: var(--lpp-font-xs);
  line-height: 1.65;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
}

.proof-margin {
  position: sticky;
  top: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.toc-card {
  padding: 14px 16px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
}

.toc-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 700;
  color: var(--lpp-ink);
}

.toc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.toc-link {
  width: 100%;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 4px 6px;
  border-radius: 6px;
  font-size: 12.5px;
  color: var(--lpp-ink-2);
  cursor: pointer;
}

.toc-link:hover {
  background: var(--lpp-accent-soft);
  color: var(--lpp-accent);
}

.toc-link.is-sub {
  padding-left: 16px;
  font-size: 12px;
  color: var(--lpp-muted);
}

.margin-toggle {
  display: none;
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 20;
}

@media (max-width: 1080px) {
  .proof-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .proof-margin {
    display: none;
  }
  .margin-toggle {
    display: inline-flex;
  }
}

@media print {
  .no-print {
    display: none !important;
  }
  .proof-layout {
    display: block;
  }
}
</style>
