import { ChevronRight, ExternalLink } from 'lucide-react'
import { useId, useState } from 'react'

import type { ChatResponse, ChatSource } from './types'

const linkClass =
  'rounded-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

function SourceCard({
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
  const cardClass =
    'flex min-w-0 flex-col rounded-lg border border-border bg-surface px-3 py-2.5 no-underline'

  if (!source.web_url) {
    return <div className={cardClass}>{body}</div>
  }
  return (
    <a
      href={source.web_url}
      target="_blank"
      rel="noreferrer"
      aria-label={`Open ${source.document_title} in Google Docs`}
      className={`${cardClass} transition-colors duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
    >
      {body}
    </a>
  )
}

function Citations({
  response,
  numberOf,
}: {
  response: ChatResponse
  numberOf: Map<string, number>
}) {
  const [open, setOpen] = useState(false)
  const panelId = useId()

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className="inline-flex cursor-pointer items-center gap-1 rounded-sm border-0 bg-transparent p-0 text-sm text-muted transition-colors duration-150 hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        <ChevronRight
          className={`size-4 transition-transform duration-200 ease-out motion-reduce:transition-none ${open ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
        {open ? 'Hide citations' : 'Show citations'}
      </button>
      {/* Animating grid rows from 0fr to 1fr reveals content of any height. */}
      <div
        id={panelId}
        inert={!open}
        className={`grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none ${open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}
      >
        <ol className="m-0 min-h-0 list-none overflow-hidden p-0">
          {response.citations.map((citation) => (
            <li
              key={citation.claim}
              className="border-b border-border py-3 text-sm leading-6 text-muted last:border-b-0"
            >
              <p className="m-0 text-text">{citation.claim}</p>
              <p className="m-0 mt-1 flex flex-wrap gap-x-3 gap-y-1">
                {citation.sources.map((source) =>
                  source.web_url ? (
                    <a
                      key={source.source_id}
                      href={source.web_url}
                      target="_blank"
                      rel="noreferrer"
                      className={linkClass}
                    >
                      [{numberOf.get(source.source_id)}] {source.document_title}
                    </a>
                  ) : (
                    <span key={source.source_id}>
                      [{numberOf.get(source.source_id)}] {source.document_title}
                    </span>
                  ),
                )}
              </p>
            </li>
          ))}
        </ol>
      </div>
    </div>
  )
}

export function Answer({ response }: { response: ChatResponse }) {
  const numberOf = new Map(
    response.sources.map((source, index) => [source.source_id, index + 1]),
  )

  return (
    <div className="flex flex-col gap-6">
      {response.sources.length > 0 && (
        <section aria-labelledby="sources-heading">
          <h2
            id="sources-heading"
            className="m-0 mb-2 text-sm font-medium text-muted"
          >
            Sources
          </h2>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {response.sources.map((source, index) => (
              <SourceCard
                key={source.source_id}
                source={source}
                number={index + 1}
              />
            ))}
          </div>
        </section>
      )}

      <section aria-labelledby="answer-heading">
        <h2
          id="answer-heading"
          className="m-0 mb-2 text-sm font-medium text-muted"
        >
          Answer
        </h2>
        <p className="m-0 text-base leading-7 whitespace-pre-wrap text-text">
          {response.answer}
        </p>
      </section>

      {response.citations.length > 0 && (
        <Citations response={response} numberOf={numberOf} />
      )}
    </div>
  )
}
