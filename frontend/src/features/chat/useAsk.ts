import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { ApiError } from '../../shared/lib/api'
import { renewingDemo, VIEWER_QUERY_KEY } from '../../shared/lib/viewer'
import { CHAT_GONE, DEFAULT_ERROR, requestAnswer } from './api'
import { CONVERSATIONS_QUERY_KEY } from './conversations/api'
import type { AnswerState, Conversation, Turn } from './types'
import { usePlan } from './usePlan'

/** The draft question, the thread, and the saved chat it belongs to. */
export function useAsk(onChatStarted: (chatId: string) => void) {
  const plan = usePlan()
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [chatId, setChatId] = useState<string | null>(null)
  // Read by in-flight answers, which outlive the render that started them.
  const chatRef = useRef<string | null>(null)
  const nextId = useRef(0)
  const queryClient = useQueryClient()
  const refreshViewer = () =>
    void queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY })

  function switchChat(id: string | null) {
    chatRef.current = id
    setChatId(id)
  }

  function setAnswer(id: number, answer: AnswerState) {
    setTurns((all) =>
      all.map((turn) => (turn.id === id ? { ...turn, answer } : turn)),
    )
  }

  async function answer(text: string, planId: string) {
    const send = () =>
      renewingDemo(
        () => requestAnswer(text, planId, chatRef.current ?? undefined),
        refreshViewer,
      )
    return answerOrRestart(send, () => switchChat(null))
  }

  async function run(id: number, text: string, planId: string) {
    setAnswer(id, { status: 'loading' })
    // The question shows in the thread, so it leaves the box (unless something else is typed).
    setQuestion((draft) => (draft === text ? '' : draft))
    try {
      const response = await answer(text, planId)
      setAnswer(id, { status: 'answered', response })
      if (chatRef.current !== response.conversation_id) {
        switchChat(response.conversation_id)
        onChatStarted(response.conversation_id)
      }
      void queryClient.invalidateQueries({ queryKey: CONVERSATIONS_QUERY_KEY })
    } catch (error) {
      // Back in an empty box, so it can be edited or sent again.
      setQuestion((draft) => (draft.trim() ? draft : text))
      setAnswer(id, {
        status: 'error',
        message: error instanceof Error ? error.message : DEFAULT_ERROR,
      })
    }
  }

  async function ask(text: string) {
    if (plan.status !== 'ready') return
    const id = nextId.current++
    setTurns((all) => [
      ...all,
      { id, question: text, answer: { status: 'loading' } },
    ])
    setQuestion('')
    await run(id, text, plan.plan.id)
  }

  async function retry(turn: Turn) {
    if (plan.status === 'ready') await run(turn.id, turn.question, plan.plan.id)
  }

  function openChat(chat: Conversation) {
    switchChat(chat.id)
    setTurns(
      chat.turns.map(({ question: asked, answer: response }) => ({
        id: nextId.current++,
        question: asked,
        answer: { status: 'answered', response },
      })),
    )
  }

  function newChat() {
    switchChat(null)
    setTurns([])
  }

  const busy = turns.some((turn) => turn.answer.status === 'loading')
  return {
    plan,
    question,
    setQuestion,
    turns,
    busy,
    ask,
    retry,
    chatId,
    openChat,
    newChat,
  }
}

/** Sends once; if the saved chat has gone meanwhile, starts a new chat and sends again. */
async function answerOrRestart<T>(send: () => Promise<T>, restart: () => void) {
  try {
    return await send()
  } catch (error) {
    if (!(error instanceof ApiError && error.message === CHAT_GONE)) throw error
    restart()
    return send()
  }
}
