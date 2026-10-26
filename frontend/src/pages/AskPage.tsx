import { Link } from '@tanstack/react-router'
import { AlertCircle } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Answer } from '../components/chat/Answer'
import {
  DEFAULT_ERROR,
  requestActiveProcessingPlan,
  requestAnswer,
} from '../components/chat/api'
import type { ActiveProcessingPlan } from '../components/chat/api'
import { Composer } from '../components/chat/Composer'
import { ApiError } from '../lib/api'
import type { ChatResponse } from '../components/chat/types'

type PlanState =
  | { status: 'loading' }
  | { status: 'ready'; plan: ActiveProcessingPlan }
  | { status: 'error'; error: ApiError | null }

type AnswerState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'answered'; response: ChatResponse }
  | { status: 'error'; message: string }

const linkClass =
  'rounded-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

function SetupNotice({ error }: { error: ApiError | null }) {
  const action =
    error?.status === 401 ? (
      <Link to="/settings" className={linkClass}>
        Reconnect Google
      </Link>
    ) : error?.status === 404 ? (
      <Link to="/sources/folders" className={linkClass}>
        Review folders
      </Link>
    ) : null

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
    >
      <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
      <span>{error?.message ?? 'Could not check your documents.'}</span>
      {action}
    </div>
  )
}

function Thinking() {
  return (
    <div role="status" className="flex flex-col gap-2.5">
      <span className="text-sm text-muted">Searching your documents…</span>
      {['w-full', 'w-11/12', 'w-2/3'].map((width) => (
        <span
          key={width}
          aria-hidden="true"
          className={`h-3 ${width} animate-pulse rounded bg-hover motion-reduce:animate-none`}
        />
      ))}
    </div>
  )
}

export function AskPage() {
  const [plan, setPlan] = useState<PlanState>({ status: 'loading' })
  const [question, setQuestion] = useState('')
  const [askedQuestion, setAskedQuestion] = useState('')
  const [answer, setAnswer] = useState<AnswerState>({ status: 'idle' })

  useEffect(() => {
    const controller = new AbortController()
    requestActiveProcessingPlan(controller.signal).then(
      (activePlan) => setPlan({ status: 'ready', plan: activePlan }),
      (error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }
        setPlan({
          status: 'error',
          error: error instanceof ApiError ? error : null,
        })
      },
    )
    return () => controller.abort()
  }, [])

  async function ask(text: string) {
    if (plan.status !== 'ready') return
    setAskedQuestion(text)
    setAnswer({ status: 'loading' })
    try {
      const response = await requestAnswer(text, plan.plan.id)
      setAnswer({ status: 'answered', response })
      // Cleared only on success; after a failure the text stays for a retry.
      setQuestion('')
    } catch (error) {
      setAnswer({
        status: 'error',
        message: error instanceof Error ? error.message : DEFAULT_ERROR,
      })
    }
  }

  const composer = (
    <Composer
      value={question}
      onChange={setQuestion}
      onSubmit={() => void ask(question.trim())}
      disabled={plan.status !== 'ready'}
      busy={answer.status === 'loading'}
      placeholder={
        askedQuestion ? 'Ask a follow-up question' : 'Ask about your documents'
      }
    />
  )

  // One tree for both layouts so the composer is never remounted (keeps focus).
  return (
    <div
      className={
        askedQuestion
          ? 'flex min-h-[calc(100dvh-3.5rem)] flex-col'
          : 'flex flex-col pt-[14vh] md:pt-[20vh]'
      }
    >
      {askedQuestion ? (
        <article className="flex flex-1 flex-col gap-6 pt-6 pb-8 md:pt-10">
          <h1 className="m-0 text-xl font-semibold tracking-tight text-text md:text-2xl">
            {askedQuestion}
          </h1>

          {answer.status === 'loading' && <Thinking />}

          {answer.status === 'error' && (
            <div
              role="alert"
              className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
            >
              <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
              <span>{answer.message}</span>
              <button
                type="button"
                onClick={() => void ask(askedQuestion)}
                className={`cursor-pointer border-0 bg-transparent p-0 text-sm ${linkClass}`}
              >
                Try again
              </button>
            </div>
          )}

          {answer.status === 'answered' &&
            (answer.response.status === 'answered' ? (
              <Answer response={answer.response} />
            ) : (
              <p className="m-0 text-base leading-7 text-muted">
                I couldn&apos;t find enough in your documents to answer this.
                Try rephrasing, or check that the right folders are indexed.
              </p>
            ))}
        </article>
      ) : (
        <h1 className="m-0 mb-6 text-center text-2xl font-medium tracking-tight text-text md:text-3xl">
          What do you want to know?
        </h1>
      )}

      <div className={askedQuestion ? 'sticky bottom-0 bg-bg pt-2 pb-4' : ''}>
        {plan.status === 'error' && (
          <div className="mb-3">
            <SetupNotice error={plan.error} />
          </div>
        )}
        {composer}
      </div>
    </div>
  )
}
