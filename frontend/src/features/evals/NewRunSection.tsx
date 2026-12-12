import { NewPlanForm } from './plan-form/NewPlanForm'
import { NewRunForm } from './run-form/NewRunForm'
import type { Job } from './types'

export function NewRunSection({
  preferredDataset,
  onFinished,
}: {
  preferredDataset: string | null
  onFinished: (job: Job) => void
}) {
  return (
    <section aria-labelledby="new-run-heading" className="flex flex-col gap-2">
      <h2
        id="new-run-heading"
        className="m-0 text-base font-semibold text-text"
      >
        New run
      </h2>
      <NewRunForm preferredDataset={preferredDataset} onFinished={onFinished} />
      <details className="group mt-1">
        <summary className="cursor-pointer rounded-sm text-sm font-medium text-accent hover:text-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          Try another chunking setup or embedding model
        </summary>
        <div className="mt-3">
          <NewPlanForm />
        </div>
      </details>
    </section>
  )
}
