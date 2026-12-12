import { ChevronRight, ExternalLink } from 'lucide-react'
import { useId, useState } from 'react'

import type { SyncFailure } from '../types'
import { describeFailure } from './failureReasons'

export function FailedDocuments({ failures }: { failures: SyncFailure[] }) {
  const [open, setOpen] = useState(false)
  const listId = useId()

  return (
    <div className="mt-3">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((value) => !value)}
        className="inline-flex cursor-pointer items-center gap-1 rounded-sm border-0 bg-transparent p-0 text-sm text-muted transition-colors duration-150 hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        <ChevronRight
          className={`size-4 transition-transform duration-200 ease-out motion-reduce:transition-none ${open ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
        {open ? 'Hide' : 'Show'} {failures.length} failed{' '}
        {failures.length === 1 ? 'document' : 'documents'}
      </button>
      {open && (
        <ul
          id={listId}
          className="m-0 mt-2 list-none divide-y divide-border rounded-lg border border-border p-0"
        >
          {failures.map((failure) => (
            <li
              key={failure.google_file_id}
              className="flex min-w-0 flex-col gap-0.5 px-3 py-2.5 text-sm"
            >
              {failure.web_url ? (
                <a
                  href={failure.web_url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex min-w-0 items-center gap-1.5 rounded-sm font-medium text-text no-underline hover:underline focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <span className="truncate">{failure.title}</span>
                  <ExternalLink
                    className="size-3.5 shrink-0 text-subtle"
                    aria-hidden="true"
                  />
                </a>
              ) : (
                <span className="truncate font-medium text-text">
                  {failure.title}
                </span>
              )}
              <span className="text-muted">
                {describeFailure(failure.reason)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
