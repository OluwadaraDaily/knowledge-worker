import type { FormEvent } from 'react'

import { ApiError } from '../../../shared/lib/api'
import { button } from '../../../shared/ui/styles'
import { JobStatus } from '../jobs/JobStatus'
import { EstimateResult } from './EstimateResult'
import { PlanFields } from './PlanFields'
import { usePlanIndexing } from './usePlanIndexing'

function errorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : 'Something went wrong.'
}

export function NewPlanForm() {
  const { spec, update, job, check, start, running, estimate } =
    usePlanIndexing()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    check.mutate(spec)
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-xl border border-border bg-surface p-4"
    >
      <PlanFields spec={spec} disabled={running} onChange={update} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button
          type="submit"
          disabled={running || check.isPending}
          className={button('secondary')}
        >
          {check.isPending ? 'Checking…' : 'Check cost'}
        </button>
        <span className="text-xs text-subtle">
          Counts what would be embedded. Nothing is sent to OpenAI.
        </span>
      </div>
      {estimate && (
        <EstimateResult
          estimate={estimate}
          running={running}
          onIndex={() => start.mutate(spec)}
        />
      )}
      {(check.isError || start.isError) && (
        <p role="alert" className="m-0 text-sm text-danger">
          {errorMessage(start.error ?? check.error)}
        </p>
      )}
      <JobStatus
        job={job}
        running={(job) =>
          `Indexed ${job.done} of ${job.total} documents for ${job.label}…`
        }
        completed={(job) =>
          job.failed === 0
            ? `${job.label} is ready. Choose it under New run to evaluate it.`
            : `Indexed ${job.done - job.failed} of ${job.total} documents; ${job.failed} failed (see the backend log). Index again to retry them.`
        }
        lost="Lost track of the indexing job."
      />
    </form>
  )
}
