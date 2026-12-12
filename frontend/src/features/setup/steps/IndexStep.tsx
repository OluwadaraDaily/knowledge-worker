import { SyncPanel } from '../../sources'
import type { useSync } from '../../sources'
import { StepHeading } from '../StepHeading'

export function IndexStep({
  sync: { latestRun, sync, syncError },
  canSync,
  onSync,
}: {
  sync: ReturnType<typeof useSync>
  canSync: boolean
  onSync: () => void
}) {
  return (
    <>
      <StepHeading title="Index your documents">
        Your Google Docs are read and made searchable. This can take a few
        minutes; you can leave this page while it runs.
      </StepHeading>
      <SyncPanel
        run={latestRun.data ?? null}
        onSync={onSync}
        starting={sync.isPending}
        canSync={canSync}
        error={syncError}
      />
    </>
  )
}
