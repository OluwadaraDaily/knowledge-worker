import { linkButton } from './styles'

/** A failed load with a retry, e.g. when the backend was briefly unreachable. */
export function LoadError({
  message,
  onRetry,
  retrying,
}: {
  message: string
  onRetry: () => void
  retrying: boolean
}) {
  return (
    <p
      role="alert"
      className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
    >
      {message}
      <button
        type="button"
        onClick={onRetry}
        disabled={retrying}
        className={`${linkButton} disabled:cursor-wait disabled:opacity-60`}
      >
        {retrying ? 'Retrying…' : 'Try again'}
      </button>
    </p>
  )
}
