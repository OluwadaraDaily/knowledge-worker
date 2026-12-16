import { Link, useParams } from '@tanstack/react-router'
import { ArrowLeft } from 'lucide-react'

import { link } from '../../shared/ui/styles'
import { fetchDemoDocument } from './api'
import { DocumentBody } from './DocumentBody'
import { DocumentsError } from './DocumentsError'
import { useDemoQuery } from './useDemoQuery'

/** One sample document, to check an answer against its source. */
export function DocumentPage() {
  const { slug } = useParams({ from: '/app/demo/documents/$slug' })
  const document = useDemoQuery(['demo-document', slug], () =>
    fetchDemoDocument(slug),
  )

  return (
    <article className="flex flex-col gap-6 pt-6 md:pt-10">
      <Link
        to="/demo/documents"
        className={`${link} inline-flex w-fit items-center gap-1.5 text-sm`}
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" />
        All sample documents
      </Link>
      {document.isPending ? (
        <p role="status" className="m-0 text-sm text-muted">
          Loading the document…
        </p>
      ) : document.isError ? (
        <DocumentsError
          error={document.error}
          onRetry={() => void document.refetch()}
          retrying={document.isFetching}
        />
      ) : (
        <DocumentBody content={document.data.content} />
      )}
    </article>
  )
}
