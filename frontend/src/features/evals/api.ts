import { API_BASE, ApiError } from '../../shared/lib/api'

import type {
  Dataset,
  IndexingEstimate,
  Job,
  Plan,
  PlanSpec,
  RunDetail,
  RunSummary,
  StartRun,
} from './types'

export const RECONNECT_MESSAGE = 'Reconnect Google to see your evaluations.'

// Sent by the backend when a "Hybrid + reranker" run can't load its model.
const RERANKER_UNAVAILABLE =
  'Could not load the reranker model. Check the backend log.'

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
    if (
      init?.method === 'POST' &&
      [404, 409, 422, 503].includes(response.status)
    ) {
      // These details name the question set, plan, or running job, never private text.
      const body = (await response.json().catch(() => null)) as {
        detail?: unknown
      } | null
      const detail = body?.detail
      // A 503 means a missing OpenAI key, unless the reranker model is what failed.
      if (response.status === 503) {
        if (detail === RERANKER_UNAVAILABLE) message = detail
      } else if (typeof detail === 'string') message = detail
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
