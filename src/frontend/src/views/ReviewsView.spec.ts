import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createMemoryHistory, createRouter } from 'vue-router'

import ReviewsView from './ReviewsView.vue'
import type { ReviewListItem } from '@/api/models'

const listReviews = vi.fn()
const getReview = vi.fn()
const runAiReview = vi.fn()
const listPlans = vi.fn()
const copyText = vi.fn()

vi.mock('@/api/reviews', () => ({
  listReviews: (...args: unknown[]) => listReviews(...args),
  getReview: (...args: unknown[]) => getReview(...args),
  runAiReview: (...args: unknown[]) => runAiReview(...args),
}))

vi.mock('@/api/plans', () => ({
  listPlans: (...args: unknown[]) => listPlans(...args),
}))

vi.mock('@/utils/clipboard', () => ({
  copyText: (...args: unknown[]) => copyText(...args),
}))

vi.mock('@/api/meta', () => ({
  getMeta: () =>
    Promise.resolve({
      roles: [],
      taskStatuses: [],
      quadrants: [],
      defaultQuadrant: 'important_not_urgent',
      reviewStatuses: [
        { code: 'passed', label: '通过' },
        { code: 'needs_repair', label: '待修复' },
        { code: 'pending_reviewer', label: '待审' },
      ],
      limits: {
        passwordMinLength: 8,
        pageSizeDefault: 20,
        pageSizeMax: 100,
        packageMaxBytes: 1024,
        packageMaxFiles: 10,
        sampleMaxBytes: 1024,
      },
    }),
}))

const passedRow: ReviewListItem = {
  reviewId: 11,
  planId: 7,
  planVersionId: 33,
  versionNo: 1,
  round: 1,
  status: 'passed',
  reviewerMode: 'native_subagent',
  reportSha256: 'abc',
  reviewedAt: '2026-10-29T07:48:09.401234+00:00',
  teacher: '张老师',
  contentTitle: '一级考证辅导2',
  course: '信息技术',
  week: 2,
  session: 1,
  evidence: { complete: true, passed: 5, total: 5, gaps: [] },
  exportable: true,
}

const repairRow: ReviewListItem = {
  ...passedRow,
  reviewId: 12,
  planId: 8,
  planVersionId: 34,
  status: 'needs_repair',
  contentTitle: '待修复课',
  exportable: false,
}

async function mountView() {
  listReviews.mockReset()
  copyText.mockReset()
  getReview.mockReset()
  listReviews.mockResolvedValue({ items: [passedRow, repairRow], page: 1, pageSize: 20, total: 2 })
  copyText.mockResolvedValue(true)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/reviews', component: { template: '<div />' } },
      { path: '/plans/:id', component: { template: '<div />' } },
      { path: '/exports', component: { template: '<div />' } },
      { path: '/studio', component: { template: '<div />' } },
    ],
  })
  await router.push('/reviews')
  await router.isReady()
  const wrapper = mount(ReviewsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus, router] },
  })
  await flushPromises()
  return { wrapper, router }
}

function rowByTitle(wrapper: VueWrapper, title: string) {
  return wrapper.findAll('.el-table__row').find((row) => row.text().includes(title))
}

describe('ReviewsView', () => {
  it('opens the annotation drawer with findings', async () => {
    getReview.mockResolvedValue({
      review: passedRow,
      report: {},
      findings: [
        {
          id: 'f-1',
          severity: 'minor',
          status: 'open',
          hypothesis: '任务实施缺分钟合计',
          repair: '补齐 45 分钟合计',
          evidence: ['minutes=0'],
          affectedPaths: ['activityFlow'],
        },
      ],
      overrides: [],
      repairHistory: [],
      evidence: { complete: true, passed: 5, total: 5, gaps: [] },
    })
    const { wrapper } = await mountView()
    const row = rowByTitle(wrapper, '一级考证辅导2')!
    const button = row.findAll('button').find((item) => item.text() === '批注')
    expect(button).toBeTruthy()
    await button!.trigger('click')
    await flushPromises()
    expect(getReview).toHaveBeenCalledWith(11)
    wrapper.unmount()
  })

  it('renders review time in local format and keeps the raw value in title', async () => {
    const { wrapper } = await mountView()

    expect(wrapper.text()).toMatch(/\d{4}\/\d{2}\/\d{2} \d{2}:\d{2}/)
    expect(wrapper.text()).not.toContain('T07:48:09')
    expect(wrapper.find('[title="2026-10-29T07:48:09.401234+00:00"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('copies plan id and version id without leaving the page', async () => {
    const { wrapper, router } = await mountView()
    const row = rowByTitle(wrapper, '一级考证辅导2')!

    const planButton = row.findAll('button').find((button) => button.text() === '复制教案 ID')
    await planButton!.trigger('click')
    await flushPromises()
    expect(copyText).toHaveBeenCalledWith(7)

    const versionButton = row.findAll('button').find((button) => button.text() === '复制版本 ID')
    await versionButton!.trigger('click')
    await flushPromises()
    expect(copyText).toHaveBeenCalledWith(33)
    expect(router.currentRoute.value.path).toBe('/reviews')
    wrapper.unmount()
  })

  it('sends exportable rows to the export center with the version id prefilled', async () => {
    const { wrapper, router } = await mountView()
    const row = rowByTitle(wrapper, '一级考证辅导2')!

    const exportButton = row.findAll('button').find((button) => button.text() === '导出')
    expect(exportButton!.classes()).not.toContain('is-disabled')
    await exportButton!.trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.fullPath).toBe('/exports?planVersionId=33')
    wrapper.unmount()
  })

  it('disables export for rows the backend marks not exportable', async () => {
    const { wrapper } = await mountView()
    const row = rowByTitle(wrapper, '待修复课')!

    const exportButton = row.findAll('button').find((button) => button.text() === '导出')
    expect(exportButton!.classes()).toContain('is-disabled')
    await exportButton!.trigger('click')
    await flushPromises()
    expect(copyText).not.toHaveBeenCalledWith(34)
    wrapper.unmount()
  })

  it('omits sentinel filters and jumps from finding to studio rewrite', async () => {
    const { wrapper, router } = await mountView()
    getReview.mockResolvedValue({
      review: passedRow,
      report: {},
      findings: [
        {
          id: 'f-1',
          severity: 'minor',
          status: 'open',
          hypothesis: '任务实施缺必做说明',
          repair: '补充必做任务步骤',
          evidence: ['no must-do'],
          affectedPaths: ['activityFlow.taskImplementation'],
        },
      ],
      overrides: [],
      repairHistory: [],
      evidence: { complete: true, passed: 5, total: 5, gaps: [] },
    })
    expect(listReviews).toHaveBeenCalledWith({ page: 1, pageSize: 20 })
    const row = rowByTitle(wrapper, '一级考证辅导2')!
    const button = row.findAll('button').find((item) => item.text() === '批注')
    await button!.trigger('click')
    await flushPromises()
    await new Promise((resolve) => setTimeout(resolve, 20))
    const repairBtn = Array.from(document.body.querySelectorAll('.finding-actions button')).find(
      (item) => item.textContent?.includes('定位并 AI 修复此字段'),
    ) as HTMLButtonElement | undefined
    expect(repairBtn).toBeTruthy()
    repairBtn!.click()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/studio')
    expect(router.currentRoute.value.query.planId).toBe('7')
    expect(router.currentRoute.value.query.field).toBe('activityFlow.taskImplementation')
    expect(router.currentRoute.value.query.hint).toBe('补充必做任务步骤')
    wrapper.unmount()
  })
})
