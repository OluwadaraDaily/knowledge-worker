import type { RunDetail, RunQuestion, RunSummary } from '../types'
import { RankChip } from './RankChip'
import { cellPadding, stickyCell } from './tableStyles'

/** One row per question, with where each run ranked its right passage. */
export function QuestionRows({
  rows,
  runs,
  details,
  byRun,
}: {
  rows: RunQuestion[]
  runs: RunSummary[]
  details: (RunDetail | undefined)[]
  byRun: Map<string, RunQuestion>[]
}) {
  return (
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
  )
}
