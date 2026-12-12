import { button } from '../../../shared/ui/styles'
import { GOOGLE_START_URL } from '../../connection'
import { ConfirmDisconnect } from './ConfirmDisconnect'
import { DriveAccessStatus } from './DriveAccessStatus'
import type { useGoogleAccount } from './useGoogleAccount'

export function ConnectedAccount({
  email,
  account: {
    driveAccess,
    accessLost,
    confirming,
    setConfirming,
    disconnection,
  },
}: {
  email: string | null
  account: ReturnType<typeof useGoogleAccount>
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="m-0 truncate text-sm font-medium text-text">{email}</p>
          <DriveAccessStatus
            checking={driveAccess.isPending}
            lost={accessLost}
          />
        </div>
        <div className="flex gap-2">
          <a
            href={GOOGLE_START_URL}
            className={button(accessLost ? 'primary' : 'secondary')}
          >
            Reconnect
          </a>
          {!confirming && (
            <button
              type="button"
              onClick={() => setConfirming(true)}
              className={button('secondary')}
            >
              Disconnect
            </button>
          )}
        </div>
      </div>
      {confirming && (
        <ConfirmDisconnect
          disconnecting={disconnection.isPending}
          onCancel={() => setConfirming(false)}
          onConfirm={() => disconnection.mutate()}
        />
      )}
      {disconnection.isError && (
        <p role="alert" className="m-0 text-sm text-muted">
          Could not disconnect Google. Try again.
        </p>
      )}
    </div>
  )
}
