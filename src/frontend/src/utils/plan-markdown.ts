import type { PlanDetail } from '@/api/models'

import { formatDateTime } from './datetime'
import { reviewStatusLabel } from './labels'
import { toPlanContentView } from './plan-content'
import { taskDraftKind } from './task-draft'

function cell(value: string): string {
  return value.replace(/\|/g, '\\|').replace(/\n/g, '<br>')
}

function section(title: string, value: string): string {
  return `## ${title}\n\n${value || '—'}\n`
}

export function buildPlanMarkdown(detail: PlanDetail): string {
  const draft = taskDraftKind(detail)
  const content = draft === 'legacy' ? {} : detail.currentVersion?.content ?? {}
  const view = toPlanContentView(content)
  const plan = detail.plan
  // 任务表单只确定课程、周次、课次和课题。校验用的学期、学时占位数字不应进入校样或下载稿。
  const taskValues: Record<string, string> = {
    course: plan.course, week: `第 ${plan.week} 周`, session: `第 ${plan.session} 次`,
  }
  const meta = draft
    ? view.meta.filter(({ key }) => key !== 'contentDetail')
        .map(({ key, label }) => ({ label, value: taskValues[key] ?? '待填写' }))
    : view.meta.filter((field) => field.value !== '—' || ['学校', '课程', '计划学时'].includes(field.label))
  const narrative = Object.fromEntries(view.narrative.map((field) => [field.key, field.value]))

  const lines: string[] = [
    `# ${plan.contentTitle}`,
    '',
    ...(draft ? [
      draft === 'legacy'
        ? '> 旧版占位模板可能包含其他课程的样例，已隐藏样例内容。请在插件端重新填写，原版本保留。'
        : '> 占位模板。请在插件端填写学年、学期、学时和教学内容，审查后上传新版本。',
      '',
    ] : []),
    `> ${plan.course} · 第 ${plan.week} 周第 ${plan.session} 次课 · ${plan.teacher}`,
    '',
    `- 状态：${reviewStatusLabel(plan.reviewStatus)}`,
    // 轮次只在真有审查记录时展示，避免与上一行「未审查」重复表达
    `- 版本：v${plan.versionNo}${plan.reviewRound === null ? '' : `（第 ${plan.reviewRound} 轮）`}`,
    `- planHash：\`${plan.planHash}\``,
    `- 入库时间：${formatDateTime(plan.versionCreatedAt)}`,
    '',
    '## 基本信息',
    '',
    '| 项目 | 内容 |',
    '| --- | --- |',
    ...meta.map((field) => `| ${field.label} | ${cell(field.value)} |`),
    '',
    section('教学目的', narrative.teachingPurpose),
    '## 教学目标',
    '',
    '### 知识目标',
    '',
    narrative.knowledgeGoals,
    '',
    '### 能力目标',
    '',
    narrative.abilityGoals,
    '',
    '### 素质目标',
    '',
    narrative.qualityGoals,
    '',
    section('重点难点', narrative.keyPoints),
    section('教学方法', narrative.teachingMethods),
    section('教学资源', narrative.teachingResources),
    '## 八步流程',
    '',
    '| 环节 | 分钟 | 教师活动 / 内容 | 学生活动 | 证据 |',
    '| --- | ---: | --- | --- | --- |',
    ...view.activities.map(
      (activity) =>
        `| ${cell(activity.title)} | ${activity.minutes ?? '—'} | ${cell(activity.mainContent || '—')} | ${cell(activity.studentActivity || '—')} | ${cell(activity.evidence || '—')} |`,
    ),
    '',
  ]

  const reflection = view.activities.find((activity) => activity.key === 'reflection')
  lines.push(section('教学反思', reflection?.mainContent || ''))
  return lines.join('\n')
}
