import type { SyncRun } from '../types'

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

export function SyncStats({ run }: { run: SyncRun }) {
  return (
    <dl className="m-0 mt-4 grid grid-cols-3 gap-3 border-t border-border pt-4">
      <Stat label="Indexed" value={run.documents_indexed} />
      <Stat label="Unchanged" value={run.documents_skipped} />
      <Stat label="Failed" value={run.documents_failed} />
    </dl>
  )
}
