import { timeAgo } from '../../../shared/lib/time'
import type { SyncRun } from '../types'

/** Documents the run has finished with, whatever the outcome. */
export const processedCount = (run: SyncRun) =>
  run.documents_indexed + run.documents_skipped + run.documents_failed

/** One line on where the latest sync stands. */
export function syncSummary(run: SyncRun | null) {
  if (!run) return 'Not synced yet'
  if (run.status === 'pending') return 'Starting sync…'
  if (run.status === 'running') {
    return run.documents_discovered === 0
      ? 'Finding documents…'
      : `Processing ${processedCount(run)} of ${run.documents_discovered} documents…`
  }
  const when = run.completed_at ? timeAgo(run.completed_at) : ''
  if (run.status === 'failed') return `Last sync failed ${when}`.trim()
  const kind =
    run.sync_type === 'incremental' ? ' · checked for changes' : ' · full sync'
  return `Last synced ${when}`.trim() + (run.sync_type ? kind : '')
}
