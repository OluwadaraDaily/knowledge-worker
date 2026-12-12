import { timeAgo } from '../../shared/lib/time'
import type { RunDetail, RunQuestion, RunSummary } from './api'
import {
  STRATEGY_LABELS,
  bestIndexes,
  chunkingLabel,
  questionRows,
  ranksDiffer,
} from './runs'

const chip =
  'inline-flex h-7 min-w-8 items-center justify-center rounded-md px-1.5 text-sm tabular-nums'

/** Fill fades as the right passage sinks: solid for first, tint for top 3, outline below. */
function RankChip({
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

type Metric = {
  label: string
  value: (run: RunSummary) => number | null
  format: (value: number) => string
  higherIsBetter: boolean
}

const percent = (value: number) => `${Math.round(value * 100)}%`

function metricRows(runs: RunSummary[]): Metric[] {
  const cutoffs = [
    ...new Set(runs.flatMap((run) => Object.keys(run.metrics.hit_at))),
  ].sort((a, b) => Number(a) - Number(b))
  return [
    ...cutoffs.map((cutoff) => ({
      label: `Hit@${cutoff}`,
      value: (run: RunSummary) => run.metrics.hit_at[cutoff] ?? null,
      format: percent,
      higherIsBetter: true,
    })),
    {
      label: 'MRR',
      value: (run) => run.metrics.mrr,
      format: (value) => value.toFixed(3),
      higherIsBetter: true,
    },
    {
      label: 'Missed',
      value: (run) =>
        run.metrics.not_found.length + Object.keys(run.metrics.failed).length,
      format: (value) => String(value),
      higherIsBetter: false,
    },
  ]
}

const stickyCell = 'sticky left-0 z-[1] bg-surface'
const cellPadding = 'px-3 py-2'

export function CompareTable({
  runs,
  details,
  onlyDifferences,
}: {
  runs: RunSummary[]
  /** One entry per run; undefined while loading or when it failed to load. */
  details: (RunDetail | undefined)[]
  onlyDifferences: boolean
}) {
  const loaded = details.filter(
    (detail): detail is RunDetail => detail !== undefined,
  )
  const byRun = details.map(
    (detail) =>
      new Map(detail?.questions.map((question) => [question.id, question])),
  )
  const rows = questionRows(loaded.map((detail) => detail.questions)).filter(
    (row) =>
      !onlyDifferences ||
      ranksDiffer(
        details.flatMap((detail, index) =>
          detail ? [byRun[index].get(row.id)] : [],
        ),
      ),
  )

  return (
    <div className="overflow-x-auto rounded-xl border border-border bg-surface">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-border align-bottom">
            <th
              scope="col"
              className={`${stickyCell} ${cellPadding} min-w-48 font-medium text-subtle`}
            >
              <span className="text-xs">Setup</span>
            </th>
            {runs.map((run) => (
              <th
                key={run.id}
                scope="col"
                className={`${cellPadding} min-w-32 font-normal`}
              >
                <span className="block font-semibold text-text">
                  {chunkingLabel(run)}
                </span>
                <span className="block text-muted">
                  {STRATEGY_LABELS[run.strategy]} · top {run.top_k}
                </span>
                <span className="block text-xs break-words text-subtle">
                  {run.plan.embedding_model}
                </span>
                <span className="block text-xs text-subtle">
                  {timeAgo(run.started_at)}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="border-b border-border">
          {metricRows(runs).map((metric) => {
            const values = runs.map(metric.value)
            const best = bestIndexes(values, metric.higherIsBetter)
            return (
              <tr key={metric.label}>
                <th
                  scope="row"
                  className={`${stickyCell} ${cellPadding} font-medium text-muted`}
                >
                  {metric.label}
                </th>
                {values.map((value, index) => (
                  <td
                    key={runs[index].id}
                    className={`${cellPadding} tabular-nums ${
                      best.has(index)
                        ? 'font-semibold text-accent'
                        : 'text-text'
                    }`}
                  >
                    {value === null ? '–' : metric.format(value)}
                    {best.has(index) && (
                      <span className="sr-only"> (best)</span>
                    )}
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-b border-border last:border-b-0">
              <th
                scope="row"
                className={`${stickyCell} ${cellPadding} max-w-72 font-normal`}
              >
                <span className="block text-xs text-subtle tabular-nums">
                  {row.id}
                </span>
                <span
                  className="line-clamp-2 text-text"
                  title={row.question ?? undefined}
                >
                  {row.question ?? 'Question text unavailable'}
                </span>
              </th>
              {runs.map((run, index) => (
                <td key={run.id} className={cellPadding}>
                  {details[index] === undefined ? (
                    <span className="text-xs text-subtle">Not loaded</span>
                  ) : (
                    <RankChip
                      question={byRun[index].get(row.id)}
                      topK={run.top_k}
                    />
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {loaded.length > 0 && rows.length === 0 && (
        <p className="m-0 px-3 py-4 text-sm text-muted">
          Every run ranked every question the same way.
        </p>
      )}
    </div>
  )
}
