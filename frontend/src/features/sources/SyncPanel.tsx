import { RefreshCw } from 'lucide-react'

import { isActive } from './api'
import { FailedDocuments } from './FailedDocuments'
import type { SyncRun } from './api'
import { timeAgo } from '../../shared/lib/time'

function summary(run: SyncRun | null) {
  if (!run) return 'Not synced yet'
  if (run.status === 'pending') return 'Starting sync…'
  if (run.status === 'running') {
    const done =
      run.documents_indexed + run.documents_skipped + run.documents_failed
    return run.documents_discovered === 0
      ? 'Finding documents…'
      : `Processing ${done} of ${run.documents_discovered} documents…`
  }
  const when = run.completed_at ? timeAgo(run.completed_at) : ''
  if (run.status === 'failed') return `Last sync failed ${when}`.trim()
  const kind =
    run.sync_type === 'incremental' ? ' · checked for changes' : ' · full sync'
  return `Last synced ${when}`.trim() + (run.sync_type ? kind : '')
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-subtle">{label}</dt>
      <dd className="m-0 text-lg font-semibold text-text tabular-nums">
        {value.toLocaleString()}
      </dd>
    </div>
  )
}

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
  const done = run
    ? run.documents_indexed + run.documents_skipped + run.documents_failed
    : 0
  const progress =
    run && run.documents_discovered > 0 ? done / run.documents_discovered : 0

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
            {summary(run)}
          </p>
        </div>
        <button
          type="button"
          onClick={onSync}
          disabled={active || !canSync}
          className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-lg border-0 bg-accent px-3.5 text-sm font-medium text-accent-fg transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:bg-hover disabled:text-subtle"
        >
          <RefreshCw
            className={`size-4 ${active ? 'animate-spin motion-reduce:animate-none' : ''}`}
            aria-hidden="true"
          />
          {active ? 'Syncing…' : 'Sync now'}
        </button>
      </div>

      {active && (
        <div
          className="mt-4 h-1.5 overflow-hidden rounded-full bg-hover"
          role="progressbar"
          aria-label="Sync progress"
          aria-valuemin={0}
          aria-valuemax={run?.documents_discovered || undefined}
          aria-valuenow={run?.documents_discovered ? done : undefined}
        >
          {/* scaleX instead of width keeps the animation off layout. */}
          <div
            className="h-full origin-left rounded-full bg-accent transition-transform duration-300 ease-out motion-reduce:transition-none"
            style={{ transform: `scaleX(${progress})` }}
          />
        </div>
      )}

      {run && (
        <dl className="m-0 mt-4 grid grid-cols-3 gap-3 border-t border-border pt-4">
          <Stat label="Indexed" value={run.documents_indexed} />
          <Stat label="Unchanged" value={run.documents_skipped} />
          <Stat label="Failed" value={run.documents_failed} />
        </dl>
      )}

      {run && !active && (run.files_unsupported ?? 0) > 0 && (
        <p className="m-0 mt-3 text-sm text-muted">
          {run.files_unsupported === 1
            ? '1 file was skipped because it is not a Google Doc'
            : `${run.files_unsupported} files were skipped because they are not Google Docs`}{' '}
          (for example Word files or PDFs). To include a Word file, open it in
          Google Docs and choose File → Save as Google Docs, then sync again.
        </p>
      )}

      {run && !active && (run.failures?.length ?? 0) > 0 && (
        <FailedDocuments failures={run.failures ?? []} />
      )}

      {(error || (run && !active && run.error_message)) && (
        <p className="m-0 mt-3 text-sm text-muted" role="alert">
          {error ?? run?.error_message}
        </p>
      )}
    </section>
  )
}
