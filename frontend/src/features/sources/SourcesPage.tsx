import { useQuery } from '@tanstack/react-query'

import { ApiError } from '../../shared/lib/api'
import { ReconnectNotice } from '../../shared/ui/ReconnectNotice'
import { fetchSelectedFolders } from './api'
import { SelectedFolders } from './SelectedFolders'
import { useSync } from './sync/useSync'
import { SyncStatus } from './SyncStatus'

const isUnauthorized = (error: unknown) =>
  error instanceof ApiError && error.status === 401

export function SourcesPage() {
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    retry: false,
  })
  const sync = useSync()
  const disconnected =
    isUnauthorized(folders.error) || isUnauthorized(sync.latestRun.error)

  return (
    <div className="flex flex-col gap-8 pt-6 md:pt-10">
      <header>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Sources
        </h1>
        <p className="m-0 mt-1 text-base text-muted">
          Google Docs in these folders are searchable from Ask.
        </p>
      </header>

      {disconnected ? (
        <ReconnectNotice message="Reconnect Google to manage your sources." />
      ) : (
        <>
          <SyncStatus canSync={(folders.data?.length ?? 0) > 0} sync={sync} />
          <SelectedFolders folders={folders} />
        </>
      )}
    </div>
  )
}
