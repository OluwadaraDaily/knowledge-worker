import { bestIndexes } from '../runs'
import type { RunSummary } from '../types'
import { metricRows } from './metrics'
import { cellPadding, stickyCell } from './tableStyles'

/** One row per metric, with the best run's value highlighted. */
export function MetricRows({ runs }: { runs: RunSummary[] }) {
  return (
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
                  best.has(index) ? 'font-semibold text-accent' : 'text-text'
                }`}
              >
                {value === null ? '–' : metric.format(value)}
                {best.has(index) && <span className="sr-only"> (best)</span>}
              </td>
            ))}
          </tr>
        )
      })}
    </tbody>
  )
}
