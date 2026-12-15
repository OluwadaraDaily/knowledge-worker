import { ApiError } from '../../shared/lib/api'
import { LoadError } from '../../shared/ui/LoadError'
import { ReconnectNotice } from '../../shared/ui/ReconnectNotice'
import { RECONNECT_MESSAGE } from './api'
import { ComparisonSection } from './comparison/ComparisonSection'
import { NewRunSection } from './NewRunSection'
import { RunsSection } from './RunsSection'
import { useRunComparison } from './useRunComparison'

export function EvalsPage() {
  const comparison = useRunComparison()
  const { runs, dataset } = comparison
  const disconnected =
    runs.error instanceof ApiError && runs.error.status === 401
  // Eval datasets and runs are shared files, so the backend allows only the owner.
  const forbidden = runs.error instanceof ApiError && runs.error.status === 403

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

      {forbidden ? (
        <p
          role="alert"
          className="m-0 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
        >
          Evaluations are only available to the workspace owner.
        </p>
      ) : disconnected ? (
        <ReconnectNotice message={RECONNECT_MESSAGE} />
      ) : (
        <NewRunSection
          preferredDataset={dataset}
          onFinished={comparison.showFinishedRun}
        />
      )}
      {disconnected || forbidden ? null : runs.isPending ? (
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
      ) : runs.data.length === 0 ? (
        <p className="m-0 text-sm text-muted">
          No saved runs yet. Start one above, and it appears here when it
          finishes.
        </p>
      ) : (
        <>
          <RunsSection
            datasets={comparison.datasets}
            dataset={dataset}
            onDatasetChange={comparison.chooseDataset}
            runs={comparison.datasetRuns}
            selected={comparison.selected}
            onToggle={comparison.toggleRun}
          />
          <ComparisonSection
            dataset={dataset}
            compared={comparison.compared}
            details={comparison.details}
          />
        </>
      )}
    </div>
  )
}
