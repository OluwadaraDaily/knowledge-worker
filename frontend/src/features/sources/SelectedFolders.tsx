import { Link } from '@tanstack/react-router'
import { Folder } from 'lucide-react'

import { LoadError } from '../../shared/ui/LoadError'
import { link } from '../../shared/ui/styles'
import type { SelectedFolder } from './types'

export function SelectedFolders({
  folders,
}: {
  folders: {
    data?: SelectedFolder[]
    isPending: boolean
    isError: boolean
    isFetching: boolean
    refetch: () => unknown
  }
}) {
  const hasFolders = (folders.data?.length ?? 0) > 0
  return (
    <section aria-labelledby="folders-heading">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <h2
          id="folders-heading"
          className="m-0 text-base font-semibold text-text"
        >
          Folders
        </h2>
        <Link to="/sources/folders" className={`${link} text-sm`}>
          {hasFolders ? 'Change folders' : 'Choose folders and Docs'}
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
          {folders.data?.map((folder) => (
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
          No folders selected yet. Choose folders and Docs, then sync to make
          their documents searchable.
        </p>
      )}
    </section>
  )
}
