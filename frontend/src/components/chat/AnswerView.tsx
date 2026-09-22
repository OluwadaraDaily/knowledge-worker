import { SourceCard } from './SourceCard'
import { SourceLink } from './SourceLink'
import type { ChatResponse } from './types'

export function AnswerView({ response }: { response: ChatResponse }) {
  return (
    <article className="answer-view">
      <div className="answer-meta">
        <span className="answer-status">
          <span className="status-dot" aria-hidden="true" /> grounded answer
        </span>
        <span>{response.strategy} retrieval</span>
      </div>
      <p className="answer-copy">{response.answer}</p>

      {response.citations.length > 0 && (
        <div className="citation-list">
          <p className="preview-label">Claim trail</p>
          {response.citations.map((citation) => (
            <div className="citation-row" key={citation.claim}>
              <span className="citation-mark" aria-hidden="true">
                ↳
              </span>
              <div>
                <p>{citation.claim}</p>
                <div className="citation-links">
                  {citation.sources.map((source) => (
                    <SourceLink key={source.source_id} source={source} />
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="source-cards">
        <div className="source-cards-heading">
          <p className="preview-label">Sources</p>
          <span>{response.sources.length.toString().padStart(2, '0')}</span>
        </div>
        {response.sources.map((source) => (
          <SourceCard key={source.source_id} source={source} />
        ))}
      </div>
    </article>
  )
}
