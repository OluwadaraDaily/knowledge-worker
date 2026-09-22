import type { ChatSource } from './types'

export function SourceLink({ source }: { source: ChatSource }) {
  if (!source.web_url) {
    return (
      <span className="source-link source-link-unavailable">
        {source.document_title}
      </span>
    )
  }

  return (
    <a
      className="source-link"
      href={source.web_url}
      target="_blank"
      rel="noreferrer"
    >
      {source.document_title} ↗
    </a>
  )
}
