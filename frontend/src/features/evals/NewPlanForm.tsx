import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Layers } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'

import { ApiError } from '../../shared/lib/api'
import { LoadError } from '../../shared/ui/LoadError'
import { estimatePlan, indexPlan } from './api'
import type { IndexingEstimate, PlanSpec } from './api'
import { JobProgress } from './JobProgress'
import { field, fieldLabel, primaryButton } from './styles'
import { useJob } from './useJob'

// Mirrors the backend's supported setups (plan_indexing.EMBEDDING_MODELS).
const MODELS: Record<string, number[]> = {
  'text-embedding-3-small': [512, 1536],
  'text-embedding-3-large': [256, 1024, 3072],
}

const secondaryButton =
  'inline-flex h-9 cursor-pointer items-center rounded-lg border border-border bg-surface px-3.5 text-sm font-medium text-text transition-colors duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-60'

const number = new Intl.NumberFormat()

function cost(usd: number) {
  return usd < 0.01 ? 'under $0.01' : `about $${usd.toFixed(2)}`
}

function errorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : 'Something went wrong.'
}

export function NewPlanForm() {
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

  const running = job.data?.status === 'running' || start.isPending
  // An estimate is only valid for the exact setup it was made for.
  const current =
    estimate && JSON.stringify(estimate.spec) === JSON.stringify(spec)
      ? estimate.result
      : null

  const update = (changes: Partial<PlanSpec>) =>
    setSpec((previous) => {
      const next = { ...previous, ...changes }
      if (!MODELS[next.model].includes(next.dimensions)) {
        next.dimensions = Math.max(...MODELS[next.model])
      }
      return next
    })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    check.mutate(spec)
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
          Chunking
          <select
            value={spec.method}
            onChange={(event) =>
              update({ method: event.target.value as PlanSpec['method'] })
            }
            className={field}
          >
            <option value="heading_aware">By heading</option>
            <option value="fixed_tokens">Fixed size with overlap</option>
          </select>
        </label>

        <div className="grid grid-cols-2 gap-4">
          <label className={fieldLabel}>
            {spec.method === 'heading_aware' ? 'Max words' : 'Words per chunk'}
            <input
              type="number"
              min={100}
              max={2000}
              required
              value={spec.chunk_size}
              onChange={(event) =>
                update({ chunk_size: Number(event.target.value) })
              }
              className={field}
            />
          </label>
          {spec.method === 'fixed_tokens' && (
            <label className={fieldLabel}>
              Overlap
              <input
                type="number"
                min={0}
                max={Math.floor(spec.chunk_size / 2)}
                required
                value={spec.chunk_overlap}
                onChange={(event) =>
                  update({ chunk_overlap: Number(event.target.value) })
                }
                className={field}
              />
            </label>
          )}
        </div>

        <label className={fieldLabel}>
          Embedding model
          <select
            value={spec.model}
            onChange={(event) => update({ model: event.target.value })}
            className={field}
          >
            {Object.keys(MODELS).map((model) => (
              <option key={model} value={model}>
                {model}
              </option>
            ))}
          </select>
        </label>

        <label className={fieldLabel}>
          Dimensions
          <select
            value={spec.dimensions}
            onChange={(event) =>
              update({ dimensions: Number(event.target.value) })
            }
            className={field}
          >
            {MODELS[spec.model].map((dimensions) => (
              <option key={dimensions} value={dimensions}>
                {dimensions}
              </option>
            ))}
          </select>
        </label>
      </fieldset>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button
          type="submit"
          disabled={running || check.isPending}
          className={secondaryButton}
        >
          {check.isPending ? 'Checking…' : 'Check cost'}
        </button>
        <span className="text-xs text-subtle">
          Counts what would be embedded. Nothing is sent to OpenAI.
        </span>
      </div>

      {current &&
        (current.documents_to_index === 0 ? (
          <p role="status" className="m-0 text-sm text-muted">
            Every document is already indexed with {current.plan_name}.
          </p>
        ) : (
          <div className="flex flex-col gap-3 rounded-lg bg-hover px-3.5 py-3">
            <p role="status" className="m-0 text-sm text-text tabular-nums">
              <span className="block font-medium">{current.plan_name}</span>
              <span className="block text-muted">
                {current.documents_to_index} of {current.documents_total}{' '}
                documents to index · about {number.format(current.chunks)}{' '}
                chunks · about {number.format(current.tokens)} tokens ·{' '}
                {cost(current.cost_usd)}
              </span>
            </p>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <button
                type="button"
                disabled={running}
                onClick={() => start.mutate(spec)}
                className={primaryButton}
              >
                <Layers className="size-4" aria-hidden="true" />
                {running
                  ? 'Indexing…'
                  : `Index ${current.documents_to_index} documents`}
              </button>
              <span className="text-xs text-subtle">
                Uses OpenAI list prices; your bill may differ slightly.
              </span>
            </div>
          </div>
        ))}

      {job.data?.status === 'running' && (
        <JobProgress
          job={job.data}
          message={`Indexed ${job.data.done} of ${job.data.total} documents for ${job.data.label}…`}
        />
      )}
      {job.data?.status === 'completed' && (
        <p role="status" className="m-0 text-sm text-muted">
          {job.data.failed === 0
            ? `${job.data.label} is ready. Choose it under New run to evaluate it.`
            : `Indexed ${job.data.done - job.data.failed} of ${job.data.total} documents; ${job.data.failed} failed (see the backend log). Index again to retry them.`}
        </p>
      )}
      {job.data?.status === 'failed' && (
        <p role="alert" className="m-0 text-sm text-danger">
          {job.data.error}
        </p>
      )}
      {(check.isError || start.isError) && (
        <p role="alert" className="m-0 text-sm text-danger">
          {errorMessage(start.error ?? check.error)}
        </p>
      )}
      {job.isError && (
        <LoadError
          message="Lost track of the indexing job."
          onRetry={() => void job.refetch()}
          retrying={job.isFetching}
        />
      )}
    </form>
  )
}
