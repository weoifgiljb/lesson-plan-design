import { client } from './client'

export interface AiStatus {
  configured: boolean
  baseUrl: string
  model: string
}

export interface LlmOverride {
  baseUrl?: string
  apiKey?: string
  model?: string
}

export interface ValidationIssue {
  code?: string
  path?: string
  field?: string
  message?: string
  severity?: string
}

export interface ValidationResult {
  ok?: boolean
  valid?: boolean
  issues?: ValidationIssue[]
  errors?: ValidationIssue[]
  warnings?: string[]
  ruleVersion?: string
}

export interface ScoreDimension {
  id?: string
  name?: string
  weight?: number
  key?: string
  label?: string
  score?: number
  maxScore?: number
  reasons?: string[]
  deductions?: string[]
  suggestions?: string[]
}

export interface ScoreResult {
  score: number
  maxScore?: number
  level?: string
  nearestSample?: { id?: string; overlap?: number; file?: string } | null
  dimensions?: ScoreDimension[]
}

export interface DraftParams {
  course: string
  week: number
  session: number
  contentTitle: string
  school?: string
  academicYear?: string
  semester?: 1 | 2
  teachingGroup?: string
  teacher?: string
  teachingObject?: string
  teachDate?: string
  plannedHours?: number
  planNumber?: string
  contentDetail?: string
  extraRequirements?: string
}

export interface GenerateDraftPayload extends DraftParams {
  mode: 'skeleton' | 'sample'
  sampleId?: number | null
}

export interface GenerateAiPayload extends DraftParams {
  sampleId?: number | null
  llm?: LlmOverride | null
}

export interface GenerateResult {
  plan: Record<string, unknown>
  source: string
  aiUsed?: boolean
  fallback?: boolean
  warning?: string
  validation: ValidationResult
  score: ScoreResult
}

export interface ValidateScoreResult {
  planHash: string
  validation: ValidationResult
  score: ScoreResult
}

export interface SaveStudioResult {
  planId: number
  versionNo: number
  planHash: string
  source: string
  validation: ValidationResult
  score: ScoreResult
}

export function getAiStatus(): Promise<AiStatus> {
  return client.get<AiStatus>('/api/v1/authoring/ai-status')
}

export function generateDraft(payload: GenerateDraftPayload): Promise<GenerateResult> {
  return client.post<GenerateResult>('/api/v1/authoring/generate-draft', payload)
}

export function generateAiPlan(payload: GenerateAiPayload): Promise<GenerateResult> {
  return client.post<GenerateResult>('/api/v1/authoring/generate-ai', payload, { timeout: 120000 })
}

export function validateAndScorePlan(plan: Record<string, unknown>): Promise<ValidateScoreResult> {
  return client.post<ValidateScoreResult>('/api/v1/authoring/validate-score', { plan })
}

export interface RewriteFieldPayload {
  plan: Record<string, unknown>
  fieldPath: string
  instruction: string
  llm?: LlmOverride | null
}

export interface RewriteFieldResult {
  fieldPath: string
  before: unknown
  after: unknown
  rationale: string
  model: string
  aiUsed: boolean
}

export function saveStudioPlan(payload: {
  plan: Record<string, unknown>
  planId?: number | null
  source?: string
}): Promise<SaveStudioResult> {
  return client.post<SaveStudioResult>('/api/v1/authoring/save', payload)
}

export function rewriteFieldWithAi(payload: RewriteFieldPayload): Promise<RewriteFieldResult> {
  return client.post<RewriteFieldResult>('/api/v1/authoring/rewrite-field', payload, { timeout: 120000 })
}
