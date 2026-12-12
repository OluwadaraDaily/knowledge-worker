import { link } from '../../../shared/ui/styles'
import type { ChatCitation } from '../types'

export function CitationItem({
  citation,
  numberOf,
}: {
  citation: ChatCitation
  numberOf: Map<string, number>
}) {
  return (
    <li className="border-b border-border py-3 text-sm leading-6 text-muted last:border-b-0">
      <p className="m-0 text-text">{citation.claim}</p>
      <p className="m-0 mt-1 flex flex-wrap gap-x-3 gap-y-1">
        {citation.sources.map((source) =>
          source.web_url ? (
            <a
              key={source.source_id}
              href={source.web_url}
              target="_blank"
              rel="noreferrer"
              className={link}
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
  )
}
