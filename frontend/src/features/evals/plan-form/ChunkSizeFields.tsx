import { field, fieldLabel } from '../styles'
import type { PlanSpec } from '../types'

export function ChunkSizeFields({
  spec,
  onChange,
}: {
  spec: PlanSpec
  onChange: (changes: Partial<PlanSpec>) => void
}) {
  return (
    <div className="grid grid-cols-2 gap-4">
      <label className={fieldLabel}>
        {spec.method === 'heading_aware' ? 'Max words' : 'Words per chunk'}
        <input
          type="number"
          min={100}
          max={2000}
          required
          value={spec.chunk_size}
          onChange={(event) =>
            onChange({ chunk_size: Number(event.target.value) })
          }
          className={field}
        />
      </label>
      {spec.method === 'fixed_tokens' && (
        <label className={fieldLabel}>
          Overlap
          <input
            type="number"
            min={0}
            max={Math.floor(spec.chunk_size / 2)}
            required
            value={spec.chunk_overlap}
            onChange={(event) =>
              onChange({ chunk_overlap: Number(event.target.value) })
            }
            className={field}
          />
        </label>
      )}
    </div>
  )
}
