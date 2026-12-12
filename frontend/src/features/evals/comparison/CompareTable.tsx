import { questionRows, ranksDiffer } from '../runs'
import type { RunDetail, RunSummary } from '../types'
import { CompareTableHeader } from './CompareTableHeader'
import { MetricRows } from './MetricRows'
import { QuestionRows } from './QuestionRows'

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
        <CompareTableHeader runs={runs} />
        <MetricRows runs={runs} />
        <QuestionRows rows={rows} runs={runs} details={details} byRun={byRun} />
      </table>
      {loaded.length > 0 && rows.length === 0 && (
        <p className="m-0 px-3 py-4 text-sm text-muted">
          Every run ranked every question the same way.
        </p>
      )}
    </div>
  )
}
