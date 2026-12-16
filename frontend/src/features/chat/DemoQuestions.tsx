/** One question per sample document, named after the document that answers it. */
const QUESTIONS = [
  { source: 'Company history', question: 'Who founded Larkspur, and when?' },
  {
    source: 'Refund policy',
    question: 'How long do customers have to return unopened bags?',
  },
  {
    source: 'Q3 planning notes',
    question: 'Who owns the decision to pause the decaf range?',
  },
  {
    source: 'Barista onboarding',
    question: 'What is the house espresso recipe?',
  },
] as const

/** Sample questions a demo visitor can ask with one click. */
export function DemoQuestions({
  onAsk,
  disabled,
}: {
  onAsk: (question: string) => void
  disabled: boolean
}) {
  return (
    <section aria-labelledby="demo-questions" className="mt-6">
      <h2
        id="demo-questions"
        className="m-0 mb-2.5 text-xs font-medium text-subtle"
      >
        Try a question
      </h2>
      <ul className="m-0 grid list-none gap-2 p-0 sm:grid-cols-2">
        {QUESTIONS.map(({ source, question }) => (
          <li key={question}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onAsk(question)}
              className="group flex h-full w-full cursor-pointer flex-col items-start gap-1 rounded-lg border border-border bg-surface px-3.5 py-3 text-left transition-[background-color,border-color,transform] duration-150 ease-out hover:border-accent/40 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60 motion-reduce:transition-none motion-reduce:active:scale-100"
            >
              <span className="text-xs text-subtle">{source}</span>
              <span className="text-sm leading-snug font-medium text-text">
                {question}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
