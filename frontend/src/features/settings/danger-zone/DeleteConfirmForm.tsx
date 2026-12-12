import { useId, useState } from 'react'

import { button } from '../../../shared/ui/styles'

const CONFIRMATION = 'DELETE'

/** Asks for DELETE to be typed before the deletion can be submitted. */
export function DeleteConfirmForm({
  deleting,
  error,
  onDelete,
  onCancel,
}: {
  deleting: boolean
  error: string | null
  onDelete: () => void
  onCancel: () => void
}) {
  const inputId = useId()
  const [typed, setTyped] = useState('')
  return (
    <form
      className="mt-4 flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (typed === CONFIRMATION) onDelete()
      }}
    >
      <label htmlFor={inputId} className="text-sm text-text">
        Type <strong className="font-semibold">{CONFIRMATION}</strong> to
        confirm
      </label>
      <input
        id={inputId}
        value={typed}
        onChange={(event) => setTyped(event.target.value)}
        autoComplete="off"
        spellCheck={false}
        className="h-9 w-full max-w-xs rounded-lg border border-border bg-bg px-3 font-sans text-base text-text outline-none focus-visible:border-danger"
      />
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onCancel}
          className={button('secondary')}
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={typed !== CONFIRMATION || deleting}
          className={button('danger')}
        >
          {deleting ? 'Deleting…' : 'Delete everything'}
        </button>
      </div>
      {error && (
        <p role="alert" className="m-0 text-sm text-muted">
          {error}
        </p>
      )}
    </form>
  )
}
