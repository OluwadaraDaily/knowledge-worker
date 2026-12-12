import type { Job } from '../types'

/** A status line and a bar for a running job. */
export function JobProgress({ job, message }: { job: Job; message: string }) {
  return (
    <div className="flex flex-col gap-2">
      <p role="status" className="m-0 text-sm text-muted tabular-nums">
        {message}
      </p>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-hover"
        role="progressbar"
        aria-label={
          job.kind === 'evaluation'
            ? 'Evaluation progress'
            : 'Indexing progress'
        }
        aria-valuemin={0}
        aria-valuemax={job.total}
        aria-valuenow={job.done}
      >
        {/* scaleX instead of width keeps the animation off layout. */}
        <div
          className="h-full origin-left rounded-full bg-accent transition-transform duration-300 ease-out motion-reduce:transition-none"
          style={{ transform: `scaleX(${job.done / Math.max(job.total, 1)})` }}
        />
      </div>
    </div>
  )
}
