import type { Paged, ReviewDetail, ReviewListItem } from './models'
import { client } from './client'

export interface ReviewQuery {
  status?: string
  severity?: string
  teacher?: string
  q?: string
  dateFrom?: string
  dateTo?: string
  page?: number
  pageSize?: number
}

export interface RunReviewPayload {
  planId: number
  versionNo?: number | null
  llm?: {
    baseUrl?: string
    apiKey?: string
    model?: string
  } | null
}

export interface RunReviewResult extends ReviewDetail {
  aiUsed?: boolean
  fallback?: boolean
  warning?: string
}

export function listReviews(query: ReviewQuery = {}): Promise<Paged<ReviewListItem>> {
  return client.get<Paged<ReviewListItem>>('/api/v1/reviews', query as Record<string, unknown>)
}

export function getReview(reviewId: number): Promise<ReviewDetail> {
  return client.get<ReviewDetail>(`/api/v1/reviews/${reviewId}`)
}

export function runAiReview(payload: RunReviewPayload): Promise<RunReviewResult> {
  return client.post<RunReviewResult>('/api/v1/reviews/run', payload, { timeout: 120000 })
}
