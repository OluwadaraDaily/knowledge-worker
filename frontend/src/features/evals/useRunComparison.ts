import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { fetchRun, fetchRuns } from './api'
import { MAX_COMPARED, defaultSelection } from './runs'
import type { Job } from './types'

/** Saved runs, the question set and runs chosen to compare, and their details. */
export function useRunComparison() {
  const queryClient = useQueryClient()
  const runs = useQuery({
    queryKey: ['eval-runs'],
    queryFn: fetchRuns,
    retry: false,
  })
  const [chosenDataset, setChosenDataset] = useState<string | null>(null)
  const [chosenRuns, setChosenRuns] = useState<string[] | null>(null)

  const allRuns = runs.data ?? []
  const datasets = [...new Set(allRuns.map((run) => run.dataset_name))]
  // Runs arrive newest first, so the default is the dataset evaluated most recently.
  const dataset = chosenDataset ?? datasets[0] ?? null
  const datasetRuns = allRuns.filter((run) => run.dataset_name === dataset)
  const selected = chosenRuns ?? defaultSelection(datasetRuns)
  const compared = datasetRuns.filter((run) => selected.includes(run.id))

  const details = useQueries({
    queries: compared.map((run) => ({
      queryKey: ['eval-run', run.id],
      queryFn: () => fetchRun(run.id),
      retry: false,
      staleTime: Infinity, // a saved run never changes
    })),
  })

  const showFinishedRun = (job: Job) => {
    void queryClient.invalidateQueries({ queryKey: ['eval-runs'] })
    if (job.result_id === null) return
    // The new run joins what is compared now; the oldest column makes room if full.
    setChosenDataset(job.label)
    setChosenRuns([job.result_id, ...selected].slice(0, MAX_COMPARED))
  }

  const toggleRun = (id: string) =>
    setChosenRuns(
      selected.includes(id)
        ? selected.filter((selectedId) => selectedId !== id)
        : [...selected, id].slice(0, MAX_COMPARED),
    )

  const chooseDataset = (name: string) => {
    setChosenDataset(name)
    setChosenRuns(null)
  }

  return {
    runs,
    datasets,
    dataset,
    datasetRuns,
    selected,
    compared,
    details,
    showFinishedRun,
    toggleRun,
    chooseDataset,
  }
}
