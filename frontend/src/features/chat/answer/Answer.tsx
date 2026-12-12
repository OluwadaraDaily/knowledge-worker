import type { ChatResponse } from '../types'
import { Citations } from './Citations'
import { SourceCard } from './SourceCard'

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
        <Citations citations={response.citations} numberOf={numberOf} />
      )}
    </div>
  )
}
