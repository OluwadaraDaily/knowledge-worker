import { timeAgo } from '../../shared/lib/time'
import type { RunSummary } from './types'
import { MAX_COMPARED, STRATEGY_LABELS, chunkingLabel } from './runs'

export function RunPicker({
  runs,
  selected,
  onToggle,
}: {
  runs: RunSummary[]
  selected: string[]
  onToggle: (id: string) => void
}) {
  const full = selected.length >= MAX_COMPARED
  return (
    <ul className="m-0 max-h-80 list-none divide-y divide-border overflow-y-auto rounded-xl border border-border bg-surface p-0">
      {runs.map((run) => {
        const checked = selected.includes(run.id)
        return (
          <li key={run.id}>
            <label
              className={`flex items-center gap-3 px-4 py-2.5 text-sm ${
                !checked && full
                  ? 'cursor-not-allowed opacity-60'
                  : 'cursor-pointer hover:bg-hover'
              }`}
            >
              <input
                type="checkbox"
                checked={checked}
                disabled={!checked && full}
                onChange={() => onToggle(run.id)}
                className="size-4 shrink-0 accent-accent"
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium text-text">
                  {chunkingLabel(run)} · {STRATEGY_LABELS[run.strategy]}
                </span>
                <span className="block truncate text-xs text-subtle">
                  {run.plan.embedding_model} · top {run.top_k} ·{' '}
                  {timeAgo(run.started_at)}
                </span>
              </span>
              <span className="shrink-0 text-xs text-muted tabular-nums">
                MRR {run.metrics.mrr.toFixed(3)}
              </span>
            </label>
          </li>
        )
      })}
    </ul>
  )
}
