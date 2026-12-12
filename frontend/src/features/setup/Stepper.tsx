import { Check } from 'lucide-react'

import type { Step } from './types'

const STEPS: { step: Step; label: string }[] = [
  { step: 1, label: 'Connect Google' },
  { step: 2, label: 'Choose folders and Docs' },
  { step: 3, label: 'Index documents' },
]

export function Stepper({
  current,
  completed,
  onSelect,
}: {
  current: Step
  completed: (step: Step) => boolean
  onSelect: (step: Step) => void
}) {
  return (
    <ol className="m-0 flex list-none flex-col gap-2 p-0 sm:flex-row sm:gap-6">
      {STEPS.map(({ step, label }) => {
        const done = completed(step) && step !== current
        const content = (
          <>
            <span
              className={`inline-flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                step === current
                  ? 'bg-accent text-accent-fg'
                  : done
                    ? 'bg-accent-soft text-accent'
                    : 'bg-hover text-subtle'
              }`}
            >
              {done ? <Check className="size-3.5" aria-hidden="true" /> : step}
            </span>
            <span
              className={
                step === current ? 'font-medium text-text' : 'text-muted'
              }
            >
              {label}
            </span>
          </>
        )
        return (
          <li key={step} aria-current={step === current ? 'step' : undefined}>
            {done && step === 2 ? (
              // Folders can be revisited; connecting and indexing have their own pages.
              <button
                type="button"
                onClick={() => onSelect(step)}
                className="flex cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent p-0 text-sm hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                {content}
              </button>
            ) : (
              <span className="flex items-center gap-2 text-sm">{content}</span>
            )}
          </li>
        )
      })}
    </ol>
  )
}
