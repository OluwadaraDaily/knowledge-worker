import type { ApiError } from '../../shared/lib/api'

export type ActiveProcessingPlan = {
  id: string
  name: string
}

export type ChatSource = {
  source_id: string
  document_id: string
  document_title: string
  section: string | null
  web_url: string | null
}

export type ChatCitation = {
  claim: string
  source_ids: string[]
  sources: ChatSource[]
}

export type ChatResponse = {
  status: 'answered' | 'insufficient_evidence'
  answer: string
  strategy: 'metadata' | 'hybrid'
  citations: ChatCitation[]
  sources: ChatSource[]
}

export type PlanState =
  | { status: 'loading' }
  | { status: 'ready'; plan: ActiveProcessingPlan }
  | { status: 'error'; error: ApiError | null }

export type AnswerState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'answered'; response: ChatResponse }
  | { status: 'error'; message: string }

/** One question in the thread and its answer so far. */
export type Turn = { id: number; question: string; answer: AnswerState }

/** What `POST /chat` returns: the answer and the saved chat it went into. */
export type ChatAnswer = ChatResponse & { conversation_id: string }

export type ConversationSummary = {
  id: string
  title: string
  updated_at: string
}

/** A saved chat as reopened: its questions and the answers they got. */
export type Conversation = ConversationSummary & {
  turns: { question: string; answer: ChatResponse }[]
}
