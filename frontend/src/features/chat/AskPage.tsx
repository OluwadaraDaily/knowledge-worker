import { useViewer } from '../../shared/lib/viewer'
import { AnswerView } from './AnswerView'
import { Composer } from './Composer'
import { DemoQuestions } from './DemoQuestions'
import { SetupNotice } from './SetupNotice'
import { useAsk } from './useAsk'

export function AskPage() {
  const { plan, question, setQuestion, askedQuestion, answer, ask } = useAsk()
  const demo = useViewer()?.kind === 'demo'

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
        <AnswerView
          question={askedQuestion}
          answer={answer}
          onRetry={() => void ask(askedQuestion)}
        />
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
        <Composer
          value={question}
          onChange={setQuestion}
          onSubmit={() => void ask(question.trim())}
          disabled={plan.status !== 'ready'}
          busy={answer.status === 'loading'}
          placeholder={
            askedQuestion
              ? 'Ask a follow-up question'
              : 'Ask about your documents'
          }
        />
        {demo && !askedQuestion && (
          <DemoQuestions
            onAsk={(text) => void ask(text)}
            disabled={plan.status !== 'ready'}
          />
        )}
      </div>
    </div>
  )
}
