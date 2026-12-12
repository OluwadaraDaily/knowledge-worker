import { Link } from '@tanstack/react-router'

import { link } from './styles'

/** Shown when Google access is gone, with a link to reconnect in Settings. */
export function ReconnectNotice({ message }: { message: string }) {
  return (
    <p
      role="alert"
      className="m-0 flex flex-wrap gap-x-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
    >
      {message}
      <Link to="/settings" className={link}>
        Reconnect Google
      </Link>
    </p>
  )
}
