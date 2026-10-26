import { Link } from '@tanstack/react-router'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { AnswerView } from '../components/chat/AnswerView'
import { LogoMark } from '../components/LogoMark'
import type { ChatResponse } from '../components/chat/types'

type ActiveProcessingPlan = {
  id: string
  name: string
}

const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

const DEFAULT_ERROR = 'The workspace could not respond. Try again.'
const PROCESSING_NOT_STARTED_ERROR =
  'Your folders are saved, but document processing has not started yet.'

async function readResponseError(response: Response, fallback: string) {
  if (response.status === 401) {
    return 'Reconnect Google before asking questions.'
  }
  if (response.status === 404) {
    return PROCESSING_NOT_STARTED_ERROR
  }
  if (response.status === 422) {
    return 'That question could not be sent. Try a shorter question.'
  }
  if (response.status >= 500) {
    return fallback
  }
  return fallback
}

async function requestActiveProcessingPlan(signal?: AbortSignal) {
  const response = await fetch(API_BASE + '/search/processing-plans/active', {
    credentials: 'include',
    signal,
  })
  if (!response.ok) {
    throw new Error(
      await readResponseError(response, 'No active plan is ready.'),
    )
  }
  return (await response.json()) as ActiveProcessingPlan
}

async function requestAnswer(question: string, processingPlanId: string) {
  const response = await fetch(API_BASE + '/chat', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      processing_plan_id: processingPlanId,
      top_k: 8,
    }),
  })
  if (!response.ok) {
    throw new Error(await readResponseError(response, DEFAULT_ERROR))
  }
  return (await response.json()) as ChatResponse
}

export function ChatPage() {
  const [processingPlan, setProcessingPlan] =
    useState<ActiveProcessingPlan | null>(null)
  const [processingPlanState, setProcessingPlanState] = useState<
    'loading' | 'ready' | 'error'
  >('loading')
  const [processingPlanError, setProcessingPlanError] = useState<string | null>(
    null,
  )
  const [question, setQuestion] = useState('')
  const [submittedQuestion, setSubmittedQuestion] = useState('')
  const [response, setResponse] = useState<ChatResponse | null>(null)
  const [answerState, setAnswerState] = useState<'idle' | 'loading' | 'error'>(
    'idle',
  )
  const [answerError, setAnswerError] = useState<string | null>(null)

  async function loadProcessingPlan(signal?: AbortSignal) {
    setProcessingPlanState('loading')
    setProcessingPlanError(null)
    try {
      const activeProcessingPlan = await requestActiveProcessingPlan(signal)
      setProcessingPlan(activeProcessingPlan)
      setProcessingPlanState('ready')
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        return
      }
      setProcessingPlanState('error')
      setProcessingPlanError(
        error instanceof Error ? error.message : 'No active plan is ready.',
      )
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    async function initializeProcessingPlan() {
      try {
        const activeProcessingPlan = await requestActiveProcessingPlan(
          controller.signal,
        )
        setProcessingPlan(activeProcessingPlan)
        setProcessingPlanState('ready')
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') {
          return
        }
        setProcessingPlanState('error')
        setProcessingPlanError(
          error instanceof Error ? error.message : 'No active plan is ready.',
        )
      }
    }
    void initializeProcessingPlan()
    return () => controller.abort()
  }, [])

  async function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalizedQuestion = question.trim()
    if (!normalizedQuestion || !processingPlan || answerState === 'loading') {
      return
    }

    setSubmittedQuestion(normalizedQuestion)
    setAnswerState('loading')
    setAnswerError(null)
    setResponse(null)
    try {
      const answer = await requestAnswer(normalizedQuestion, processingPlan.id)
      setResponse(answer)
      setAnswerState('idle')
      // Cleared only on success; after a failure the text stays for a retry.
      setQuestion('')
    } catch (error) {
      setAnswerState('error')
      setAnswerError(error instanceof Error ? error.message : DEFAULT_ERROR)
    }
  }

  async function retryQuestion() {
    if (!submittedQuestion || !processingPlan) {
      return
    }
    await requestAnswerFromRetry(submittedQuestion, processingPlan.id)
  }

  async function requestAnswerFromRetry(nextQuestion: string, planId: string) {
    setAnswerState('loading')
    setAnswerError(null)
    try {
      const answer = await requestAnswer(nextQuestion, planId)
      setResponse(answer)
      setAnswerState('idle')
      // Cleared only on success; after a failure the text stays for a retry.
      setQuestion('')
    } catch (error) {
      setAnswerState('error')
      setAnswerError(error instanceof Error ? error.message : DEFAULT_ERROR)
    }
  }

  const isBusy = processingPlanState === 'loading' || answerState === 'loading'
  const canAsk = processingPlanState === 'ready' && answerState !== 'loading'

  return (
    <div className="setup-shell chat-shell">
      <header className="site-header setup-header">
        <Link className="brand" to="/">
          <LogoMark />
          <span>private knowledge worker</span>
        </Link>
        <nav className="chat-nav" aria-label="Workspace settings">
          <Link to="/folders">Folders</Link>
          <Link to="/connect">Connection</Link>
        </nav>
      </header>

      <main className="chat-main">
        <div className="chat-heading">
          <div>
            <p className="eyebrow">Workspace / ask your sources</p>
            <h1>What are you trying to find?</h1>
            <p className="chat-description">
              Ask in plain language. Every answer stays close to the Google Docs
              you chose.
            </p>
          </div>
          <span className="read-only-label">
            <span className="status-dot" aria-hidden="true" />
            read only
          </span>
        </div>

        <div className="chat-layout">
          <section
            className="conversation-card"
            aria-labelledby="conversation-title"
          >
            <div className="conversation-card-header">
              <div>
                <p className="card-kicker">Private workspace</p>
                <h2 id="conversation-title">A question, then the trail.</h2>
              </div>
              {processingPlan && (
                <span className="processing-plan-label">
                  {processingPlan.name}
                </span>
              )}
            </div>

            <div className="conversation-body" aria-live="polite">
              {submittedQuestion && answerState !== 'error' && (
                <p className="asked-question">
                  <span>You asked</span> {submittedQuestion}
                </p>
              )}
              {answerState === 'loading' && (
                <div className="chat-state" role="status">
                  <span
                    className="state-mark state-mark-loading"
                    aria-hidden="true"
                  />
                  <strong>Reading your sources…</strong>
                  <p>Looking for evidence across your processed documents.</p>
                </div>
              )}

              {answerState === 'error' && (
                <div className="chat-state chat-state-error" role="alert">
                  <span className="state-mark" aria-hidden="true">
                    !
                  </span>
                  <strong>{answerError}</strong>
                  <p>
                    Your question is still here. Try again when you&apos;re
                    ready.
                  </p>
                  <button
                    className="text-button"
                    type="button"
                    onClick={() => void retryQuestion()}
                  >
                    Try again
                  </button>
                </div>
              )}

              {answerState === 'idle' && response === null && (
                <div className="chat-state chat-state-empty" role="status">
                  <span className="state-mark" aria-hidden="true">
                    ?
                  </span>
                  <strong>Your answer will appear here.</strong>
                  <p>
                    Start with a decision, a date, or a detail you remember.
                  </p>
                </div>
              )}

              {answerState === 'idle' &&
                response?.status === 'insufficient_evidence' && (
                  <div className="chat-state chat-state-empty" role="status">
                    <span className="state-mark" aria-hidden="true">
                      ∅
                    </span>
                    <strong>There is not enough evidence yet.</strong>
                    <p>{response.answer}</p>
                    <span className="chat-state-note">
                      Try another question or connect more folders.
                    </span>
                  </div>
                )}

              {answerState === 'idle' && response?.status === 'answered' && (
                <AnswerView response={response} />
              )}
            </div>

            <form className="question-form" onSubmit={submitQuestion}>
              <label htmlFor="question">Ask your workspace</label>
              <textarea
                id="question"
                name="question"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="What did we decide about the launch?"
                maxLength={4000}
                rows={3}
                disabled={!canAsk}
              />
              <div className="question-form-footer">
                <span>{question.length.toLocaleString()} / 4,000</span>
                <button
                  className="button button-dark"
                  type="submit"
                  disabled={!canAsk || !question.trim()}
                >
                  <span>{isBusy ? 'Working…' : 'Ask question'}</span>
                  <span className="button-arrow" aria-hidden="true">
                    ↗
                  </span>
                </button>
              </div>
            </form>
          </section>

          <aside className="chat-sidebar" aria-label="Workspace status">
            <div className="chat-status-card">
              <p className="card-kicker">Processing status</p>
              {processingPlanState === 'loading' && (
                <p role="status">Checking your processed workspace…</p>
              )}
              {processingPlanState === 'ready' && (
                <>
                  <strong>Ready for questions.</strong>
                  <p>
                    Answers use your active processing plan and include source
                    links when evidence is found.
                  </p>
                </>
              )}
              {processingPlanState === 'error' && (
                <div role="alert">
                  <strong>{processingPlanError}</strong>
                  <p>
                    {processingPlanError === PROCESSING_NOT_STARTED_ERROR
                      ? 'Selecting folders saves your source scope. The initial sync must run before documents can be searched.'
                      : 'Finish setup or try checking the workspace again.'}
                  </p>
                  <button
                    className="text-button"
                    type="button"
                    onClick={() => void loadProcessingPlan()}
                  >
                    Check again
                  </button>
                </div>
              )}
            </div>
            <div className="chat-sidebar-links">
              <p className="card-kicker">Manage sources</p>
              <Link to="/folders">
                Review source folders <span aria-hidden="true">↗</span>
              </Link>
              <Link to="/connect">
                Check Google connection <span aria-hidden="true">↗</span>
              </Link>
            </div>
          </aside>
        </div>
      </main>
    </div>
  )
}
