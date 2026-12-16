import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { ApiError } from '../../shared/lib/api'
import { renewingDemo, VIEWER_QUERY_KEY } from '../../shared/lib/viewer'
import { requestActiveProcessingPlan } from './api'
import type { PlanState } from './types'

/** The processing plan questions are searched with, loaded once. */
export function usePlan() {
  const [plan, setPlan] = useState<PlanState>({ status: 'loading' })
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

  return plan
}
