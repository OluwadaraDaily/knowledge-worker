import type { RunSummary } from '../types'

export type Metric = {
  label: string
  value: (run: RunSummary) => number | null
  format: (value: number) => string
  higherIsBetter: boolean
}

const percent = (value: number) => `${Math.round(value * 100)}%`
const milliseconds = (value: number) => `${value.toLocaleString('en')} ms`

/** Hit@k for every cutoff any run has, then MRR, missed questions and search time. */
export function metricRows(runs: RunSummary[]): Metric[] {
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
    {
      label: 'Time (median)',
      value: (run) => run.metrics.latency_p50_ms ?? null,
      format: milliseconds,
      higherIsBetter: false,
    },
    {
      label: 'Time (p95)',
      value: (run) => run.metrics.latency_p95_ms ?? null,
      format: milliseconds,
      higherIsBetter: false,
    },
  ]
}
