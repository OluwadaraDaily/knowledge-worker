import { field, fieldLabel } from '../styles'
import type { PlanSpec } from '../types'
import { ChunkSizeFields } from './ChunkSizeFields'
import { MODELS } from './models'

export function PlanFields({
  spec,
  disabled,
  onChange,
}: {
  spec: PlanSpec
  disabled: boolean
  onChange: (changes: Partial<PlanSpec>) => void
}) {
  return (
    <fieldset
      disabled={disabled}
      className="m-0 grid min-w-0 gap-4 border-0 p-0 sm:grid-cols-2"
    >
      <label className={fieldLabel}>
        Chunking
        <select
          value={spec.method}
          onChange={(event) =>
            onChange({ method: event.target.value as PlanSpec['method'] })
          }
          className={field}
        >
          <option value="heading_aware">By heading</option>
          <option value="fixed_tokens">Fixed size with overlap</option>
        </select>
      </label>
      <ChunkSizeFields spec={spec} onChange={onChange} />
      <label className={fieldLabel}>
        Embedding model
        <select
          value={spec.model}
          onChange={(event) => onChange({ model: event.target.value })}
          className={field}
        >
          {Object.keys(MODELS).map((model) => (
            <option key={model} value={model}>
              {model}
            </option>
          ))}
        </select>
      </label>
      <label className={fieldLabel}>
        Dimensions
        <select
          value={spec.dimensions}
          onChange={(event) =>
            onChange({ dimensions: Number(event.target.value) })
          }
          className={field}
        >
          {MODELS[spec.model].map((dimensions) => (
            <option key={dimensions} value={dimensions}>
              {dimensions}
            </option>
          ))}
        </select>
      </label>
    </fieldset>
  )
}
