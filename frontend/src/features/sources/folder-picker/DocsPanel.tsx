import { Search } from 'lucide-react'

import { linkButton } from '../../../shared/ui/styles'
import type { OwnedDocument } from '../types'
import { RECONNECT_ERROR } from './api'
import { DocList } from './DocList'

export function DocsPanel({
  docs,
  search,
  onSearch,
  picks,
  isCovered,
  onToggle,
  onRetry,
}: {
  docs: {
    data?: OwnedDocument[]
    isPending: boolean
    isError: boolean
    error: Error | null
  }
  search: string
  onSearch: (value: string) => void
  picks: Map<string, string>
  isCovered: (doc: OwnedDocument) => boolean
  onToggle: (id: string, name: string) => void
  onRetry: () => void
}) {
  if (docs.isPending) {
    return (
      <p role="status" className="m-0 px-4 py-6 text-sm text-muted">
        Loading your Docs… this can take a few seconds.
      </p>
    )
  }
  if (docs.isError || !docs.data) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-6 text-sm text-muted"
      >
        <span>
          {docs.error?.message === RECONNECT_ERROR
            ? RECONNECT_ERROR
            : 'Could not load your Docs.'}
        </span>
        <button type="button" className={linkButton} onClick={onRetry}>
          Try again
        </button>
      </div>
    )
  }
  return (
    <div className="flex flex-col">
      <div className="relative border-b border-border p-1.5">
        <Search
          className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-subtle"
          aria-hidden="true"
        />
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          aria-label="Search Docs"
          placeholder="Search by title or folder"
          className="h-9 w-full rounded-md border-0 bg-transparent pr-3 pl-9 text-sm text-text placeholder:text-subtle focus-visible:outline-2 focus-visible:outline-accent"
        />
      </div>
      <DocList
        docs={docs.data}
        search={search}
        picks={picks}
        isCovered={isCovered}
        onToggle={onToggle}
      />
    </div>
  )
}
