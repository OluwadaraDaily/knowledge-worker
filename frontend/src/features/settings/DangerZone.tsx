import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { API_BASE, ApiError } from '../../shared/lib/api'

const CONFIRMATION = 'DELETE'

async function deleteAllData() {
  const response = await fetch(API_BASE + '/auth/google/data', {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 409
        ? 'A sync is running. Wait for it to finish, then try again.'
        : 'Could not delete your data. Nothing was removed; try again.',
    )
  }
}

const dangerButton =
  'inline-flex h-9 cursor-pointer items-center rounded-lg border-0 bg-danger px-3.5 text-sm font-medium text-danger-fg transition-[background-color,transform] duration-150 hover:bg-danger-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-danger active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50'
const quietButton =
  'inline-flex h-9 cursor-pointer items-center rounded-lg border border-border bg-surface px-3.5 text-sm font-medium text-text transition-[background-color,transform] duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97]'

export function DangerZone() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const inputId = useId()
  const [confirming, setConfirming] = useState(false)
  const [typed, setTyped] = useState('')
  const deletion = useMutation({
    mutationFn: deleteAllData,
    onSuccess: () => {
      // Everything cached describes data that no longer exists.
      queryClient.clear()
      void navigate({ to: '/setup' })
    },
  })

  function cancel() {
    setConfirming(false)
    setTyped('')
    deletion.reset()
  }

  return (
    <section
      aria-labelledby="danger-heading"
      className="rounded-xl border border-danger/40 bg-surface p-4 md:p-5"
    >
      <h2
        id="danger-heading"
        className="m-0 text-base font-semibold text-danger"
      >
        Danger zone
      </h2>
      <p className="m-0 mt-2 max-w-prose text-sm leading-relaxed text-muted">
        Delete all my data revokes the app&apos;s Google access and permanently
        deletes your folders, documents, search index, and sync history from
        this device. Your files in Google Drive are not touched. This cannot be
        undone.
      </p>

      {!confirming ? (
        <button
          type="button"
          onClick={() => setConfirming(true)}
          className={`${dangerButton} mt-4`}
        >
          Delete all my data
        </button>
      ) : (
        <form
          className="mt-4 flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            if (typed === CONFIRMATION) deletion.mutate()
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
            <button type="button" onClick={cancel} className={quietButton}>
              Cancel
            </button>
            <button
              type="submit"
              disabled={typed !== CONFIRMATION || deletion.isPending}
              className={dangerButton}
            >
              {deletion.isPending ? 'Deleting…' : 'Delete everything'}
            </button>
          </div>
          {deletion.isError && (
            <p role="alert" className="m-0 text-sm text-muted">
              {deletion.error.message}
            </p>
          )}
        </form>
      )}
    </section>
  )
}
