import { timeAgo } from '../../../shared/lib/time'
import { STRATEGY_LABELS, chunkingLabel } from '../runs'
import type { RunSummary } from '../types'
import { cellPadding, stickyCell } from './tableStyles'

export function CompareTableHeader({ runs }: { runs: RunSummary[] }) {
  return (
    <thead>
      <tr className="border-b border-border align-bottom">
        <th
          scope="col"
          className={`${stickyCell} ${cellPadding} min-w-48 font-medium text-subtle`}
        >
          <span className="text-xs">Setup</span>
        </th>
        {runs.map((run) => (
          <th
            key={run.id}
            scope="col"
            className={`${cellPadding} min-w-32 font-normal`}
          >
            <span className="block font-semibold text-text">
              {chunkingLabel(run)}
            </span>
            <span className="block text-muted">
              {STRATEGY_LABELS[run.strategy]} · top {run.top_k}
            </span>
            <span className="block text-xs break-words text-subtle">
              {run.plan.embedding_model}
            </span>
            <span className="block text-xs text-subtle">
              {timeAgo(run.started_at)}
            </span>
          </th>
        ))}
      </tr>
    </thead>
  )
}
