import { useMutation, useQuery } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { ApiError } from '../../lib/api'
import { LoadError } from '../LoadError'
import {
  fetchActiveJob,
  fetchDatasets,
  fetchJob,
  fetchPlans,
  startRun,
} from './api'
import type { EvaluationJob, RunSummary } from './api'
import { STRATEGY_LABELS } from './runs'

const JOB_POLL_MS = 1000
const MAX_TOP_K = 50

const field =
  'w-full rounded-md border border-border bg-surface px-2.5 py-1.5 text-sm text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60'
const fieldLabel = 'flex flex-col gap-1.5 text-sm font-medium text-text'
const primaryButton =
  'inline-flex h-9 cursor-pointer items-center gap-2 rounded-lg border-0 bg-accent px-3.5 text-sm font-medium text-accent-fg transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:bg-hover disabled:text-subtle'

const STRATEGIES = Object.keys(STRATEGY_LABELS) as RunSummary['strategy'][]

export function NewRunForm({
  preferredDataset,
  onFinished,
}: {
  preferredDataset: string | null
  /** Called once when a run started here is saved. */
  onFinished: (job: EvaluationJob) => void
}) {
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
  // Picks up a run started before this page was opened, e.g. after a reload.
  const activeJob = useQuery({
    queryKey: ['eval-active-job'],
    queryFn: fetchActiveJob,
    retry: false,
  })

  const [startedJobId, setStartedJobId] = useState<string | null>(null)
  const jobId = startedJobId ?? activeJob.data?.id ?? null
  const job = useQuery({
    queryKey: ['eval-job', jobId],
    queryFn: () => fetchJob(jobId!),
    enabled: jobId !== null,
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.status === 'running' ? JOB_POLL_MS : false,
  })
  const start = useMutation({
    mutationFn: startRun,
    onSuccess: (started) => setStartedJobId(started.id),
    // Someone else's run is going: show its progress instead.
    onError: () => void activeJob.refetch(),
  })

  const reported = useRef<string | null>(null)
  useEffect(() => {
    if (job.data?.status === 'completed' && reported.current !== job.data.id) {
      reported.current = job.data.id
      onFinished(job.data)
    }
  }, [job.data, onFinished])

  const usableDatasets = (datasets.data ?? []).filter(
    (dataset) => dataset.error === null,
  )
  const [chosenDataset, setChosenDataset] = useState<string | null>(null)
  const [chosenPlan, setChosenPlan] = useState<string | null>(null)
  const [strategy, setStrategy] = useState<RunSummary['strategy']>('vector')
  const [topK, setTopK] = useState(10)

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
  const questionCount =
    usableDatasets.find((candidate) => candidate.name === dataset)?.questions ??
    0

  if (datasets.isPending || plans.isPending) {
    return (
      <div
        className="h-40 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
        aria-hidden="true"
      />
    )
  }
  if (datasets.isError || plans.isError) {
    return (
      <LoadError
        message="Could not load question sets and plans."
        onRetry={() => {
          void datasets.refetch()
          void plans.refetch()
        }}
        retrying={datasets.isFetching || plans.isFetching}
      />
    )
  }
  if (usableDatasets.length === 0 || plan === null) {
    return (
      <p className="m-0 text-sm text-muted">
        {usableDatasets.length === 0
          ? 'Add a question set to backend/evals (make generate-eval-questions drafts one), then reload this page.'
          : 'No processing plans yet. Run make seed-processing-plan, then sync your documents.'}
      </p>
    )
  }

  const running = job.data?.status === 'running' || start.isPending
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (dataset === null) return
    start.mutate({ dataset, plan_id: plan.id, strategy, top_k: topK })
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-xl border border-border bg-surface p-4"
    >
      <fieldset
        disabled={running}
        className="m-0 grid min-w-0 gap-4 border-0 p-0 sm:grid-cols-2"
      >
        <label className={fieldLabel}>
          Question set
          <select
            value={dataset ?? ''}
            onChange={(event) => setChosenDataset(event.target.value)}
            className={field}
          >
            {usableDatasets.map((candidate) => (
              <option key={candidate.name} value={candidate.name}>
                {candidate.name} · {candidate.questions} questions
              </option>
            ))}
          </select>
        </label>

        <label className={fieldLabel}>
          Plan
          <select
            value={plan.id}
            onChange={(event) => setChosenPlan(event.target.value)}
            aria-describedby="plan-coverage"
            className={field}
          >
            {plans.data.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                {candidate.chunking_name} · {candidate.embedding_model}
                {candidate.is_active ? ' (active)' : ''}
              </option>
            ))}
          </select>
          <span
            id="plan-coverage"
            className={`text-xs font-normal ${
              plan.indexed_documents < plan.total_documents
                ? 'text-danger'
                : 'text-subtle'
            }`}
          >
            {plan.indexed_documents < plan.total_documents
              ? `Only ${plan.indexed_documents} of ${plan.total_documents} documents are indexed with this plan, so the rest cannot be found.`
              : `All ${plan.total_documents} documents are indexed with this plan.`}
          </span>
        </label>

        <fieldset className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0">
          <legend className="mb-1.5 p-0 text-sm font-medium text-text">
            Search
          </legend>
          <div className="flex gap-0.5 self-start rounded-lg bg-hover p-0.5">
            {STRATEGIES.map((option) => (
              <label key={option} className="relative">
                <input
                  type="radio"
                  name="strategy"
                  value={option}
                  checked={strategy === option}
                  onChange={() => setStrategy(option)}
                  className="peer sr-only"
                />
                <span className="block cursor-pointer rounded-md px-2.5 py-1 text-sm font-medium text-muted transition-colors duration-150 peer-checked:bg-surface peer-checked:text-text peer-checked:shadow-sm peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent hover:text-text">
                  {STRATEGY_LABELS[option]}
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <label className={fieldLabel}>
          Results per question
          <input
            type="number"
            min={1}
            max={MAX_TOP_K}
            required
            value={topK}
            onChange={(event) => setTopK(Number(event.target.value))}
            className={`${field} sm:w-24`}
          />
        </label>
      </fieldset>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="submit" disabled={running} className={primaryButton}>
          <Play className="size-4" aria-hidden="true" />
          {running ? 'Running…' : 'Run evaluation'}
        </button>
        <span className="text-xs text-subtle">
          {strategy === 'keyword'
            ? 'Keyword search makes no OpenAI calls.'
            : `Embeds each of the ${questionCount} questions once with OpenAI.`}
        </span>
      </div>

      {job.data?.status === 'running' && (
        <div className="flex flex-col gap-2">
          <p role="status" className="m-0 text-sm text-muted tabular-nums">
            Answered {job.data.answered} of {job.data.questions} questions from{' '}
            {job.data.dataset_name}…
          </p>
          <div
            className="h-1.5 overflow-hidden rounded-full bg-hover"
            role="progressbar"
            aria-label="Evaluation progress"
            aria-valuemin={0}
            aria-valuemax={job.data.questions}
            aria-valuenow={job.data.answered}
          >
            {/* scaleX instead of width keeps the animation off layout. */}
            <div
              className="h-full origin-left rounded-full bg-accent transition-transform duration-300 ease-out motion-reduce:transition-none"
              style={{
                transform: `scaleX(${job.data.answered / Math.max(job.data.questions, 1)})`,
              }}
            />
          </div>
        </div>
      )}
      {job.data?.status === 'completed' && (
        <p role="status" className="m-0 text-sm text-muted">
          Saved. The new run is added to the comparison below.
        </p>
      )}
      {job.data?.status === 'failed' && (
        <p role="alert" className="m-0 text-sm text-danger">
          {job.data.error}
        </p>
      )}
      {start.error instanceof ApiError && (
        <p role="alert" className="m-0 text-sm text-danger">
          {start.error.message}
        </p>
      )}
      {job.isError && (
        <LoadError
          message="Lost track of the running evaluation."
          onRetry={() => void job.refetch()}
          retrying={job.isFetching}
        />
      )}
    </form>
  )
}
