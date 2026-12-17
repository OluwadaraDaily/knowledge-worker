import type { RunQuestion, RunSummary } from './types'

export const MAX_COMPARED = 4

/** What a person picked when they made this run: chunking, search, and model. */
export function setupKey(run: RunSummary) {
  return `${run.plan.name}|${run.strategy}|${run.top_k}`
}

export function chunkingLabel(run: RunSummary) {
  return run.plan.chunking_name ?? run.plan.chunking_method
}

export const STRATEGY_LABELS: Record<RunSummary['strategy'], string> = {
  vector: 'Vector',
  keyword: 'Keyword',
  hybrid: 'Hybrid',
  hybrid_rerank: 'Hybrid + reranker',
}

/** The newest run of each distinct setup, newest first, up to MAX_COMPARED. */
export function defaultSelection(runs: RunSummary[]) {
  const seen = new Set<string>()
  const picked: string[] = []
  for (const run of runs) {
    if (picked.length === MAX_COMPARED) break
    if (seen.has(setupKey(run))) continue
    seen.add(setupKey(run))
    picked.push(run.id)
  }
  return picked
}

/** Questions in the order of the first run, then any only the others asked. */
export function questionRows(questionLists: RunQuestion[][]) {
  const rows = new Map<string, RunQuestion>()
  for (const questions of questionLists) {
    for (const question of questions) {
      if (!rows.has(question.id)) rows.set(question.id, question)
    }
  }
  return [...rows.values()]
}

/** A row tells you something only when the runs ranked it differently. */
export function ranksDiffer(ranks: (RunQuestion | undefined)[]) {
  const outcomes = new Set(
    ranks.map((question) =>
      question === undefined
        ? 'absent'
        : question.error
          ? 'failed'
          : String(question.rank),
    ),
  )
  return outcomes.size > 1
}

/** Indexes of the best values; ties are all best, and a lone column has no winner. */
export function bestIndexes(
  values: (number | null)[],
  higherIsBetter: boolean,
) {
  const present = values.filter((value): value is number => value !== null)
  if (present.length < 2) return new Set<number>()
  const best = higherIsBetter ? Math.max(...present) : Math.min(...present)
  if (present.every((value) => value === best)) return new Set<number>()
  return new Set(
    values.flatMap((value, index) => (value === best ? [index] : [])),
  )
}
