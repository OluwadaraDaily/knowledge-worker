import { RunPicker } from './RunPicker'
import { MAX_COMPARED } from './runs'
import type { RunSummary } from './types'

export function RunsSection({
  datasets,
  dataset,
  onDatasetChange,
  runs,
  selected,
  onToggle,
}: {
  datasets: string[]
  dataset: string | null
  onDatasetChange: (name: string) => void
  runs: RunSummary[]
  selected: string[]
  onToggle: (id: string) => void
}) {
  return (
    <section aria-labelledby="runs-heading" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-2">
        <h2 id="runs-heading" className="m-0 text-base font-semibold text-text">
          Runs to compare
        </h2>
        {datasets.length > 1 && (
          <label className="flex items-center gap-2 text-sm text-muted">
            Question set
            <select
              value={dataset ?? ''}
              onChange={(event) => onDatasetChange(event.target.value)}
              className="rounded-md border border-border bg-surface px-2 py-1 text-sm text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {datasets.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <p className="m-0 text-sm text-muted">Choose up to {MAX_COMPARED}.</p>
      <RunPicker runs={runs} selected={selected} onToggle={onToggle} />
    </section>
  )
}
