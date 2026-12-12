import { field, fieldLabel } from '../styles'
import type { Plan } from '../types'
import { PlanSelect } from './PlanSelect'
import { StrategyPicker } from './StrategyPicker'
import type { useNewRun } from './useNewRun'

const MAX_TOP_K = 50

export function RunFields({
  run,
  plans,
  plan,
}: {
  run: ReturnType<typeof useNewRun>
  plans: Plan[]
  plan: Plan
}) {
  return (
    <fieldset
      disabled={run.running}
      className="m-0 grid min-w-0 gap-4 border-0 p-0 sm:grid-cols-2"
    >
      <label className={fieldLabel}>
        Question set
        <select
          value={run.dataset ?? ''}
          onChange={(event) => run.setDataset(event.target.value)}
          className={field}
        >
          {run.usableDatasets.map((candidate) => (
            <option key={candidate.name} value={candidate.name}>
              {candidate.name} · {candidate.questions} questions
            </option>
          ))}
        </select>
      </label>
      <PlanSelect plans={plans} plan={plan} onChange={run.setPlan} />
      <StrategyPicker strategy={run.strategy} onChange={run.setStrategy} />
      <label className={fieldLabel}>
        Results per question
        <input
          type="number"
          min={1}
          max={MAX_TOP_K}
          required
          value={run.topK}
          onChange={(event) => run.setTopK(Number(event.target.value))}
          className={`${field} sm:w-24`}
        />
      </label>
    </fieldset>
  )
}
