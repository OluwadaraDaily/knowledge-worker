import { field, fieldLabel } from '../styles'
import type { Plan } from '../types'

export function PlanSelect({
  plans,
  plan,
  onChange,
}: {
  plans: Plan[]
  plan: Plan
  onChange: (id: string) => void
}) {
  const partial = plan.indexed_documents < plan.total_documents
  return (
    <label className={fieldLabel}>
      Plan
      <select
        value={plan.id}
        onChange={(event) => onChange(event.target.value)}
        aria-describedby="plan-coverage"
        className={field}
      >
        {plans.map((candidate) => (
          <option key={candidate.id} value={candidate.id}>
            {candidate.chunking_name} · {candidate.embedding_model}
            {candidate.is_active ? ' (active)' : ''}
          </option>
        ))}
      </select>
      <span
        id="plan-coverage"
        className={`text-xs font-normal ${partial ? 'text-danger' : 'text-subtle'}`}
      >
        {partial
          ? `Only ${plan.indexed_documents} of ${plan.total_documents} documents are indexed with this plan, so the rest cannot be found.`
          : `All ${plan.total_documents} documents are indexed with this plan.`}
      </span>
    </label>
  )
}
