import { ExternalLink } from 'lucide-react'

import type { ChatSource } from '../types'

const cardClass =
  'flex min-w-0 flex-col rounded-lg border border-border bg-surface px-3 py-2.5 no-underline'

export function SourceCard({
  source,
  number,
}: {
  source: ChatSource
  number: number
}) {
  const body = (
    <>
      <span className="flex items-center gap-2 text-xs text-subtle">
        <span className="tabular-nums">{number}</span>
        <span className="truncate">{source.section || 'Document'}</span>
      </span>
      <span className="mt-1 flex items-center gap-1.5 text-sm font-medium text-text">
        <span className="truncate">{source.document_title}</span>
        {source.web_url && (
          <ExternalLink
            className="size-3.5 shrink-0 text-subtle"
            aria-hidden="true"
          />
        )}
      </span>
    </>
  )
  if (!source.web_url) {
    return <div className={cardClass}>{body}</div>
  }
  return (
    <a
      href={source.web_url}
      target="_blank"
      rel="noreferrer"
      aria-label={
        // Demo sources link to the app's own reader, not to Google Docs.
        source.web_url.startsWith('/')
          ? `Read ${source.document_title} in a new tab`
          : `Open ${source.document_title} in Google Docs`
      }
      className={`${cardClass} transition-colors duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
    >
      {body}
    </a>
  )
}
