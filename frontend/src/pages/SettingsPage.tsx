import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert } from 'lucide-react'
import { useState } from 'react'

import { API_BASE, ApiError } from '../lib/api'

type ConnectionStatus = { connected: boolean; email: string | null }

async function fetchConnection(): Promise<ConnectionStatus> {
  const response = await fetch(API_BASE + '/auth/google/status', {
    credentials: 'include',
  })
  if (!response.ok) throw new ApiError(response.status, 'Could not load')
  return (await response.json()) as ConnectionStatus
}

async function verifyDriveAccess() {
  const response = await fetch(API_BASE + '/auth/google/verify', {
    credentials: 'include',
  })
  return response.ok
}

async function disconnect() {
  const response = await fetch(API_BASE + '/auth/google', {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(response.status, 'Could not disconnect Google.')
  }
}

const primaryButton =
  'inline-flex h-9 cursor-pointer items-center rounded-lg border-0 bg-accent px-3.5 text-sm font-medium text-accent-fg no-underline transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60'
const secondaryButton =
  'inline-flex h-9 cursor-pointer items-center rounded-lg border border-border bg-surface px-3.5 text-sm font-medium text-text no-underline transition-[background-color,transform] duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60'

function GoogleAccount() {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const connection = useQuery({
    queryKey: ['google-connection'],
    queryFn: fetchConnection,
    retry: false,
  })
  const connected = connection.data?.connected === true
  const driveAccess = useQuery({
    queryKey: ['google-drive-access'],
    queryFn: verifyDriveAccess,
    enabled: connected,
    retry: false,
  })
  const disconnectMutation = useMutation({
    mutationFn: disconnect,
    onSuccess: () => {
      setConfirming(false)
      queryClient.setQueryData(['google-connection'], {
        connected: false,
        email: null,
      })
      queryClient.removeQueries({ queryKey: ['google-drive-access'] })
    },
  })

  if (connection.isPending) {
    return <p className="m-0 text-sm text-muted">Checking connection…</p>
  }
  if (connection.isError) {
    return (
      <p role="alert" className="m-0 text-sm text-muted">
        Could not reach the workspace service. Try again in a moment.
      </p>
    )
  }

  if (!connected) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-sm text-muted">
          Not connected. Connect Google to choose folders and sync documents.
        </p>
        <a href={API_BASE + '/auth/google/start'} className={primaryButton}>
          Connect Google
        </a>
      </div>
    )
  }

  const accessLost = driveAccess.data === false || driveAccess.isError
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="m-0 truncate text-sm font-medium text-text">
            {connection.data.email}
          </p>
          <p className="m-0 mt-1 flex items-center gap-1.5 text-sm text-muted">
            {driveAccess.isPending ? (
              'Checking Drive access…'
            ) : accessLost ? (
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
        </div>
        <div className="flex gap-2">
          <a
            href={API_BASE + '/auth/google/start?force_reconsent=true'}
            className={accessLost ? primaryButton : secondaryButton}
          >
            Reconnect
          </a>
          {!confirming && (
            <button
              type="button"
              onClick={() => setConfirming(true)}
              className={secondaryButton}
            >
              Disconnect
            </button>
          )}
        </div>
      </div>

      {confirming && (
        <div
          role="group"
          aria-label="Confirm disconnect"
          className="flex flex-col gap-3 rounded-lg border border-border bg-bg p-3 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="m-0 text-sm text-muted">
            This removes the app&apos;s access to your Google account. Documents
            already indexed stay on this device.
          </p>
          <div className="flex shrink-0 gap-2">
            <button
              type="button"
              onClick={() => setConfirming(false)}
              className={secondaryButton}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => disconnectMutation.mutate()}
              disabled={disconnectMutation.isPending}
              className={primaryButton}
            >
              {disconnectMutation.isPending
                ? 'Disconnecting…'
                : 'Disconnect Google'}
            </button>
          </div>
        </div>
      )}

      {disconnectMutation.isError && (
        <p role="alert" className="m-0 text-sm text-muted">
          Could not disconnect Google. Try again.
        </p>
      )}
    </div>
  )
}

export function SettingsPage() {
  return (
    <div className="flex flex-col gap-8 pt-6 md:pt-10">
      <header>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Settings
        </h1>
      </header>
      <section
        aria-labelledby="google-heading"
        className="rounded-xl border border-border bg-surface p-4 md:p-5"
      >
        <h2
          id="google-heading"
          className="m-0 mb-3 text-base font-semibold text-text"
        >
          Google account
        </h2>
        <GoogleAccount />
      </section>
    </div>
  )
}
