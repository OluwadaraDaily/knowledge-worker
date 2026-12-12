import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { fetchDatasets, fetchPlans, startRun } from '../api'
import { useJob } from '../jobs/useJob'
import type { Job, RunSummary } from '../types'

/** Question sets and plans to choose from, the choices, and the run they start. */
export function useNewRun(
  preferredDataset: string | null,
  onFinished: (job: Job) => void,
) {
  const datasets = useQuery({
    queryKey: ['eval-datasets'],
    queryFn: fetchDatasets,
    retry: false,
  })
  const plans = useQuery({
    queryKey: ['eval-plans'],
    queryFn: fetchPlans,
    retry: false,
  })
  const { job, track, refreshActive } = useJob('evaluation', onFinished)
  const start = useMutation({
    mutationFn: startRun,
    onSuccess: (started) => track(started.id),
    // Another job is going: show its progress if it is an evaluation.
    onError: refreshActive,
  })
  const [chosenDataset, setChosenDataset] = useState<string | null>(null)
  const [chosenPlan, setChosenPlan] = useState<string | null>(null)
  const [strategy, setStrategy] = useState<RunSummary['strategy']>('vector')
  const [topK, setTopK] = useState(10)

  const usableDatasets = (datasets.data ?? []).filter(
    (dataset) => dataset.error === null,
  )
  const dataset =
    chosenDataset ??
    usableDatasets.find((candidate) => candidate.name === preferredDataset)
      ?.name ??
    usableDatasets[0]?.name ??
    null
  const plan =
    plans.data?.find((candidate) => candidate.id === chosenPlan) ??
    plans.data?.find((candidate) => candidate.is_active) ??
    plans.data?.[0] ??
    null

  return {
    datasets,
    plans,
    job,
    start,
    usableDatasets,
    dataset,
    setDataset: setChosenDataset,
    plan,
    setPlan: setChosenPlan,
    strategy,
    setStrategy,
    topK,
    setTopK,
    running: job.data?.status === 'running' || start.isPending,
  }
}
