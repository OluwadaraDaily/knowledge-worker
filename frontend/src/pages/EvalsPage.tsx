import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { LoadError, linkClass } from '../components/LoadError'
import { fetchRun, fetchRuns } from '../components/evals/api'
import type { Job } from '../components/evals/api'
import { CompareTable } from '../components/evals/CompareTable'
import { NewPlanForm } from '../components/evals/NewPlanForm'
import { NewRunForm } from '../components/evals/NewRunForm'
import { RunPicker } from '../components/evals/RunPicker'
import { MAX_COMPARED, defaultSelection } from '../components/evals/runs'
import { ApiError } from '../lib/api'

const toggleButton =
  'cursor-pointer rounded-md border-0 px-2.5 py-1 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

export function EvalsPage() {
  const runs = useQuery({
    queryKey: ['eval-runs'],
    queryFn: fetchRuns,
    retry: false,
  })
  const [chosenDataset, setChosenDataset] = useState<string | null>(null)
  const [chosenRuns, setChosenRuns] = useState<string[] | null>(null)
  const [onlyDifferences, setOnlyDifferences] = useState(true)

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
  const failedDetails = details.filter((detail) => detail.isError)
  const mixedVersions =
    new Set(compared.map((run) => run.dataset_sha256)).size > 1

  const queryClient = useQueryClient()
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

  const disconnected =
    runs.error instanceof ApiError && runs.error.status === 401

  return (
    <div className="flex flex-col gap-8 pt-6 md:pt-10">
      <header>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Evaluations
        </h1>
        <p className="m-0 mt-1 text-base text-muted">
          See which setup ranks the right passage first for your test questions.
        </p>
      </header>

      {!disconnected && (
        <section
          aria-labelledby="new-run-heading"
          className="flex flex-col gap-2"
        >
          <h2
            id="new-run-heading"
            className="m-0 text-base font-semibold text-text"
          >
            New run
          </h2>
          <NewRunForm preferredDataset={dataset} onFinished={showFinishedRun} />
          <details className="group mt-1">
            <summary className="cursor-pointer rounded-sm text-sm font-medium text-accent hover:text-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
              Try another chunking setup or embedding model
            </summary>
            <div className="mt-3">
              <NewPlanForm />
            </div>
          </details>
        </section>
      )}

      {disconnected ? (
        <p
          role="alert"
          className="m-0 flex flex-wrap gap-x-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
        >
          Reconnect Google to see your evaluations.
          <Link to="/settings" className={linkClass}>
            Reconnect Google
          </Link>
        </p>
      ) : runs.isPending ? (
        <div
          className="h-48 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
          aria-hidden="true"
        />
      ) : runs.isError ? (
        <LoadError
          message="Could not load evaluation runs."
          onRetry={() => void runs.refetch()}
          retrying={runs.isFetching}
        />
      ) : allRuns.length === 0 ? (
        <p className="m-0 text-sm text-muted">
          No saved runs yet. Start one above, and it appears here when it
          finishes.
        </p>
      ) : (
        <>
          <section
            aria-labelledby="runs-heading"
            className="flex flex-col gap-2"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-2">
              <h2
                id="runs-heading"
                className="m-0 text-base font-semibold text-text"
              >
                Runs to compare
              </h2>
              {datasets.length > 1 && (
                <label className="flex items-center gap-2 text-sm text-muted">
                  Question set
                  <select
                    value={dataset ?? ''}
                    onChange={(event) => {
                      setChosenDataset(event.target.value)
                      setChosenRuns(null)
                    }}
                    className="rounded-md border border-border bg-surface px-2 py-1 text-sm text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  >
                    {datasets.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <p className="m-0 text-sm text-muted">
              Choose up to {MAX_COMPARED}.
            </p>
            <RunPicker
              runs={datasetRuns}
              selected={selected}
              onToggle={toggleRun}
            />
          </section>

          <section
            aria-labelledby="comparison-heading"
            className="flex flex-col gap-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <h2
                id="comparison-heading"
                className="m-0 text-base font-semibold text-text"
              >
                Comparison
              </h2>
              <div
                role="group"
                aria-label="Questions to show"
                className="flex gap-0.5 rounded-lg bg-hover p-0.5"
              >
                {[
                  { label: 'Differences', value: true },
                  { label: 'All questions', value: false },
                ].map((option) => (
                  <button
                    key={option.label}
                    type="button"
                    aria-pressed={onlyDifferences === option.value}
                    onClick={() => setOnlyDifferences(option.value)}
                    className={`${toggleButton} ${
                      onlyDifferences === option.value
                        ? 'bg-surface text-text shadow-sm'
                        : 'bg-transparent text-muted hover:text-text'
                    }`}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>

            {compared.length === 0 ? (
              <p className="m-0 text-sm text-muted">
                Choose at least one run to compare.
              </p>
            ) : (
              <>
                <p className="m-0 text-xs text-subtle">
                  Each cell is where the right passage ranked. — means it was
                  not in the top results; ! means the search failed.
                </p>
                {mixedVersions && (
                  <p role="note" className="m-0 text-sm text-muted">
                    These runs used different versions of {dataset}. Questions
                    are matched by id, so edited questions may not line up.
                  </p>
                )}
                {failedDetails.length > 0 && (
                  <LoadError
                    message="Could not load the questions for some runs."
                    onRetry={() =>
                      failedDetails.forEach((detail) => void detail.refetch())
                    }
                    retrying={failedDetails.some((detail) => detail.isFetching)}
                  />
                )}
                {details.some((detail) => detail.isPending) ? (
                  <div
                    className="h-64 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
                    aria-hidden="true"
                  />
                ) : (
                  <CompareTable
                    runs={compared}
                    details={details.map((detail) => detail.data)}
                    onlyDifferences={onlyDifferences}
                  />
                )}
              </>
            )}
          </section>
        </>
      )}
    </div>
  )
}
