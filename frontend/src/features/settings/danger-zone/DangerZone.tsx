import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { button } from '../../../shared/ui/styles'
import { deleteAllData } from '../api'
import { DeleteConfirmForm } from './DeleteConfirmForm'

export function DangerZone() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [confirming, setConfirming] = useState(false)
  const deletion = useMutation({
    mutationFn: deleteAllData,
    onSuccess: () => {
      // Everything cached describes data that no longer exists.
      queryClient.clear()
      void navigate({ to: '/setup' })
    },
  })

  function cancel() {
    // Unmounting the form also clears what was typed.
    setConfirming(false)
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
      {confirming ? (
        <DeleteConfirmForm
          deleting={deletion.isPending}
          error={deletion.isError ? deletion.error.message : null}
          onDelete={() => deletion.mutate()}
          onCancel={cancel}
        />
      ) : (
        <button
          type="button"
          onClick={() => setConfirming(true)}
          className={`${button('danger')} mt-4`}
        >
          Delete all my data
        </button>
      )}
    </section>
  )
}
