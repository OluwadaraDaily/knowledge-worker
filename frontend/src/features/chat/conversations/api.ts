import { API_BASE, ApiError } from '../../../shared/lib/api'
import { CHAT_GONE } from '../api'
import type { Conversation, ConversationSummary } from '../types'

export const CONVERSATIONS_QUERY_KEY = ['conversations']

async function get<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { credentials: 'include' })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 404 ? CHAT_GONE : 'Could not load your chats.',
    )
  }
  return (await response.json()) as T
}

export const fetchConversations = () =>
  get<ConversationSummary[]>('/conversations')

export const fetchConversation = (id: string) =>
  get<Conversation>(`/conversations/${encodeURIComponent(id)}`)
