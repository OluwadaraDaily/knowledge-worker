import { Link } from '@tanstack/react-router'
import { AlertCircle } from 'lucide-react'

import type { ApiError } from '../../shared/lib/api'
import { link } from '../../shared/ui/styles'

/** Why questions can't be asked yet, with the page that fixes it. */
export function SetupNotice({ error }: { error: ApiError | null }) {
  const action =
    error?.status === 401 ? (
      <Link to="/settings" className={link}>
        Reconnect Google
      </Link>
    ) : error?.status === 404 ? (
      <Link to="/sources/folders" className={link}>
        Review folders
      </Link>
    ) : null

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
    >
      <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
      <span>{error?.message ?? 'Could not check your documents.'}</span>
      {action}
    </div>
  )
}
