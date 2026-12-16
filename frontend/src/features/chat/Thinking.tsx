import { useEffect, useState } from 'react'

/** What the backend is doing, in order; each line shows from its start time (ms). */
const STAGES = [
  { from: 0, text: 'Searching your documents' },
  { from: 1800, text: 'Reading the best matches' },
  { from: 4500, text: 'Writing the answer' },
] as const

/** A live "working on it" row while an answer is on its way. */
export function Thinking() {
  const [stage, setStage] = useState(0)

  useEffect(() => {
    const timers = STAGES.slice(1).map(({ from }, index) =>
      window.setTimeout(() => setStage(index + 1), from),
    )
    return () => timers.forEach((timer) => window.clearTimeout(timer))
  }, [])

  return (
    <div className="flex h-7 items-center gap-3">
      {/* Announced once; the changing stage line below is for sighted users. */}
      <span role="status" className="sr-only">
        Answering your question
      </span>
      <span className="flex items-center gap-1.5" aria-hidden="true">
        {[0, 1, 2].map((dot) => (
          <span
            key={dot}
            className="thinking-dot size-2 rounded-full bg-accent"
            style={{ animationDelay: `${dot * 140}ms` }}
          />
        ))}
      </span>
      <span
        key={stage}
        aria-hidden="true"
        className="thinking-stage thinking-shimmer text-[15px] font-medium tracking-[-0.005em]"
      >
        {STAGES[stage].text}
      </span>
    </div>
  )
}
