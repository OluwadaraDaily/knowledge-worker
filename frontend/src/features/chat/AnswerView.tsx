import { AlertCircle } from 'lucide-react'

import { linkButton } from '../../shared/ui/styles'
import { Answer } from './answer/Answer'
import { Thinking } from './Thinking'
import type { AnswerState } from './types'

/** The asked question and whatever the answer is so far. */
export function AnswerView({
  question,
  answer,
  onRetry,
}: {
  question: string
  answer: AnswerState
  onRetry: () => void
}) {
  return (
    <article className="flex flex-1 flex-col gap-6 pt-6 pb-8 md:pt-10">
      <h1 className="m-0 text-xl font-semibold tracking-tight text-text md:text-2xl">
        {question}
      </h1>
      {answer.status === 'loading' && <Thinking />}
      {answer.status === 'error' && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
        >
          <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
          <span>{answer.message}</span>
          <button type="button" onClick={onRetry} className={linkButton}>
            Try again
          </button>
        </div>
      )}
      {answer.status === 'answered' &&
        (answer.response.status === 'answered' ? (
          <Answer response={answer.response} />
        ) : (
          <p className="m-0 text-base leading-7 text-muted">
            I couldn&apos;t find enough in your documents to answer this. Try
            rephrasing, or check that the right folders are indexed.
          </p>
        ))}
    </article>
  )
}
