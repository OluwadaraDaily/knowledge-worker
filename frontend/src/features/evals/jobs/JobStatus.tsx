import type { UseQueryResult } from '@tanstack/react-query'

import { LoadError } from '../../../shared/ui/LoadError'
import type { Job } from '../types'
import { JobProgress } from './JobProgress'

/** Progress while a job runs, then how it ended; or a retry if polling it failed. */
export function JobStatus({
  job,
  running,
  completed,
  lost,
}: {
  job: UseQueryResult<Job>
  running: (job: Job) => string
  completed: (job: Job) => string
  lost: string
}) {
  return (
    <>
      {job.data?.status === 'running' && (
        <JobProgress job={job.data} message={running(job.data)} />
      )}
      {job.data?.status === 'completed' && (
        <p role="status" className="m-0 text-sm text-muted">
          {completed(job.data)}
        </p>
      )}
      {job.data?.status === 'failed' && (
        <p role="alert" className="m-0 text-sm text-danger">
          {job.data.error}
        </p>
      )}
      {job.isError && (
        <LoadError
          message={lost}
          onRetry={() => void job.refetch()}
          retrying={job.isFetching}
        />
      )}
    </>
  )
}
