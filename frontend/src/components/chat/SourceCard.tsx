import type { ChatSource } from './types'

export function SourceCard({ source }: { source: ChatSource }) {
  return (
    <article className="source-card">
      <div className="source-card-icon" aria-hidden="true">
        ↗
      </div>
      <div>
        <h3>{source.document_title}</h3>
        <p>{source.section || 'Document source'}</p>
      </div>
      {source.web_url ? (
        <a
          className="source-card-open"
          href={source.web_url}
          target="_blank"
          rel="noreferrer"
          aria-label={`Open ${source.document_title} in Google Docs`}
        >
          Open
        </a>
      ) : (
        <span className="source-card-unavailable">Link unavailable</span>
      )}
    </article>
  )
}
