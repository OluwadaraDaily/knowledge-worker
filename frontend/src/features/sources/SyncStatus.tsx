import { LoadError } from '../../shared/ui/LoadError'
import { SyncPanel } from './sync/SyncPanel'
import type { useSync } from './sync/useSync'

/** The sync panel once the latest run has loaded, or its loading and error states. */
export function SyncStatus({
  canSync,
  sync: { latestRun, sync, syncError },
}: {
  canSync: boolean
  sync: ReturnType<typeof useSync>
}) {
  if (latestRun.isPending) {
    return (
      <div
        className="h-32 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
        aria-hidden="true"
      />
    )
  }
  if (latestRun.isError) {
    return (
      <LoadError
        message="Could not load sync status."
        onRetry={() => void latestRun.refetch()}
        retrying={latestRun.isFetching}
      />
    )
  }
  return (
    <SyncPanel
      run={latestRun.data ?? null}
      onSync={() => sync.mutate()}
      starting={sync.isPending}
      canSync={canSync}
      error={syncError}
    />
  )
}
