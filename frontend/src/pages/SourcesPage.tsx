import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Folder } from 'lucide-react'

import {
  fetchLatestRun,
  fetchSelectedFolders,
  isActive,
  startSync,
} from '../components/sources/api'
import { SyncPanel } from '../components/sources/SyncPanel'
import { ApiError } from '../lib/api'

const SYNC_POLL_MS = 1500

const linkClass =
  'rounded-sm text-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

export function SourcesPage() {
  const queryClient = useQueryClient()
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    retry: false,
  })
  const latestRun = useQuery({
    queryKey: ['latest-sync-run'],
    queryFn: fetchLatestRun,
    retry: false,
    // Poll only while a run is in progress.
    refetchInterval: (query) =>
      isActive(query.state.data) ? SYNC_POLL_MS : false,
  })
  const sync = useMutation({
    mutationFn: startSync,
    onSuccess: (run) => queryClient.setQueryData(['latest-sync-run'], run),
    // A 409 means a run already exists; show it instead of an error.
    onError: () =>
      queryClient.invalidateQueries({ queryKey: ['latest-sync-run'] }),
  })

  const disconnected =
    (folders.error instanceof ApiError && folders.error.status === 401) ||
    (latestRun.error instanceof ApiError && latestRun.error.status === 401)
  const syncError =
    sync.error instanceof ApiError && sync.error.status !== 409
      ? sync.error.message
      : null
  const hasFolders = (folders.data?.length ?? 0) > 0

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
        <p
          role="alert"
          className="m-0 flex flex-wrap gap-x-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
        >
          Reconnect Google to manage your sources.
          <Link to="/settings" className={linkClass}>
            Reconnect Google
          </Link>
        </p>
      ) : (
        <>
          {latestRun.isPending ? (
            <div
              className="h-32 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
              aria-hidden="true"
            />
          ) : (
            <SyncPanel
              run={latestRun.data ?? null}
              onSync={() => sync.mutate()}
              starting={sync.isPending}
              canSync={hasFolders}
              error={
                syncError ??
                (latestRun.isError ? 'Could not load sync status.' : null)
              }
            />
          )}

          <section aria-labelledby="folders-heading">
            <div className="mb-2 flex items-baseline justify-between gap-3">
              <h2
                id="folders-heading"
                className="m-0 text-base font-semibold text-text"
              >
                Folders
              </h2>
              <Link to="/sources/folders" className={linkClass}>
                {hasFolders ? 'Change folders' : 'Choose folders'}
              </Link>
            </div>
            {folders.isPending ? (
              <p className="m-0 text-sm text-muted">Loading folders…</p>
            ) : folders.isError ? (
              <p className="m-0 text-sm text-muted" role="alert">
                Could not load your folders.
              </p>
            ) : hasFolders ? (
              <ul className="m-0 list-none divide-y divide-border rounded-xl border border-border bg-surface p-0">
                {folders.data.map((folder) => (
                  <li
                    key={folder.id}
                    className="flex min-w-0 items-center gap-3 px-4 py-3 text-sm text-text"
                  >
                    <Folder
                      className="size-4 shrink-0 text-subtle"
                      aria-hidden="true"
                    />
                    <span className="truncate">{folder.name}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="m-0 text-sm text-muted">
                No folders selected yet. Choose folders, then sync to make their
                documents searchable.
              </p>
            )}
          </section>
        </>
      )}
    </div>
  )
}
