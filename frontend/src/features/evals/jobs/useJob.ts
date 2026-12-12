import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { fetchActiveJob, fetchJob } from '../api'
import type { Job } from '../types'

const JOB_POLL_MS = 1000

/**
 * Follows one kind of background job: one this page started, or one already running
 * when it opened (e.g. after a reload). Calls onFinished once when it completes.
 */
export function useJob(kind: Job['kind'], onFinished: (job: Job) => void) {
  const activeJob = useQuery({
    queryKey: ['eval-active-job'],
    queryFn: fetchActiveJob,
    retry: false,
  })
  const [startedJobId, setStartedJobId] = useState<string | null>(null)
  const jobId =
    startedJobId ?? (activeJob.data?.kind === kind ? activeJob.data.id : null)
  const job = useQuery({
    queryKey: ['eval-job', jobId],
    queryFn: () => fetchJob(jobId!),
    enabled: jobId !== null,
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.status === 'running' ? JOB_POLL_MS : false,
  })

  const reported = useRef<string | null>(null)
  useEffect(() => {
    if (job.data?.status === 'completed' && reported.current !== job.data.id) {
      reported.current = job.data.id
      onFinished(job.data)
    }
  }, [job.data, onFinished])

  return {
    job,
    track: setStartedJobId,
    /** After a 409: look up whatever is running so its progress can be shown. */
    refreshActive: () => void activeJob.refetch(),
  }
}
