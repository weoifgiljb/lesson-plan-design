// v2.2 完整冒烟 + 端到端测试（SMK-FE-01 ~ SMK-FE-11）
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { chromium } from 'playwright'

const base = process.env.BASE_URL || 'http://127.0.0.1:5174'
const outDir = process.env.E2E_DIR || '.qa/e2e-smoke'
mkdirSync(outDir, { recursive: true })

const stamp = Date.now().toString(36)
const username = `e2ef${stamp}`
const initPassword = 'E2eInit2026'
const finalPassword = 'E2eFinal2026'
const title = `冒烟E2E测试-${stamp.slice(-4)}`

const pageErrors = []
const httpErrors = []
const results = []

function assert(cond, msg) {
  if (!cond) throw new Error(msg)
}

async function step(code, name, fn) {
  const start = Date.now()
  try {
    await fn()
    const ms = Date.now() - start
    results.push({ code, name, ok: true, ms })
    console.log(`PASS [${ms}ms] ${code} ${name}`)
  } catch (err) {
    const ms = Date.now() - start
    results.push({ code, name, ok: false, ms, error: err.message })
    console.error(`FAIL [${ms}ms] ${code} ${name}: ${err.message}`)
    throw err
  }
}

const browser = await chromium.launch({ channel: 'msedge', args: ['--enable-unsafe-swiftshader'] })
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  reducedMotion: 'reduce',
  colorScheme: 'light',
  acceptDownloads: true,
})
const page = await context.newPage()

page.on('pageerror', (err) => pageErrors.push(err.message))
page.on('response', (res) => {
  if (res.status() >= 400 && !res.url().includes('/api/v1/auth/me')) {
    httpErrors.push(`${res.status()} ${res.request().method()} ${res.url()}`)
  }
})

let createdPlanUrl = ''

try {
  await step('SMK-FE-11', '未登录访问 /studio 重定向到登录页', async () => {
    await page.goto(`${base}/studio`, { waitUntil: 'networkidle' })
    await page.waitForURL(/\/login/, { timeout: 8000 })
    assert(page.url().includes('redirect='), `缺少 redirect 参数：${page.url()}`)
  })

  await step('AUTH', '注册并登录测试教师、完成首次改密', async () => {
    await page.goto(`${base}/register`, { waitUntil: 'networkidle' })
    await page.getByLabel('用户名').fill(username)
    await page.getByLabel('姓名').fill('冒烟测试教师')
    await page.getByLabel('口令', { exact: true }).fill(initPassword)
    await page.getByLabel('确认口令').fill(initPassword)
    await page.getByRole('button', { name: /注册/ }).click()
    await page.waitForURL(/\/login\?registered=1|\/change-password/, { timeout: 10000 })
    if (page.url().includes('/login')) {
      await page.getByLabel('用户名').fill(username)
      await page.locator('input[type="password"]').first().fill(initPassword)
      await page.getByRole('button', { name: /登录/ }).click()
      await page.waitForURL(/\/change-password/, { timeout: 10000 })
    }
    await page.getByLabel('当前口令').fill(initPassword)
    await page.getByLabel('新口令', { exact: true }).fill(finalPassword)
    await page.getByLabel('确认新口令').fill(finalPassword)
    await page.getByRole('button', { name: /保存|确认|修改/ }).click()
    await page.waitForURL((u) => u.pathname === '/login' || u.pathname === '/dashboard', { timeout: 10000 })
    if (page.url().includes('/login')) {
      await page.getByLabel('用户名').fill(username)
      await page.locator('input[type="password"]').first().fill(finalPassword)
      await page.getByRole('button', { name: /登录/ }).click()
      await page.waitForURL((u) => u.pathname === '/dashboard', { timeout: 10000 })
    }
  })

  await step('SMK-FE-01', '教案库点击「新建 / AI 生成」进入 /studio', async () => {
    await page.goto(`${base}/plans`, { waitUntil: 'networkidle' })
    const btn = page.getByRole('button', { name: '新建 / AI 生成' })
    await btn.waitFor({ state: 'visible', timeout: 8000 }).catch(async () => {
      throw new Error(`按钮未出现，当前 URL=${page.url()}，标题=${await page.title()}`)
    })
    await btn.click()
    await page.waitForURL(/\/studio/, { timeout: 8000 })
    await page.getByRole('heading', { name: '教案生成工作台' }).waitFor({ state: 'visible' })
  })

  await step('SMK-FE-02', '金标准样例一键套用并保留自定义课题', async () => {
    await page.getByPlaceholder('例如：一级考证辅导2').fill(title)
    await page.getByPlaceholder('例如：计算机2301').fill('24计算机1班')
    await page.locator('.qs-sample-select').click()
    await page.locator('.el-select-dropdown__item').first().waitFor({ state: 'visible', timeout: 8000 })
    await page.locator('.el-select-dropdown__item').first().click()
    await page.getByRole('button', { name: '套用样例' }).click()
    await page.waitForFunction(() => {
      const el = document.querySelector('.score-num')
      return el && Number(el.textContent?.trim()) >= 70
    }, { timeout: 8000 })
    const keptTitle = await page.getByPlaceholder('例如：一级考证辅导2').inputValue()
    assert(keptTitle === title, `套用样例后课题被覆盖：${keptTitle}`)
  })

  await step('SMK-FE-03', 'AI 智能起草未配置 Key 自动降级', async () => {
    await page.getByRole('button', { name: 'AI 智能起草' }).click()
    const dialog = page.getByRole('dialog', { name: 'AI 智能起草教案' })
    await dialog.waitFor({ state: 'visible' })
    await dialog.getByRole('button', { name: '开始起草' }).click()
    await dialog.waitFor({ state: 'hidden', timeout: 15000 })
    await page.locator('.el-alert--warning').waitFor({ state: 'visible', timeout: 8000 })
  })

  await step('SMK-FE-04', '八步流程时长汇总与偏少/匹配/超时徽章', async () => {
    await page.getByRole('tab', { name: /4\. 八步流程/ }).click()
    const minInputs = page.locator('.step-min-input input')
    const setMins = async (arr) => {
      for (let i = 0; i < 8; i++) {
        await minInputs.nth(i).fill(String(arr[i]))
        await minInputs.nth(i).dispatchEvent('change')
      }
    }
    await setMins([5, 5, 10, 20, 5, 5, 0, 0])
    assert((await page.locator('.minutes-summary').innerText()).includes('差'), '偏少徽章未出现')
    await setMins([5, 5, 20, 40, 10, 5, 5, 0])
    assert((await page.locator('.minutes-summary').innerText()).includes('恰好匹配'), '恰好匹配徽章未出现')
    await setMins([10, 10, 30, 45, 15, 10, 5, 0])
    assert((await page.locator('.minutes-summary').innerText()).includes('超时'), '超时徽章未出现')
    await setMins([5, 5, 20, 40, 10, 5, 5, 0])
  })

  await step('SMK-FE-05', '清空知识目标触发校验失败提示', async () => {
    await page.getByRole('tab', { name: /2\. 目的与三维目标/ }).click()
    const kg = page.locator('.el-form-item', { hasText: '知识目标' }).locator('textarea')
    const savedText = await kg.inputValue()
    await kg.fill('')
    await page.getByRole('button', { name: '校验与评分' }).click()
    await page.waitForFunction(() => {
      const txt = document.querySelector('.studio-side')?.textContent || ''
      return txt.includes('待改')
    }, { timeout: 8000 })
    await kg.fill(savedText || '能说出核心概念与操作步骤。')
    await page.getByRole('button', { name: '校验与评分' }).click()
    await page.waitForFunction(() => {
      const txt = document.querySelector('.studio-side')?.textContent || ''
      return txt.includes('通过')
    }, { timeout: 8000 })
  })

  await step('SMK-FE-06', '保存 v1 并跳转高保真预览', async () => {
    await page.getByRole('button', { name: '保存为新版本' }).click()
    await page.waitForURL(/\/plans\/\d+\/content/, { timeout: 12000 })
    createdPlanUrl = page.url()
    await page.locator('.a4-sheet').waitFor({ state: 'visible', timeout: 10000 })
    assert((await page.locator('.a4-sheet').innerText()).includes('v1'), '预览页未显示 v1')
  })

  await step('SMK-FE-07', '修订保存 v2 不覆盖 v1', async () => {
    await page.getByRole('button', { name: '编辑新版本' }).click()
    await page.waitForURL(/\/studio\?planId=\d+/, { timeout: 8000 })
    await page.waitForFunction(() => {
      const el = document.querySelector('.score-num')
      return el && /^\d+$/.test(el.textContent?.trim() || '')
    }, { timeout: 10000 })
    await page.getByRole('button', { name: '保存为新版本' }).click()
    await page.waitForURL(/\/plans\/\d+\/content/, { timeout: 12000 })
    await page.locator('.a4-sheet').waitFor({ state: 'visible', timeout: 10000 })
    const sheetText = await page.locator('.a4-sheet').innerText()
    assert(sheetText.includes('v2'), `期望显示 v2，实际未找到：${sheetText.slice(0, 200)}`)
  })

  await step('SMK-FE-08', '三视图切换与下载 .md', async () => {
    const [dl] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: '下载 .md' }).click(),
    ])
    assert(dl.suggestedFilename().endsWith('.md'), `下载文件名不是 .md：${dl.suggestedFilename()}`)

    await page.locator('label', { hasText: 'Markdown' }).click()
    await page.locator('article[aria-label="Markdown 校样"]').waitFor({ state: 'visible' })
    await page.locator('label', { hasText: 'JSON' }).click()
    await page.locator('article[aria-label="JSON 源码"] code').waitFor({ state: 'visible' })
    await page.locator('label', { hasText: '校标纸面' }).click()
    await page.locator('.a4-sheet').waitFor({ state: 'visible' })
  })

  await step('SMK-FE-09', '文档大纲跳转与打印样式隐藏辅助栏', async () => {
    await page.getByRole('button', { name: /三、八步流程/ }).click()
    assert(await page.locator('#sec-flow').isVisible(), '八步流程不可见')
    await page.emulateMedia({ media: 'print' })
    const timelineVisible = await page.locator('.timeline-bar').isVisible()
    assert(!timelineVisible, '打印态未隐藏 .timeline-bar')
    await page.emulateMedia({ media: 'screen' })
  })

  await step('SMK-FE-10', '移动端 390×844 窄屏适配', async () => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(createdPlanUrl, { waitUntil: 'networkidle' })
    await page.locator('.a4-sheet').waitFor({ state: 'visible', timeout: 8000 })
    await page.screenshot({ path: join(outDir, 'preview-mobile-390.png'), fullPage: false })
  })

  assert(pageErrors.length === 0, `页面 JS 异常：${pageErrors.join(' | ')}`)
  assert(httpErrors.length === 0, `意外 HTTP 错误：${httpErrors.join(' | ')}`)
  console.log(`\nALL ${results.length} SMOKE E2E STEPS PASSED!`)
} finally {
  await browser.close()
}
