import { Link } from '@tanstack/react-router'

import { ApiError } from '../../shared/lib/api'
import { LoadError } from '../../shared/ui/LoadError'
import { link } from '../../shared/ui/styles'

/** Why the sample documents can't be shown, with the page that fixes it. */
export function DocumentsError({
  error,
  onRetry,
  retrying,
}: {
  error: Error
  onRetry: () => void
  retrying: boolean
}) {
  const status = error instanceof ApiError ? error.status : 0
  if (![401, 403, 404].includes(status)) {
    return (
      <LoadError
        message={error.message}
        onRetry={onRetry}
        retrying={retrying}
      />
    )
  }
  return (
    <p role="alert" className="m-0 flex flex-wrap gap-x-2 text-sm text-muted">
      {error.message}
      {status === 401 && (
        <Link to="/setup" className={link}>
          Start the demo
        </Link>
      )}
      {status === 404 && (
        <Link to="/demo/documents" className={link}>
          See all sample documents
        </Link>
      )}
    </p>
  )
}
