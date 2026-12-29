import { afterEach, describe, expect, it, vi } from 'vitest'

import { docxFilename, sanitizeFilename, saveBlob, taskPackageFilename } from './download'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('download', () => {
  it('removes characters that are invalid in file names', () => {
    expect(sanitizeFilename('lesson/plan:2?.docx')).toBe('lesson-plan-2-.docx')
    expect(sanitizeFilename('   ')).toBe('download')
  })

  it('任务包和教案保留业务标识，标题不允许覆盖扩展名或创建路径', () => {
    const task = { taskId: 9, week: 2, session: 1, title: '  E2E测试/二次函数:图像?  ' }
    const job = { planId: 3, versionNo: 2, contentTitle: '数据类型、变量与常量' }
    expect(taskPackageFilename(task)).toBe('task-9-2-1-E2E测试-二次函数-图像-.zip')
    expect(docxFilename(job)).toBe('plan-3-v2-数据类型、变量与常量.docx')
    expect(taskPackageFilename({ ...task, title: '' })).toBe('task-9-2-1.zip')
    expect(docxFilename({ ...job, contentTitle: '   ' })).toBe('plan-3-v2.docx')
  })

  it('超长标题保留文件后缀，避免双向字符改变扩展名的显示顺序', () => {
    const name = docxFilename({ planId: 13, versionNo: 12, contentTitle: '\u202e' + '📝'.repeat(300) })
    expect(name.startsWith('plan-13-v12-')).toBe(true)
    expect(name.endsWith('.docx')).toBe(true)
    expect(name).not.toContain('\u202e')
    expect(name.length).toBeLessThan(150)
    expect(decodeURIComponent(encodeURIComponent(name))).toBe(name)
  })

  it('creates an anchor with a safe download name', () => {
    vi.useFakeTimers()
    const create = vi.fn(() => 'blob:mock')
    const revoke = vi.fn()
    vi.stubGlobal('URL', { ...URL, createObjectURL: create, revokeObjectURL: revoke })
    let clickedDownload: string | null = null
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        clickedDownload = this.download
      })
    saveBlob(new Blob(['x']), 'a/b.docx')
    expect(create).toHaveBeenCalled()
    expect(click).toHaveBeenCalled()
    expect(clickedDownload).toBe('a-b.docx')
    expect(revoke).not.toHaveBeenCalled()
    vi.runAllTimers()
    expect(revoke).toHaveBeenCalledWith('blob:mock')
  })
})
