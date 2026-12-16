import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { ApiError } from '../../shared/lib/api'
import { renewingDemo, VIEWER_QUERY_KEY } from '../../shared/lib/viewer'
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

  async function ask(text: string) {
    if (plan.status !== 'ready') return
    setAskedQuestion(text)
    // The question now shows above, so the box empties at once.
    setQuestion('')
    setAnswer({ status: 'loading' })
    try {
      const response = await renewingDemo(
        () => requestAnswer(text, plan.plan.id),
        () =>
          void queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY }),
      )
      setAnswer({ status: 'answered', response })
    } catch (error) {
      // Back in the box, so it can be edited or sent again.
      setQuestion(text)
      setAnswer({
        status: 'error',
        message: error instanceof Error ? error.message : DEFAULT_ERROR,
      })
    }
  }

  return { plan, question, setQuestion, askedQuestion, answer, ask }
}
