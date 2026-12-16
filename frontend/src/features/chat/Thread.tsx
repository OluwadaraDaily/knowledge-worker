import { useEffect, useRef } from 'react'

import { AnswerView } from './AnswerView'
import type { Turn } from './types'

/** Every question of the visit with its answer, newest at the bottom. */
export function Thread({
  turns,
  onRetry,
}: {
  turns: Turn[]
  onRetry: (turn: Turn) => void
}) {
  const latestTurn = useRef<HTMLDivElement>(null)

  // Bring each new question to the top of the view, with its answer appearing below.
  useEffect(() => {
    if (turns.length < 2) return
    const reduced = window.matchMedia(
      '(prefers-reduced-motion: reduce)',
    ).matches
    latestTurn.current?.scrollIntoView({
      behavior: reduced ? 'auto' : 'smooth',
      block: 'start',
    })
  }, [turns.length])

  return (
    <div className="flex flex-1 flex-col">
      {turns.map((turn, index) => (
        <div
          key={turn.id}
          ref={index === turns.length - 1 ? latestTurn : undefined}
          className={[
            'scroll-mt-16',
            index > 0 ? 'border-t border-border' : '',
            // Room below the newest question, so it can scroll to the top like a fresh page.
            index > 0 && index === turns.length - 1
              ? 'min-h-[calc(100dvh-11rem)]'
              : '',
          ].join(' ')}
        >
          <AnswerView
            question={turn.question}
            answer={turn.answer}
            onRetry={() => onRetry(turn)}
          />
        </div>
      ))}
    </div>
  )
}
