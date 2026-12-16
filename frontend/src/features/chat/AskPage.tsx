import { useViewer } from '../../shared/lib/viewer'
import { Composer } from './Composer'
import { DemoQuestions } from './DemoQuestions'
import { SetupNotice } from './SetupNotice'
import { Thread } from './Thread'
import { useAsk } from './useAsk'

export function AskPage() {
  const { plan, question, setQuestion, turns, busy, ask, retry } = useAsk()
  const demo = useViewer()?.kind === 'demo'
  const hasTurns = turns.length > 0

  // One tree for both layouts so the composer is never remounted (keeps focus).
  return (
    <div
      className={
        hasTurns
          ? 'flex min-h-[calc(100dvh-3.5rem)] flex-col'
          : 'flex flex-col pt-[14vh] md:pt-[20vh]'
      }
    >
      <h1
        className={
          hasTurns
            ? 'sr-only'
            : 'm-0 mb-6 text-center text-2xl font-medium tracking-tight text-text md:text-3xl'
        }
      >
        {hasTurns ? 'Ask' : 'What do you want to know?'}
      </h1>
      {hasTurns && (
        <Thread turns={turns} onRetry={(turn) => void retry(turn)} />
      )}

      <div className={hasTurns ? 'sticky bottom-0 bg-bg pt-2 pb-4' : ''}>
        {plan.status === 'error' && (
          <div className="mb-3">
            <SetupNotice error={plan.error} />
          </div>
        )}
        <Composer
          value={question}
          onChange={setQuestion}
          onSubmit={() => void ask(question.trim())}
          disabled={plan.status !== 'ready'}
          busy={busy}
          placeholder={
            hasTurns ? 'Ask another question' : 'Ask about your documents'
          }
        />
        {demo && !hasTurns && (
          <DemoQuestions
            onAsk={(text) => void ask(text)}
            disabled={plan.status !== 'ready'}
          />
        )}
      </div>
    </div>
  )
}
