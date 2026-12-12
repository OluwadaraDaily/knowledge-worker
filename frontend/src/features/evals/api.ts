import { API_BASE, ApiError } from '../../shared/lib/api'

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

export type Job = {
  id: string
  kind: 'evaluation' | 'indexing'
  status: 'running' | 'completed' | 'failed'
  /** The question set being asked, or the plan being indexed. */
  label: string
  /** Questions to ask, or documents to index. */
  total: number
  done: number
  /** Documents that could not be indexed. */
  failed: number
  /** The saved run, or the indexed plan's id. */
  result_id: string | null
  error: string | null
}

export type PlanSpec = {
  method: 'heading_aware' | 'fixed_tokens'
  chunk_size: number
  chunk_overlap: number
  model: string
  dimensions: number
}

export type IndexingEstimate = {
  plan_name: string
  plan_exists: boolean
  documents_total: number
  documents_to_index: number
  chunks: number
  tokens: number
  cost_usd: number
}

export type StartRun = {
  dataset: string
  plan_id: string
  strategy: RunSummary['strategy']
  top_k: number
}

export const RECONNECT_MESSAGE = 'Reconnect Google to see your evaluations.'

const START_ERRORS: Record<number, string> = {
  503: 'Add an OpenAI API key to the backend to use OpenAI embeddings.',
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
          ? (START_ERRORS[response.status] ?? 'Could not start. Try again.')
          : 'Could not load evaluation runs.'
    if (init?.method === 'POST' && [404, 409, 422].includes(response.status)) {
      // These details name the question set, plan, or running job, never private text.
      const body = (await response.json().catch(() => null)) as {
        detail?: unknown
      } | null
      const detail = body?.detail
      if (typeof detail === 'string') message = detail
      // Field validation errors arrive as a list; show the first one's message.
      else if (Array.isArray(detail) && typeof detail[0]?.msg === 'string')
        message = detail[0].msg.replace(/^Value error, /, '')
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
  return request<Job>(`/evals/jobs/${encodeURIComponent(id)}`)
}

/** The evaluation running now, or null when none is. */
export async function fetchActiveJob() {
  try {
    return await request<Job>('/evals/jobs/active')
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

const postJson = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export function startRun(body: StartRun) {
  return request<Job>('/evals/runs', postJson(body))
}

export function estimatePlan(spec: PlanSpec) {
  return request<IndexingEstimate>('/evals/plans/estimate', postJson(spec))
}

export function indexPlan(spec: PlanSpec) {
  return request<Job>('/evals/plans', postJson(spec))
}
