import { RefreshCw } from 'lucide-react'

import { button } from '../../../shared/ui/styles'
import { isActive } from '../api'
import type { SyncRun } from '../types'
import { FailedDocuments } from './FailedDocuments'
import { SyncProgress } from './SyncProgress'
import { SyncStats } from './SyncStats'
import { processedCount, syncSummary } from './syncSummary'
import { UnsupportedFilesNote } from './UnsupportedFilesNote'

export function SyncPanel({
  run,
  onSync,
  starting,
  canSync,
  error,
}: {
  run: SyncRun | null
  onSync: () => void
  starting: boolean
  canSync: boolean
  error: string | null
}) {
  const active = isActive(run) || starting
  const finished = run && !active ? run : null
  const unsupported = finished?.files_unsupported ?? 0
  const failures = finished?.failures ?? []

  return (
    <section
      aria-labelledby="sync-heading"
      className="rounded-xl border border-border bg-surface p-4 md:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2
            id="sync-heading"
            className="m-0 text-base font-semibold text-text"
          >
            Sync
          </h2>
          <p className="m-0 mt-1 text-sm text-muted" role="status">
            {syncSummary(run)}
          </p>
        </div>
        <button
          type="button"
          onClick={onSync}
          disabled={active || !canSync}
          className={button()}
        >
          <RefreshCw
            className={`size-4 ${active ? 'animate-spin motion-reduce:animate-none' : ''}`}
            aria-hidden="true"
          />
          {active ? 'Syncing…' : 'Sync now'}
        </button>
      </div>

      {active && (
        <SyncProgress
          done={run ? processedCount(run) : 0}
          total={run?.documents_discovered ?? 0}
        />
      )}
      {run && <SyncStats run={run} />}
      {unsupported > 0 && <UnsupportedFilesNote count={unsupported} />}
      {failures.length > 0 && <FailedDocuments failures={failures} />}
      {(error || finished?.error_message) && (
        <p className="m-0 mt-3 text-sm text-muted" role="alert">
          {error ?? finished?.error_message}
        </p>
      )}
    </section>
  )
}
