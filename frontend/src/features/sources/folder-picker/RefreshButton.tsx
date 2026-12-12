import { RefreshCw } from 'lucide-react'

export function RefreshButton({
  label,
  refreshing,
  onRefresh,
}: {
  label: string
  refreshing: boolean
  onRefresh: () => void
}) {
  return (
    <button
      type="button"
      onClick={onRefresh}
      disabled={refreshing}
      aria-label={label}
      title={label}
      className="inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-muted transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-wait"
    >
      <RefreshCw
        className={`size-4 ${refreshing ? 'animate-spin motion-reduce:animate-none' : ''}`}
        aria-hidden="true"
      />
    </button>
  )
}
