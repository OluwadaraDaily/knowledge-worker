import type { ChatResponse } from './types'

export type ActiveProcessingPlan = {
  id: string
  name: string
}

const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

export const DEFAULT_ERROR = 'Something went wrong while answering.'
export const RECONNECT_ERROR = 'Reconnect Google to ask questions.'
export const NOT_INDEXED_ERROR = "Your documents haven't been indexed yet."

/** A failed request with a message that is safe to show to the user. */
export class ChatRequestError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function errorFor(status: number, fallback: string) {
  if (status === 401) return new ChatRequestError(status, RECONNECT_ERROR)
  if (status === 404) return new ChatRequestError(status, NOT_INDEXED_ERROR)
  if (status === 422) {
    return new ChatRequestError(
      status,
      'That question could not be sent. Try a shorter question.',
    )
  }
  return new ChatRequestError(status, fallback)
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
) {
  const response = await fetch(API_BASE + '/chat', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      processing_plan_id: processingPlanId,
      top_k: 8,
    }),
  })
  if (!response.ok) {
    throw errorFor(response.status, DEFAULT_ERROR)
  }
  return (await response.json()) as ChatResponse
}
