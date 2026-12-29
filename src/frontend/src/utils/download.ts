import type { ExportJob, TaskItem } from '@/api/models'

const INVALID_FILENAME = /[<>:"/\\|?*\u0000-\u001f\u202a-\u202e\u2066-\u2069]/g

export function sanitizeFilename(filename: string, fallback = 'download'): string {
  const cleaned = filename.replace(INVALID_FILENAME, '-').replace(/\s+/g, ' ').trim()
  return cleaned || fallback
}

/** 仅截短课题，给 Windows 下载目录、业务编号和真实扩展名留出空间。按字符截取避免截断代理对。 */
function titleSuffix(title: string): string {
  const clean = sanitizeFilename(title || '', '')
  const short = Array.from(clean).slice(0, 48).join('').replace(/[. ]+$/, '')
  return short ? `-${short}` : ''
}

export function taskPackageFilename(task: Pick<TaskItem, 'taskId' | 'week' | 'session' | 'title'>): string {
  return `task-${task.taskId}-${task.week}-${task.session}${titleSuffix(task.title)}.zip`
}

export function docxFilename(job: Pick<ExportJob, 'planId' | 'versionNo' | 'contentTitle'>): string {
  return `plan-${job.planId}-v${job.versionNo}${titleSuffix(job.contentTitle)}.docx`
}

/** Blob URL 不携带原响应的 Content-Disposition，必须显式指定浏览器下载名。 */
export function saveBlob(blob: Blob, filename: string): void {
  if (typeof document === 'undefined') return
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = sanitizeFilename(filename)
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 0)
}
