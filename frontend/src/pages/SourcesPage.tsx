import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Folder } from 'lucide-react'

import { fetchSelectedFolders } from '../components/sources/api'
import { SyncPanel } from '../components/sources/SyncPanel'
import { useSync } from '../components/sources/useSync'
import { ApiError } from '../lib/api'

const linkClass =
  'rounded-sm text-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** A failed load with a retry, e.g. when the backend was briefly unreachable. */
function LoadError({
  message,
  onRetry,
  retrying,
}: {
  message: string
  onRetry: () => void
  retrying: boolean
}) {
  return (
    <p
      role="alert"
      className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
    >
      {message}
      <button
        type="button"
        onClick={onRetry}
        disabled={retrying}
        className={`cursor-pointer border-0 bg-transparent p-0 disabled:cursor-wait disabled:opacity-60 ${linkClass}`}
      >
        {retrying ? 'Retrying…' : 'Try again'}
      </button>
    </p>
  )
}

export function SourcesPage() {
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    retry: false,
  })
  const { latestRun, sync, syncError } = useSync()

  const disconnected =
    (folders.error instanceof ApiError && folders.error.status === 401) ||
    (latestRun.error instanceof ApiError && latestRun.error.status === 401)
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
          ) : latestRun.isError ? (
            <LoadError
              message="Could not load sync status."
              onRetry={() => void latestRun.refetch()}
              retrying={latestRun.isFetching}
            />
          ) : (
            <SyncPanel
              run={latestRun.data ?? null}
              onSync={() => sync.mutate()}
              starting={sync.isPending}
              canSync={hasFolders}
              error={syncError}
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
              <LoadError
                message="Could not load your folders."
                onRetry={() => void folders.refetch()}
                retrying={folders.isFetching}
              />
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
