import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { CONNECTION_QUERY_KEY, fetchConnection } from '../connection'
import {
  fetchPickedDocuments,
  fetchSelectedFolders,
  isIndexed,
  useSync,
} from '../sources'
import type { Step } from './types'

/** Where the user is in setup: connection, saved sources and the latest sync. */
export function useSetupState() {
  const [editingFolders, setEditingFolders] = useState(false)
  // False when the user arrived already set up (e.g. reconnecting a known account).
  const [progressedThisVisit, setProgressedThisVisit] = useState(false)
  const connection = useQuery({
    queryKey: CONNECTION_QUERY_KEY,
    queryFn: fetchConnection,
    retry: false,
  })
  const connected = connection.data?.connected === true
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: connected,
    retry: false,
  })
  const picks = useQuery({
    queryKey: ['picked-documents'],
    queryFn: fetchPickedDocuments,
    enabled: connected,
    retry: false,
  })
  const sync = useSync({ enabled: connected })
  const { latestRun } = sync

  // Folders or individually picked Docs: either is enough to sync.
  const hasFolders =
    (folders.data?.length ?? 0) > 0 || (picks.data?.length ?? 0) > 0
  const current: Step = !connected ? 1 : !hasFolders || editingFolders ? 2 : 3

  return {
    connected,
    connectionFailed: connection.isError,
    loading:
      connection.isPending ||
      (connected &&
        (folders.isPending || picks.isPending || latestRun.isPending)),
    hasFolders,
    folderCount: folders.data?.length ?? 0,
    current,
    completed: (step: Step) =>
      step === 1
        ? connected
        : step === 2
          ? hasFolders
          : isIndexed(latestRun.data),
    finished: current === 3 && isIndexed(latestRun.data),
    sync,
    progressedThisVisit,
    markProgressed: () => setProgressedThisVisit(true),
    setEditingFolders,
  }
}
