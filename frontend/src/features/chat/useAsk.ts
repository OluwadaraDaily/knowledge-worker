import { useEffect, useState } from 'react'

import { ApiError } from '../../shared/lib/api'
import {
  DEFAULT_ERROR,
  requestActiveProcessingPlan,
  requestAnswer,
} from './api'
import type { AnswerState, PlanState } from './types'

/** The active plan to search with, the draft question, and the latest answer. */
export function useAsk() {
  const [plan, setPlan] = useState<PlanState>({ status: 'loading' })
  const [question, setQuestion] = useState('')
  const [askedQuestion, setAskedQuestion] = useState('')
  const [answer, setAnswer] = useState<AnswerState>({ status: 'idle' })

  useEffect(() => {
    const controller = new AbortController()
    requestActiveProcessingPlan(controller.signal).then(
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
  }, [])

  async function ask(text: string) {
    if (plan.status !== 'ready') return
    setAskedQuestion(text)
    setAnswer({ status: 'loading' })
    try {
      const response = await requestAnswer(text, plan.plan.id)
      setAnswer({ status: 'answered', response })
      // Cleared only on success; after a failure the text stays for a retry.
      setQuestion('')
    } catch (error) {
      setAnswer({
        status: 'error',
        message: error instanceof Error ? error.message : DEFAULT_ERROR,
      })
    }
  }

  return { plan, question, setQuestion, askedQuestion, answer, ask }
}
