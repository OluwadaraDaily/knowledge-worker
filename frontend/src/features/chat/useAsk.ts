import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { ApiError } from '../../shared/lib/api'
import { renewingDemo, VIEWER_QUERY_KEY } from '../../shared/lib/viewer'
import {
  DEFAULT_ERROR,
  requestActiveProcessingPlan,
  requestAnswer,
} from './api'
import type { AnswerState, PlanState, Turn } from './types'

/** The active plan to search with, the draft question, and the thread of questions. */
export function useAsk() {
  const [plan, setPlan] = useState<PlanState>({ status: 'loading' })
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const nextId = useRef(0)
  const queryClient = useQueryClient()

  useEffect(() => {
    const controller = new AbortController()
    // The banner and nav follow the viewer, so refresh it once a demo is renewed.
    const refreshViewer = () =>
      void queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY })
    renewingDemo(
      () => requestActiveProcessingPlan(controller.signal),
      refreshViewer,
    ).then(
      (activePlan) => setPlan({ status: 'ready', plan: activePlan }),
      (error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }
        setPlan({
          status: 'error',
          error: error instanceof ApiError ? error : null,
        })
      },
    )
    return () => controller.abort()
  }, [queryClient])

  function setAnswer(id: number, answer: AnswerState) {
    setTurns((all) =>
      all.map((turn) => (turn.id === id ? { ...turn, answer } : turn)),
    )
  }

  async function run(id: number, text: string, planId: string) {
    setAnswer(id, { status: 'loading' })
    // The question shows in the thread, so it leaves the box (unless something else is typed).
    setQuestion((draft) => (draft === text ? '' : draft))
    try {
      const response = await renewingDemo(
        () => requestAnswer(text, planId),
        () =>
          void queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY }),
      )
      setAnswer(id, { status: 'answered', response })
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

  const busy = turns.some((turn) => turn.answer.status === 'loading')

  return { plan, question, setQuestion, turns, busy, ask, retry }
}
