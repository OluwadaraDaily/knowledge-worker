import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError } from '../../../shared/lib/api'
import { fetchLatestRun, isActive, startSync } from '../api'

const SYNC_POLL_MS = 1500
const LATEST_RUN_KEY = ['latest-sync-run']

/** Latest sync run (polled while active) and the action that starts a new one. */
export function useSync({ enabled = true }: { enabled?: boolean } = {}) {
  const queryClient = useQueryClient()
  const latestRun = useQuery({
    queryKey: LATEST_RUN_KEY,
    queryFn: fetchLatestRun,
    enabled,
    retry: false,
    refetchInterval: (query) =>
      isActive(query.state.data) ? SYNC_POLL_MS : false,
  })
  const sync = useMutation({
    mutationFn: startSync,
    onSuccess: (run) => queryClient.setQueryData(LATEST_RUN_KEY, run),
    // A 409 means a run already exists; show it instead of an error.
    onError: () => queryClient.invalidateQueries({ queryKey: LATEST_RUN_KEY }),
  })
  const syncError =
    sync.error instanceof ApiError && sync.error.status !== 409
      ? sync.error.message
      : null

  return { latestRun, sync, syncError }
}
