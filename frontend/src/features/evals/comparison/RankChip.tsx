import type { RunQuestion } from '../types'

const chip =
  'inline-flex h-7 min-w-8 items-center justify-center rounded-md px-1.5 text-sm tabular-nums'

/** Fill fades as the right passage sinks: solid for first, tint for top 3, outline below. */
export function RankChip({
  question,
  topK,
}: {
  question: RunQuestion | undefined
  topK: number
}) {
  if (question === undefined) {
    return <span className="text-xs text-subtle">Not in this run</span>
  }
  if (question.error) {
    return (
      <span
        className={`${chip} border border-danger font-semibold text-danger`}
        title={`Search failed (${question.error})`}
      >
        <span aria-hidden="true">!</span>
        <span className="sr-only">Search failed</span>
      </span>
    )
  }
  if (question.rank === null) {
    return (
      <span
        className={`${chip} border border-dashed border-border text-subtle`}
      >
        <span aria-hidden="true">—</span>
        <span className="sr-only">Not in the top {topK}</span>
      </span>
    )
  }
  const tone =
    question.rank === 1
      ? 'bg-accent font-semibold text-accent-fg'
      : question.rank <= 3
        ? 'bg-accent-soft font-semibold text-accent'
        : 'border border-border text-muted'
  return <span className={`${chip} ${tone}`}>{question.rank}</span>
}
