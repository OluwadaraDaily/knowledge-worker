import { STRATEGY_LABELS } from '../runs'
import type { RunSummary } from '../types'

type Strategy = RunSummary['strategy']

const STRATEGIES = Object.keys(STRATEGY_LABELS) as Strategy[]

export function StrategyPicker({
  strategy,
  onChange,
}: {
  strategy: Strategy
  onChange: (strategy: Strategy) => void
}) {
  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0">
      <legend className="mb-1.5 p-0 text-sm font-medium text-text">
        Search
      </legend>
      <div className="flex flex-wrap gap-0.5 self-start rounded-lg bg-hover p-0.5">
        {STRATEGIES.map((option) => (
          <label key={option} className="relative">
            <input
              type="radio"
              name="strategy"
              value={option}
              checked={strategy === option}
              onChange={() => onChange(option)}
              className="peer sr-only"
            />
            <span className="block cursor-pointer whitespace-nowrap rounded-md px-2.5 py-1 text-sm font-medium text-muted transition-colors duration-150 peer-checked:bg-surface peer-checked:text-text peer-checked:shadow-sm peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent hover:text-text">
              {STRATEGY_LABELS[option]}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}
