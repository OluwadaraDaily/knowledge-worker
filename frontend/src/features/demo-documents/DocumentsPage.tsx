import { Link } from '@tanstack/react-router'
import { FileText } from 'lucide-react'

import { fetchDemoDocuments } from './api'
import { DocumentsError } from './DocumentsError'
import { useDemoQuery } from './useDemoQuery'

/** The four made-up documents the demo answers from. */
export function DocumentsPage() {
  const documents = useDemoQuery(['demo-documents'], fetchDemoDocuments)

  return (
    <div className="flex flex-col gap-6 pt-6 md:pt-10">
      <header>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Sample documents
        </h1>
        <p className="m-0 mt-1 max-w-prose text-base text-muted">
          The demo answers questions from these four documents about Larkspur, a
          made-up coffee roaster.
        </p>
      </header>
      {documents.isPending ? (
        <p role="status" className="m-0 text-sm text-muted">
          Loading the documents…
        </p>
      ) : documents.isError ? (
        <DocumentsError
          error={documents.error}
          onRetry={() => void documents.refetch()}
          retrying={documents.isFetching}
        />
      ) : (
        <ul className="m-0 grid list-none gap-2 p-0 sm:grid-cols-2">
          {documents.data.map((document) => (
            <li key={document.slug}>
              <Link
                to="/demo/documents/$slug"
                params={{ slug: document.slug }}
                className="flex h-full items-center gap-3 rounded-lg border border-border bg-surface px-3.5 py-3 text-sm font-medium text-text no-underline transition-colors duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                <FileText
                  className="size-4 shrink-0 text-subtle"
                  aria-hidden="true"
                />
                {document.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
