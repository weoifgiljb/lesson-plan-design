import type { PlanDetail } from '@/api/models'

/** 仅凭审查状态为空或正文包含提示词无法判断来源，只有明确来自任务的未审查版本才按模板展示。 */
export function taskDraftKind(detail: PlanDetail | null): 'template' | 'legacy' | null {
  const version = detail?.currentVersion
  if (!detail || version?.source !== 'draft' || detail.latestReview || detail.plan.reviewStatus || version.status) {
    return null
  }
  // 老模板可能带有其他课程的样例，缺少新版标记时只展示任务身份，原版本和哈希保持不变。
  const marker = version.content?.contentDetail
  return typeof marker === 'string' && marker.startsWith('【占位模板】') ? 'template' : 'legacy'
}
