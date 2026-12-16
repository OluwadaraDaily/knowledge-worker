import { API_BASE, ApiError } from '../../shared/lib/api'
import type { ActiveProcessingPlan, ChatAnswer } from './types'

export const DEFAULT_ERROR = 'Something went wrong while answering.'
export const RECONNECT_ERROR = 'Reconnect Google to ask questions.'
export const LIMIT_ERROR = 'Too many questions for now. Try again later.'
// The saved chat was deleted (only 20 are kept) or belonged to an expired demo session.
export const CHAT_GONE = 'That chat is no longer available.'
export const NOT_INDEXED_ERROR = "Your documents haven't been indexed yet."

function errorFor(status: number, fallback: string) {
  if (status === 401) return new ApiError(status, RECONNECT_ERROR)
  if (status === 404) return new ApiError(status, NOT_INDEXED_ERROR)
  if (status === 422) {
    return new ApiError(
      status,
      'That question could not be sent. Try a shorter question.',
    )
  }
  return new ApiError(status, fallback)
}

export async function requestActiveProcessingPlan(signal?: AbortSignal) {
  const response = await fetch(API_BASE + '/search/processing-plans/active', {
    credentials: 'include',
    signal,
  })
  if (!response.ok) {
    throw errorFor(response.status, 'Could not check your documents.')
  }
  return (await response.json()) as ActiveProcessingPlan
}

export async function requestAnswer(
  question: string,
  processingPlanId: string,
  conversationId?: string,
) {
  const response = await fetch(API_BASE + '/chat', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      processing_plan_id: processingPlanId,
      top_k: 8,
      conversation_id: conversationId,
    }),
  })
  if (response.status === 429) {
    // The demo's caps: the backend says which one was hit and when to try again.
    const body = (await response.json().catch(() => ({}))) as {
      detail?: unknown
    }
    throw new ApiError(
      429,
      typeof body.detail === 'string' ? body.detail : LIMIT_ERROR,
    )
  }
  if (response.status === 404 && conversationId) {
    const body = (await response.json().catch(() => ({}))) as {
      detail?: unknown
    }
    if (body.detail === 'That chat was not found') {
      throw new ApiError(404, CHAT_GONE)
    }
  }
  if (!response.ok) {
    throw errorFor(response.status, DEFAULT_ERROR)
  }
  return (await response.json()) as ChatAnswer
}
