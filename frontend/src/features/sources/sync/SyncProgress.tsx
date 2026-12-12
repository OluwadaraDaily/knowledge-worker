export function SyncProgress({ done, total }: { done: number; total: number }) {
  return (
    <div
      className="mt-4 h-1.5 overflow-hidden rounded-full bg-hover"
      role="progressbar"
      aria-label="Sync progress"
      aria-valuemin={0}
      aria-valuemax={total || undefined}
      aria-valuenow={total ? done : undefined}
    >
      {/* scaleX instead of width keeps the animation off layout. */}
      <div
        className="h-full origin-left rounded-full bg-accent transition-transform duration-300 ease-out motion-reduce:transition-none"
        style={{ transform: `scaleX(${total > 0 ? done / total : 0})` }}
      />
    </div>
  )
}
