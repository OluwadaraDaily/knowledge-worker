export const linkClass =
  'rounded-sm text-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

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
        className={`cursor-pointer border-0 bg-transparent p-0 disabled:cursor-wait disabled:opacity-60 ${linkClass}`}
      >
        {retrying ? 'Retrying…' : 'Try again'}
      </button>
    </p>
  )
}
