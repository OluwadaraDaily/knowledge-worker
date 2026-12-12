import { Layers } from 'lucide-react'

import { button } from '../../../shared/ui/styles'
import type { IndexingEstimate } from '../types'
import { cost, number } from './models'

export function EstimateResult({
  estimate,
  running,
  onIndex,
}: {
  estimate: IndexingEstimate
  running: boolean
  onIndex: () => void
}) {
  if (estimate.documents_to_index === 0) {
    return (
      <p role="status" className="m-0 text-sm text-muted">
        Every document is already indexed with {estimate.plan_name}.
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-hover px-3.5 py-3">
      <p role="status" className="m-0 text-sm text-text tabular-nums">
        <span className="block font-medium">{estimate.plan_name}</span>
        <span className="block text-muted">
          {estimate.documents_to_index} of {estimate.documents_total} documents
          to index · about {number.format(estimate.chunks)} chunks · about{' '}
          {number.format(estimate.tokens)} tokens · {cost(estimate.cost_usd)}
        </span>
      </p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button
          type="button"
          disabled={running}
          onClick={onIndex}
          className={button()}
        >
          <Layers className="size-4" aria-hidden="true" />
          {running
            ? 'Indexing…'
            : `Index ${estimate.documents_to_index} documents`}
        </button>
        <span className="text-xs text-subtle">
          Uses OpenAI list prices; your bill may differ slightly.
        </span>
      </div>
    </div>
  )
}
