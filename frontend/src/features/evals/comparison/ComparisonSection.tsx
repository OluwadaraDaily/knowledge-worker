import type { UseQueryResult } from '@tanstack/react-query'
import { useState } from 'react'

import { LoadError } from '../../../shared/ui/LoadError'
import type { RunDetail, RunSummary } from '../types'
import { CompareTable } from './CompareTable'
import { QuestionFilter } from './QuestionFilter'

export function ComparisonSection({
  dataset,
  compared,
  details,
}: {
  dataset: string | null
  compared: RunSummary[]
  details: UseQueryResult<RunDetail>[]
}) {
  const [onlyDifferences, setOnlyDifferences] = useState(true)
  const failedDetails = details.filter((detail) => detail.isError)
  const mixedVersions =
    new Set(compared.map((run) => run.dataset_sha256)).size > 1

  return (
    <section
      aria-labelledby="comparison-heading"
      className="flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h2
          id="comparison-heading"
          className="m-0 text-base font-semibold text-text"
        >
          Comparison
        </h2>
        <QuestionFilter
          onlyDifferences={onlyDifferences}
          onChange={setOnlyDifferences}
        />
      </div>
      {compared.length === 0 ? (
        <p className="m-0 text-sm text-muted">
          Choose at least one run to compare.
        </p>
      ) : (
        <>
          <p className="m-0 text-xs text-subtle">
            Each cell is where the right passage ranked. — means it was not in
            the top results; ! means the search failed.
          </p>
          {mixedVersions && (
            <p role="note" className="m-0 text-sm text-muted">
              These runs used different versions of {dataset}. Questions are
              matched by id, so edited questions may not line up.
            </p>
          )}
          {failedDetails.length > 0 && (
            <LoadError
              message="Could not load the questions for some runs."
              onRetry={() =>
                failedDetails.forEach((detail) => void detail.refetch())
              }
              retrying={failedDetails.some((detail) => detail.isFetching)}
            />
          )}
          {details.some((detail) => detail.isPending) ? (
            <div
              className="h-64 animate-pulse rounded-xl bg-hover motion-reduce:animate-none"
              aria-hidden="true"
            />
          ) : (
            <CompareTable
              runs={compared}
              details={details.map((detail) => detail.data)}
              onlyDifferences={onlyDifferences}
            />
          )}
        </>
      )}
    </section>
  )
}
