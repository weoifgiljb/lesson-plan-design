import { describe, expect, it } from 'vitest'

import type { PlanDetail } from '@/api/models'
import { buildPlanMarkdown } from './plan-markdown'

const detail: PlanDetail = {
  plan: {
    planId: 1,
    contentTitle: '一级考证辅导2',
    course: '信息技术',
    week: 2,
    session: 1,
    ownerId: 1,
    teacher: '张老师',
    versionNo: 2,
    planHash: 'plan-hash',
    reviewStatus: 'passed',
    reviewRound: 1,
    versionCreatedAt: '2026-10-30T02:00:00+00:00',
  },
  currentVersion: {
    versionNo: 2,
    planHash: 'plan-hash',
    createdAt: '2026-10-30T02:00:00+00:00',
    content: {
      school: '东莞经贸学校',
      academicYear: '2024-2025',
      semester: 2,
      course: '信息技术',
      plannedHours: 2,
      teachingPurpose: '巩固知识',
      knowledgeGoals: '知识目标文本',
      abilityGoals: '能力目标文本',
      qualityGoals: '素质目标文本',
      keyPoints: '重点 | 难点',
      teachingMethods: '讲授法',
      teachingResources: '机房',
      activityFlow: {
        introduction: '复习',
        learningGoals: { mainContent: '明确目标', minutes: 3, evidence: '任务单' },
        knowledgeLearning: '',
        taskImplementation: { mainContent: '完成任务', minutes: 20, studentActivity: '实操' },
        assessment: '',
        summary: '',
        homework: '',
        reflection: '学生完成度良好',
      },
    },
  },
  latestReview: null,
}

describe('buildPlanMarkdown', () => {
  const task = {
    ...detail,
    plan: {
      ...detail.plan, contentTitle: '二次函数', course: '数学', reviewStatus: null, reviewRound: null,
    },
    currentVersion: { ...detail.currentVersion!, source: 'draft' },
  }

  it('旧平台草稿保留课题和周次，隐藏历史样例及陈旧元数据，原始内容不变', () => {
    const markdown = buildPlanMarkdown(task)
    expect(markdown).toContain('占位模板')
    expect(markdown).toContain('旧版')
    expect(markdown).toContain('二次函数')
    expect(markdown).toContain('数学 · 第 2 周第 1 次课')
    expect(markdown).toContain('| 学年 | 待填写 |')
    expect(markdown).not.toMatch(/信息技术|2024-2025|巩固知识|学生完成度良好|东莞经贸学校/)
    expect(task.currentVersion.content?.academicYear).toBe('2024-2025')
  })

  it('占位模板的学期和课时不展示校验用的数值，保留填写引导', () => {
    const markdown = buildPlanMarkdown({
      ...task,
      currentVersion: {
        ...task.currentVersion,
        content: {
          contentDetail: '【占位模板】按课题补充', semester: 1, plannedHours: 1,
          teachingPurpose: '【待填写】本节课的教学目的',
        },
      },
    })
    expect(markdown).toContain('占位模板')
    expect(markdown).toContain('【待填写】本节课的教学目的')
    expect(markdown).toContain('| 学期 | 待填写 |')
    expect(markdown).toContain('| 计划学时 | 待填写 |')
    expect(markdown).not.toMatch(/第 1 学期|1 学时/)
  })

  it('普通导入和已有审查记录的版本不能误标为占位草稿', () => {
    for (const row of [
      { ...task, currentVersion: { ...task.currentVersion, source: 'import' } },
      { ...task, plan: detail.plan },
      { ...task, latestReview: { round: 1, status: 'passed', reportSha256: 'report' } },
    ]) {
      const markdown = buildPlanMarkdown(row)
      expect(markdown).not.toContain('占位模板')
      expect(markdown).toContain('巩固知识')
      expect(markdown).toContain('2 学时')
    }
  })

  it('renders the full lesson as markdown tables and sections', () => {
    const markdown = buildPlanMarkdown(detail)
    expect(markdown).toContain('# 一级考证辅导2')
    expect(markdown).toContain('> 信息技术 · 第 2 周第 1 次课 · 张老师')
    expect(markdown).toContain('| 学校 | 东莞经贸学校 |')
    expect(markdown).toContain('## 教学目的')
    expect(markdown).toContain('## 教学目标')
    expect(markdown).toContain('### 知识目标')
    expect(markdown).toContain('## 八步流程')
    expect(markdown).toContain('| 一、导入 | — | 复习 | — | — |')
    expect(markdown).toContain('| 四、工作任务实施 | 20 | 完成任务 | 实操 | — |')
    expect(markdown).toContain('## 教学反思')
    expect(markdown).toContain('学生完成度良好')
    expect(markdown).toContain('重点 | 难点')
    expect(markdown).not.toContain('undefined')
  })

  it('marks a draft version as unreviewed instead of printing null', () => {
    const draft: PlanDetail = {
      ...detail,
      plan: { ...detail.plan, reviewStatus: null, reviewRound: null },
    }
    const markdown = buildPlanMarkdown(draft)
    expect(markdown).toContain('未审查')
    // 「未审查」只出现在状态行；版本行不再重复，也不打印 null
    expect(markdown).toContain('- 版本：v2\n')
    expect(markdown).not.toContain('null')
    expect(markdown).not.toContain('尚未审查')
  })
})
