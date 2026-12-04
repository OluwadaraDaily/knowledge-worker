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

export type Dataset = {
  name: string
  questions: number | null
  sha256: string | null
  error: string | null
}

export type Plan = {
  id: string
  name: string
  is_active: boolean
  chunking_name: string
  chunking_method: string
  chunk_size: number | null
  chunk_overlap: number | null
  embedding_model: string
  embedding_dimensions: number
  indexed_documents: number
  total_documents: number
}

export type EvaluationJob = {
  id: string
  status: 'running' | 'completed' | 'failed'
  dataset_name: string
  questions: number
  answered: number
  run_id: string | null
  error: string | null
}

export type StartRun = {
  dataset: string
  plan_id: string
  strategy: RunSummary['strategy']
  top_k: number
}

export const RECONNECT_MESSAGE = 'Reconnect Google to see your evaluations.'

const START_ERRORS: Record<number, string> = {
  409: 'An evaluation is already running. Wait for it to finish.',
  503: 'Add an OpenAI API key to the backend to run vector or hybrid evaluations.',
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE + path, {
    credentials: 'include',
    ...init,
  })
  if (!response.ok) {
    let message =
      response.status === 401
        ? RECONNECT_MESSAGE
        : init?.method === 'POST'
          ? (START_ERRORS[response.status] ?? 'Could not start the evaluation.')
          : 'Could not load evaluation runs.'
    if (init?.method === 'POST' && [404, 422].includes(response.status)) {
      // These details name the question set or plan, never private text.
      const body = (await response.json().catch(() => null)) as {
        detail?: unknown
      } | null
      if (typeof body?.detail === 'string') message = body.detail
    }
    throw new ApiError(response.status, message)
  }
  return (await response.json()) as T
}

export function fetchRuns() {
  return request<RunSummary[]>('/evals/runs')
}

export function fetchRun(id: string) {
  return request<RunDetail>(`/evals/runs/${encodeURIComponent(id)}`)
}

export function fetchDatasets() {
  return request<Dataset[]>('/evals/datasets')
}

export function fetchPlans() {
  return request<Plan[]>('/evals/plans')
}

export function fetchJob(id: string) {
  return request<EvaluationJob>(`/evals/jobs/${encodeURIComponent(id)}`)
}

/** The evaluation running now, or null when none is. */
export async function fetchActiveJob() {
  try {
    return await request<EvaluationJob>('/evals/jobs/active')
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export function startRun(body: StartRun) {
  return request<EvaluationJob>('/evals/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}
