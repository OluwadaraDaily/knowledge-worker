import { Link } from '@tanstack/react-router'

import { linkButton } from '../../../shared/ui/styles'
import { RECONNECT_ERROR } from './api'

export function TreeLoadError({
  message,
  onRetry,
}: {
  message: string
  onRetry: () => void
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
    >
      <span>{message}</span>
      {message === RECONNECT_ERROR ? (
        <Link to="/settings" className={linkButton}>
          Reconnect Google
        </Link>
      ) : (
        <button type="button" className={linkButton} onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}
