import { useQuery } from '@tanstack/react-query'
import { Navigate } from '@tanstack/react-router'

import { useViewerQuery } from '../../shared/lib/viewer'
import { fetchLatestRun, fetchSelectedFolders, isIndexed } from '../sources'
import { CONNECTION_QUERY_KEY, fetchConnection } from './connection'

/** `/` sends set-up users and demo visitors to Ask, and everyone else to the guided setup. */
export function HomeRedirect() {
  const connection = useQuery({
    queryKey: CONNECTION_QUERY_KEY,
    queryFn: fetchConnection,
    retry: false,
  })
  const viewer = useViewerQuery()
  const connected = connection.data?.connected === true
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: connected,
    retry: false,
  })
  const latestRun = useQuery({
    queryKey: ['latest-sync-run'],
    queryFn: fetchLatestRun,
    enabled: connected,
    retry: false,
  })

  if (viewer.data?.kind === 'demo') return <Navigate to="/ask" replace />
  if (
    viewer.isPending ||
    connection.isPending ||
    (connected && (folders.isPending || latestRun.isPending))
  ) {
    return null
  }
  const ready =
    connected && (folders.data?.length ?? 0) > 0 && isIndexed(latestRun.data)
  return <Navigate to={ready ? '/ask' : '/setup'} replace />
}
