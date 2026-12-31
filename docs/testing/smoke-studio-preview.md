# 冒烟测试用例：教案生成工作台与高保真预览（v2.2）

> 适用范围：`/studio`（教案生成工作台）、`/plans/:id/content`（高保真预览）、`/api/v1/authoring/*`（后端起草/AI/校验/保存）  
> 关联需求：[`docs/requirements/功能优化需求-教案生成与预览增强.md`](../requirements/功能优化需求-教案生成与预览增强.md)

---

## 1. 后端接口与业务冒烟（SMK-BE）

| 用例编号 | 场景 | 前置 / 输入 | 预期结果 | 级别 |
|---|---|---|---|---|
| SMK-BE-01 | LLM 状态查询 | 已登录教师调用 `GET /api/v1/authoring/ai-status` | 200，返回 `configured` / `baseUrl` / `model`，绝不含密钥 | P0 |
| SMK-BE-02 | 空白骨架生成 | `POST /authoring/generate-draft`，`mode=skeleton` | 返回校标结构 JSON、`source=skeleton`、`validation.ok=true`、`score` ≥ 70 | P0 |
| SMK-BE-03 | 金标准样例套用 | `mode=sample`，传入库内合法 `sampleId` 与新课题/周次/教师 | 返回克隆后的完整内容，且课题/周次/教师已被新参数覆盖；`source` 含样例名 | P0 |
| SMK-BE-04 | AI 起草成功（Mock LLM） | 传入指向本地 Mock OpenAI 兼容服务的 `llm.baseUrl` + `apiKey` | `aiUsed=true`、`fallback=false`、结构化 JSON 完整且通过校标校验 | P0 |
| SMK-BE-05 | AI 未配置降级 | 未配置环境变量且未传 `llm.apiKey` | `aiUsed=false`、`fallback=true`、返回 `fallbackPlan` 与可读 `warning` | P0 |
| SMK-BE-06 | AI 异常/脏 JSON 降级与密钥脱敏 | Mock LLM 返回含 `apiKey` 的 500 错误或非法 JSON | 自动降级不抛 500；日志/响应 `warning` 中绝不包含明文 `apiKey` | P0 |
| SMK-BE-07 | 实时校验失败检测 | 缺 `knowledgeGoals` 或 `activityFlow` 某一步 | `validation.ok=false`，`issues` 非空 | P0 |
| SMK-BE-08 | 保存 v1 → v2 不覆盖 | 连续两次调用 `save_new_version`（第二次传 `planId`） | 第二次生成 `versionNo=2`，且 v1 内容与 `planHash` 保持不变 | P0 |
| SMK-BE-09 | 未授权与越权拦截 | 未登录访问 `/api/v1/authoring/*`；其他教师试图覆盖他人 `planId` | 未登录 401；跨所有者保存 403 `FORBIDDEN` | P0 |

---

## 2. 前端与端到端冒烟（SMK-FE / E2E）

| 用例编号 | 场景 | 操作步骤 | 预期结果 | 级别 |
|---|---|---|---|---|
| SMK-FE-01 | 教案库入口跳转 | 登录教师 → `/plans` → 点击「新建 / AI 生成」 | 跳转 `/studio`，无 JS 错误 | P0 |
| SMK-FE-02 | 样例一键套用 | 在 `/studio` 选择样例 → 点「套用样例」 | 表单填充样例三维目标与八步流程，评分即时更新 | P0 |
| SMK-FE-03 | AI 未配置自动降级 | 点「AI 智能起草」→「开始起草」 | 弹窗关闭，顶部出现黄色降级提示条，草稿保留可编辑 | P0 |
| SMK-FE-04 | 时长汇总与偏差徽章 | 修改八步流程分钟数（偏少 → 恰好 90m → 超时） | 徽章依次显示 `差 Xm`、`恰好匹配`、`超时 Xm` | P0 |
| SMK-FE-05 | 校验失败提示 | 清空「知识目标」→ 点「校验与评分」 | 侧栏徽章显示 `X 项待改` 并列出缺失字段说明 | P0 |
| SMK-FE-06 | 保存 v1 并跳转预览 | 补齐内容 → 点「保存为新版本」 | 自动跳转 `/plans/:id/content`，A4 纸面展示最新课题 | P0 |
| SMK-FE-07 | 修订保存 v2 不覆盖 v1 | 预览页点「编辑新版本」→ 改课题补充/内容 → 保存 | 自动跳 `/plans/:id/content`，显示 `v2` 且保留版本历史 | P0 |
| SMK-FE-08 | 三视图切换与导出 | 切换 `校标纸面` / `Markdown` / `JSON`；点「下载 .md」与「复制 JSON」 | 三视图正常渲染，`.md` 触发下载，无控制台报错 | P0 |
| SMK-FE-09 | 文档大纲与打印样式 | 点大纲「三、八步流程」；模拟 `print` media 检查 | 区块可见；打印态隐藏 `.no-print` 导航/辅助栏 | P1 |
| SMK-FE-10 | 移动端窄屏适配 | `390×844` 视口打开 `/studio` 与 `/plans/:id/content` | 页面可正常滚动阅读，无崩溃或严重遮挡 | P1 |
| SMK-FE-11 | 权限拦截 | 未登录直接访问 `/studio` | 重定向 `/login?redirect=/studio` | P0 |

---

## 3. 自动化执行脚本
- 后端冒烟与闸门：`src/backend/tests/test_authoring_smoke.py`、`scripts/run_backend_gate.py`
- 前端/E2E 冒烟：`src/frontend/scripts/e2e-studio-preview.mjs`
