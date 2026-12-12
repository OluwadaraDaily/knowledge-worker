import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { estimatePlan, indexPlan } from '../api'
import { useJob } from '../jobs/useJob'
import type { IndexingEstimate, PlanSpec } from '../types'
import { MODELS } from './models'

/** A chunking and embedding setup, its cost estimate, and the job that indexes it. */
export function usePlanIndexing() {
  const queryClient = useQueryClient()
  const [spec, setSpec] = useState<PlanSpec>({
    method: 'heading_aware',
    chunk_size: 800,
    chunk_overlap: 80,
    model: 'text-embedding-3-small',
    dimensions: 1536,
  })
  const [estimate, setEstimate] = useState<{
    spec: PlanSpec
    result: IndexingEstimate
  } | null>(null)

  const { job, track, refreshActive } = useJob('indexing', () => {
    // The new or finished plan becomes a choice in New run.
    void queryClient.invalidateQueries({ queryKey: ['eval-plans'] })
  })
  const check = useMutation({
    mutationFn: estimatePlan,
    onSuccess: (result, checked) => setEstimate({ spec: checked, result }),
  })
  const start = useMutation({
    mutationFn: indexPlan,
    onSuccess: (started) => track(started.id),
    onError: refreshActive,
  })

  const update = (changes: Partial<PlanSpec>) =>
    setSpec((previous) => {
      const next = { ...previous, ...changes }
      if (!MODELS[next.model].includes(next.dimensions)) {
        next.dimensions = Math.max(...MODELS[next.model])
      }
      return next
    })

  return {
    spec,
    update,
    job,
    check,
    start,
    running: job.data?.status === 'running' || start.isPending,
    // An estimate is only valid for the exact setup it was made for.
    estimate:
      estimate && JSON.stringify(estimate.spec) === JSON.stringify(spec)
        ? estimate.result
        : null,
  }
}
