import { Play } from 'lucide-react'
import type { FormEvent } from 'react'

import { ApiError } from '../../../shared/lib/api'
import { button } from '../../../shared/ui/styles'
import { JobStatus } from '../jobs/JobStatus'
import type { Job } from '../types'
import { RunFields } from './RunFields'
import { RunFormUnavailable } from './RunFormUnavailable'
import { useNewRun } from './useNewRun'

export function NewRunForm({
  preferredDataset,
  onFinished,
}: {
  preferredDataset: string | null
  /** Called once when a run started here is saved. */
  onFinished: (job: Job) => void
}) {
  const run = useNewRun(preferredDataset, onFinished)
  const { plans, plan, dataset, usableDatasets, start } = run

  if (!plans.data || usableDatasets.length === 0 || plan === null) {
    return <RunFormUnavailable run={run} />
  }

  const questionCount =
    usableDatasets.find((candidate) => candidate.name === dataset)?.questions ??
    0
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (dataset === null) return
    start.mutate({
      dataset,
      plan_id: plan.id,
      strategy: run.strategy,
      top_k: run.topK,
    })
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-xl border border-border bg-surface p-4"
    >
      <RunFields run={run} plans={plans.data} plan={plan} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="submit" disabled={run.running} className={button()}>
          <Play className="size-4" aria-hidden="true" />
          {run.running ? 'Running…' : 'Run evaluation'}
        </button>
        <span className="text-xs text-subtle">
          {run.strategy === 'keyword'
            ? 'Keyword search makes no OpenAI calls.'
            : `Embeds each of the ${questionCount} questions once with OpenAI.`}
          {run.strategy === 'hybrid_rerank' &&
            ' Reranks locally; the first run downloads the model (about 80 MB).'}
        </span>
      </div>
      {start.error instanceof ApiError && (
        <p role="alert" className="m-0 text-sm text-danger">
          {start.error.message}
        </p>
      )}
      <JobStatus
        job={run.job}
        running={(job) =>
          `Answered ${job.done} of ${job.total} questions from ${job.label}…`
        }
        completed={() => 'Saved. The new run is added to the comparison below.'}
        lost="Lost track of the running evaluation."
      />
    </form>
  )
}
