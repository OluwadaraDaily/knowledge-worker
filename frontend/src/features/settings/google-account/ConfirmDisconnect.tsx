import { button } from '../../../shared/ui/styles'

export function ConfirmDisconnect({
  disconnecting,
  onCancel,
  onConfirm,
}: {
  disconnecting: boolean
  onCancel: () => void
  onConfirm: () => void
}) {
  return (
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
          onClick={onCancel}
          className={button('secondary')}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={disconnecting}
          className={button()}
        >
          {disconnecting ? 'Disconnecting…' : 'Disconnect Google'}
        </button>
      </div>
    </div>
  )
}
