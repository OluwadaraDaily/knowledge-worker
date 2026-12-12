import { ChevronRight, ExternalLink } from 'lucide-react'
import { useId, useState } from 'react'

import type { SyncFailure } from './api'

/** Plain-language explanations for the backend's failure reason codes. */
const REASONS: Record<string, string> = {
  authentication: 'Google access expired. Reconnect in Settings.',
  rate_limit: 'Google is limiting requests. Sync again in a few minutes.',
  transient: 'Google had a temporary problem. Sync again.',
  upstream: 'Google could not return this document. Sync again.',
  malformed: 'Google returned this document in a form the app could not read.',
  processing: 'The document content could not be read.',
  embedding_authentication:
    'The indexing service rejected its API key. Check the server configuration.',
  embedding_quota:
    'The OpenAI account has no remaining credit. Add credit or raise the spending limit, then sync again.',
  embedding_rate_limit:
    'The indexing service is limiting requests. Sync again later.',
  embedding_transient:
    'The indexing service had a temporary problem. Sync again.',
  embedding_upstream:
    'The indexing service could not process this document. Sync again.',
  embedding_malformed:
    'The indexing service returned an unexpected response. Sync again.',
}

function describeFailure(reason: string) {
  return REASONS[reason] ?? 'Unexpected error. The server log has details.'
}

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
