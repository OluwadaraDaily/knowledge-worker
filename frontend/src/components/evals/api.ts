import { API_BASE, ApiError } from '../../lib/api'

export type RunPlan = {
  id: string
  name: string
  chunking_name: string | null
  chunking_method: string
  chunk_size: number | null
  chunk_overlap: number | null
  embedding_model: string
  embedding_dimensions: number
}

export type RunMetrics = {
  questions: number
  hit_at: Record<string, number>
  mrr: number
  not_found: string[]
  failed: Record<string, string>
}

export type RunSummary = {
  id: string
  dataset_name: string
  dataset_sha256: string
  plan: RunPlan
  strategy: 'vector' | 'keyword' | 'hybrid'
  top_k: number
  started_at: string
  finished_at: string
  metrics: RunMetrics
}

export type RunQuestion = {
  id: string
  question: string | null
  category: string | null
  expected_file_ids: string[]
  rank: number | null
  error: string | null
  retrieved: { google_file_id: string; chunk_number: number | null }[]
}

export type RunDetail = RunSummary & {
  questions: RunQuestion[]
  document_titles: Record<string, string>
}

export const RECONNECT_MESSAGE = 'Reconnect Google to see your evaluations.'

async function request<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { credentials: 'include' })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 401
        ? RECONNECT_MESSAGE
        : 'Could not load evaluation runs.',
    )
  }
  return (await response.json()) as T
}

export function fetchRuns() {
  return request<RunSummary[]>('/evals/runs')
}

export function fetchRun(id: string) {
  return request<RunDetail>(`/evals/runs/${encodeURIComponent(id)}`)
}
