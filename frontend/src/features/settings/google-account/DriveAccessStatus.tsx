import { CheckCircle2, CircleAlert } from 'lucide-react'

export function DriveAccessStatus({
  checking,
  lost,
}: {
  checking: boolean
  lost: boolean
}) {
  return (
    <p className="m-0 mt-1 flex items-center gap-1.5 text-sm text-muted">
      {checking ? (
        'Checking Drive access…'
      ) : lost ? (
        <>
          <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
          Drive access was lost. Reconnect to keep syncing.
        </>
      ) : (
        <>
          <CheckCircle2
            className="size-4 shrink-0 text-accent"
            aria-hidden="true"
          />
          Drive access verified (read-only)
        </>
      )}
    </p>
  )
}
