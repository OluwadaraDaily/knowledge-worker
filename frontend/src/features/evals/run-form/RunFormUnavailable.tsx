import { LoadError } from '../../../shared/ui/LoadError'
import type { useNewRun } from './useNewRun'

/** What shows instead of the form: loading, a failed load, or nothing to run yet. */
export function RunFormUnavailable({
  run: { datasets, plans, usableDatasets },
}: {
  run: ReturnType<typeof useNewRun>
}) {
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
  return (
    <p className="m-0 text-sm text-muted">
      {usableDatasets.length === 0
        ? 'Add a question set to backend/evals (make generate-eval-questions drafts one), then reload this page.'
        : 'No processing plans yet. Run make seed-processing-plan, then sync your documents.'}
    </p>
  )
}
