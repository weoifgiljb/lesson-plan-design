<script setup lang="ts">
import { computed, reactive, ref } from 'vue'

import {
  createSample,
  downloadSample,
  getSample,
  listSamples,
  type SampleQuery,
} from '@/api/samples'
import type { SampleDetail, SampleItem } from '@/api/models'
import AppIcon from '@/components/AppIcon.vue'
import { useApiRequest } from '@/composables/useApiRequest'
import { copyText } from '@/utils/clipboard'
import { saveBlob } from '@/utils/download'
import { sealSuccess } from '@/utils/seal-toast'

const filters = reactive({ course: '', week: '', page: 1, pageSize: 20 })

const query = computed<SampleQuery>(() => {
  const payload: SampleQuery = { page: filters.page, pageSize: filters.pageSize }
  if (filters.course.trim()) payload.course = filters.course.trim()
  if (filters.week.trim()) payload.week = Number(filters.week)
  return payload
})

const { data, loading, error, load } = useApiRequest(() => listSamples(query.value), {
  immediate: true,
})

const rows = computed<SampleItem[]>(() => data.value?.items ?? [])
const total = computed(() => data.value?.total ?? 0)

const uploadError = ref('')
const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const detail = ref<SampleDetail | null>(null)
const detailError = ref('')
const detailOpen = ref(false)
const detailTab = ref<'fields' | 'json'>('fields')

const FIELD_LABELS: Record<string, string> = {
  school: '学校',
  academicYear: '学年',
  semester: '学期',
  course: '课程',
  teachingGroup: '教研组',
  teacher: '教师',
  teachingObject: '授课对象',
  teachDate: '授课日期',
  contentTitle: '课题',
  contentDetail: '内容说明',
  plannedHours: '学时',
  teachingPurpose: '教学目的',
  knowledgeGoals: '知识目标',
  abilityGoals: '能力目标',
  qualityGoals: '素质目标',
  keyPoints: '教学重点',
  difficultPoints: '教学难点',
}

const detailFields = computed(() => {
  const raw = (detail.value?.content ?? {}) as Record<string, unknown>
  return Object.entries(FIELD_LABELS)
    .map(([key, label]) => {
      const value = raw[key]
      if (value === null || value === undefined || value === '') return null
      return { key, label, value: String(value) }
    })
    .filter((item): item is { key: string; label: string; value: string } => item !== null)
})

const detailJson = computed(() => JSON.stringify(detail.value?.content ?? {}, null, 2))

function shortHash(hash: string | null | undefined): string {
  if (!hash) return '—'
  return hash.length > 16 ? `${hash.slice(0, 8)}…${hash.slice(-6)}` : hash
}

async function copyHash(hash: string | null | undefined): Promise<void> {
  if (!hash) return
  if (await copyText(hash)) sealSuccess('已复制 planHash')
}

async function copyJson(): Promise<void> {
  if (!detail.value) return
  if (await copyText(detailJson.value)) sealSuccess('已复制 JSON')
}

function openUploadPicker(): void {
  if (uploading.value) return
  fileInput.value?.click()
}

async function onUpload(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true
  uploadError.value = ''
  try {
    await createSample(file)
    await load()
    sealSuccess('样例已上传')
  } catch (caught) {
    uploadError.value = caught instanceof Error ? caught.message : '上传失败'
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function openDetail(row: SampleItem): Promise<void> {
  detailOpen.value = true
  detailTab.value = 'fields'
  detail.value = null
  detailError.value = ''
  try {
    detail.value = await getSample(row.sampleId)
  } catch (caught) {
    detailError.value = caught instanceof Error ? caught.message : '详情加载失败'
  }
}

async function download(row: Pick<SampleItem, 'sampleId' | 'title'>): Promise<void> {
  try {
    const blob = await downloadSample(row.sampleId)
    saveBlob(blob, `sample-${row.sampleId}.json`)
  } catch (caught) {
    detailError.value = caught instanceof Error ? caught.message : '下载失败'
    detailOpen.value = true
  }
}
</script>

<template>
  <section class="samples">
    <header class="head">
      <div>
        <h1>样例库</h1>
        <p class="lead">通过校验的参考样例，可直接下载。</p>
      </div>
      <div class="actions">
        <el-input v-model="filters.course" class="filter" placeholder="课程" clearable />
        <el-input v-model="filters.week" class="filter-sm" placeholder="周次" clearable />
        <input
          ref="fileInput"
          class="hidden-file"
          type="file"
          accept="application/json,.json"
          :disabled="uploading"
          @change="onUpload"
        />
        <el-button
          type="primary"
          class="icon-btn"
          title="上传样例"
          aria-label="上传样例"
          :loading="uploading"
          @click="openUploadPicker"
        >
          <AppIcon v-if="!uploading" name="upload" :size="15" />
          <span class="sr-only">上传样例</span>
        </el-button>
      </div>
    </header>

    <el-alert v-if="uploadError" type="error" :closable="false" show-icon :title="uploadError" />
    <el-alert
      v-if="error"
      type="error"
      :closable="false"
      show-icon
      :title="error.message"
      :description="error.traceId ? `traceId: ${error.traceId}` : ''"
    />

    <div class="shelf" v-loading="loading">
      <article
        v-for="row in rows"
        :key="row.sampleId"
        class="sample-card"
        tabindex="0"
        @click="openDetail(row)"
        @keyup.enter.self="openDetail(row)"
      >
        <div class="sample-cover" :class="{ 'is-incomplete': !row.complete || !row.valid }">
          <span class="cover-initial">{{ row.course?.slice(0, 1) || '课' }}</span>
          <span class="cover-week">第 {{ row.week }} 周</span>
        </div>
        <div class="sample-body">
          <h2>{{ row.title }}</h2>
          <p>{{ row.course }} · 第 {{ row.week }} 周第 {{ row.session }} 次</p>
          <div class="sample-meta">
            <el-tag :type="row.complete && row.valid ? 'success' : 'warning'" disable-transitions>
              {{ row.complete && row.valid ? '可用' : '不完整' }}
            </el-tag>
            <span>规则 {{ row.ruleVersion }}</span>
          </div>
        </div>
        <div class="sample-actions">
          <el-button
            class="icon-action"
            link
            type="primary"
            title="预览"
            aria-label="预览"
            @click.stop="openDetail(row)"
          >
            <AppIcon name="eye" :size="16" />
            <span class="sr-only">预览</span>
          </el-button>
          <el-button
            class="icon-action"
            link
            type="primary"
            title="下载"
            aria-label="下载"
            @click.stop="download(row)"
          >
            <AppIcon name="download" :size="16" />
            <span class="sr-only">下载</span>
          </el-button>
        </div>
      </article>

      <div v-if="!rows.length && !loading" class="empty">
        <p class="empty-title">暂无样例</p>
        <p class="empty-desc">上传通过校验的教案 JSON 即可添加。</p>
      </div>
    </div>

    <footer v-if="total > filters.pageSize" class="pager">
      <el-pagination
        v-model:current-page="filters.page"
        :page-size="filters.pageSize"
        :total="total"
        layout="prev, pager, next"
        background
        @current-change="load()"
      />
    </footer>

    <el-drawer v-model="detailOpen" title="样例详情" size="min(560px, 94vw)">
      <el-alert v-if="detailError" type="error" :closable="false" show-icon :title="detailError" />
      <template v-if="detail">
        <div class="drawer-head">
          <div>
            <h3>{{ detail.title }}</h3>
            <p>{{ detail.course }} · 第 {{ detail.week }} 周第 {{ detail.session }} 次</p>
          </div>
          <el-tag :type="detail.complete ? 'success' : 'warning'" disable-transitions>
            {{ detail.complete ? '完整' : '不完整' }}
          </el-tag>
        </div>

        <dl class="meta">
          <div class="meta-row">
            <dt>planHash</dt>
            <dd class="meta-hash">
              <span class="mono" :title="detail.planHash">{{ shortHash(detail.planHash) }}</span>
              <button
                v-if="detail.planHash"
                type="button"
                class="hash-copy"
                title="复制完整 planHash"
                aria-label="复制 planHash"
                @click="copyHash(detail.planHash)"
              >
                复制
              </button>
            </dd>
          </div>
          <div v-if="detail.assetsOk === false" class="meta-row">
            <dt>资产校验</dt>
            <dd><span class="warn">哈希不一致</span></dd>
          </div>
        </dl>

        <div class="drawer-bar">
          <div class="tab-switch" role="group" aria-label="内容视图">
            <button
              type="button"
              :class="{ 'is-active': detailTab === 'fields' }"
              @click="detailTab = 'fields'"
            >
              内容
            </button>
            <button
              type="button"
              :class="{ 'is-active': detailTab === 'json' }"
              @click="detailTab = 'json'"
            >
              JSON
            </button>
          </div>
          <div class="drawer-bar__actions">
            <button v-if="detailTab === 'json'" type="button" class="mini-btn" @click="copyJson">
              复制
            </button>
            <button type="button" class="mini-btn mini-btn--primary" @click="download(detail)">
              <AppIcon name="download" :size="13" />
              下载
            </button>
          </div>
        </div>

        <dl v-if="detailTab === 'fields' && detailFields.length" class="fields-list">
          <div v-for="field in detailFields" :key="field.key" class="field-item">
            <dt>{{ field.label }}</dt>
            <dd>{{ field.value }}</dd>
          </div>
        </dl>
        <p v-else-if="detailTab === 'fields'" class="loading">暂无可展示的结构字段，可切换 JSON 查看。</p>
        <pre v-else class="json">{{ detailJson }}</pre>
      </template>
      <p v-else-if="!detailError" class="loading">加载中…</p>
    </el-drawer>
  </section>
</template>

<style scoped>
.samples {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  justify-content: space-between;
}

.head h1 {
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

.actions {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface-2);
}

.actions :deep(.el-input__wrapper) {
  min-height: 32px;
  background: var(--lpp-surface);
}

.filter {
  width: 130px;
}

.filter-sm {
  width: 90px;
}

.hidden-file {
  display: none;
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
  margin: 0;
  border-radius: var(--lpp-radius-control);
}

.icon-action:hover {
  background: var(--lpp-primary-soft);
}

.shelf {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  min-height: 240px;
}

.sample-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  box-shadow: var(--lpp-shadow-paper);
  cursor: pointer;
  overflow: hidden;
}

.sample-card:hover,
.sample-card:focus-visible {
  border-color: var(--lpp-primary);
}

.sample-cover {
  position: relative;
  display: flex;
  aspect-ratio: 3 / 2;
  align-items: center;
  justify-content: center;
  background:
    linear-gradient(135deg, transparent 49.5%, var(--lpp-paper-line) 50%, transparent 50.5%),
    var(--lpp-surface-2);
  border-bottom: 1px solid var(--lpp-border);
}

.sample-cover.is-incomplete {
  background: var(--lpp-warning-soft);
}

.cover-initial {
  color: var(--lpp-brass-ink);
  font-family: var(--lpp-font-display);
  font-size: 44px;
  opacity: 0.55;
}

.cover-week {
  position: absolute;
  right: 10px;
  bottom: 8px;
  color: var(--lpp-text-muted);
  font-family: var(--lpp-font-numeric);
  font-size: var(--lpp-font-xs);
}

.sample-body {
  display: grid;
  gap: 5px;
  padding: 12px 14px 8px;
}

.sample-body h2 {
  overflow: hidden;
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-md);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sample-body p {
  overflow: hidden;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sample-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.sample-actions {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
  margin-top: auto;
  padding: 4px 10px 10px;
}

.empty {
  grid-column: 1 / -1;
  display: grid;
  place-content: center;
  gap: 6px;
  min-height: 220px;
  padding: 24px;
  border: 1px dashed var(--lpp-border-strong);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  text-align: center;
}

.empty-title {
  margin: 0;
  font-size: 15px;
}

.empty-desc {
  margin: 0;
  font-size: 13px;
  color: var(--lpp-text-muted);
}

.pager {
  display: flex;
  justify-content: flex-end;
}

.drawer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--lpp-border);
}

.drawer-head h3 {
  margin: 0;
  color: var(--lpp-text);
  font-family: var(--lpp-font-display);
  font-size: var(--lpp-font-lg);
  font-weight: 600;
  line-height: 1.3;
}

.drawer-head p {
  margin: 4px 0 0;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
}

.meta {
  display: flex;
  flex-direction: column;
  margin: 0 0 14px;
  font-size: var(--lpp-font-xs);
}

.meta-row {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid var(--lpp-paper-line);
}

.meta dt {
  color: var(--lpp-text-muted);
}

.meta dd {
  margin: 0;
  min-width: 0;
}

.meta-hash {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.mono {
  font-family: var(--lpp-mono);
  color: var(--lpp-text);
}

.hash-copy {
  padding: 1px 7px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-tag);
  background: var(--lpp-surface-2);
  color: var(--lpp-primary);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.hash-copy:hover {
  border-color: var(--lpp-primary);
  background: var(--lpp-primary-soft);
}

.drawer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.tab-switch {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface-2);
}

.tab-switch button {
  height: 26px;
  padding: 0 12px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--lpp-text-muted);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.tab-switch button.is-active {
  background: var(--lpp-surface);
  color: var(--lpp-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(30, 42, 36, 0.08);
}

.drawer-bar__actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.mini-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface);
  color: var(--lpp-text);
  font-size: var(--lpp-font-xs);
  cursor: pointer;
}

.mini-btn:hover {
  background: var(--lpp-row-hover);
  border-color: var(--lpp-border-strong);
}

.mini-btn--primary {
  border-color: var(--lpp-primary);
  background: var(--lpp-primary);
  color: var(--lpp-surface);
}

.mini-btn--primary:hover {
  background: var(--lpp-primary-hover);
  border-color: var(--lpp-primary-hover);
}

.fields-list {
  display: flex;
  flex-direction: column;
  margin: 0;
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-surface);
  overflow: hidden;
}

.field-item {
  display: grid;
  grid-template-columns: 80px minmax(0, 1fr);
  gap: 10px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--lpp-paper-line);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
}

.field-item:last-child {
  border-bottom: 0;
}

.field-item dt {
  color: var(--lpp-text-muted);
}

.field-item dd {
  margin: 0;
  color: var(--lpp-text);
  white-space: pre-wrap;
  word-break: break-word;
}

.warn {
  color: var(--lpp-warning);
}

.json {
  margin: 0;
  max-height: 62vh;
  overflow: auto;
  padding: 14px;
  border: 1px solid var(--lpp-border-strong);
  border-radius: var(--lpp-radius-card);
  background: var(--lpp-nameplate);
  color: var(--lpp-nameplate-text);
  font-family: var(--lpp-mono);
  font-size: var(--lpp-font-xs);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.loading {
  color: var(--lpp-text-muted);
}

@media (max-width: 1100px) {
  .shelf {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 767px) {
  .head,
  .actions {
    align-items: stretch;
  }

  .actions {
    flex-wrap: wrap;
  }

  .shelf {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
