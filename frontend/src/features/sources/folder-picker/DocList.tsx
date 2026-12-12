import type { OwnedDocument } from '../types'
import { DocRow } from './DocRow'

// shortcut: rows are rendered without virtualization; past this, ask to search instead.
const MAX_DOC_ROWS = 300

export function DocList({
  docs,
  search,
  picks,
  isCovered,
  onToggle,
}: {
  docs: OwnedDocument[]
  search: string
  picks: Map<string, string>
  isCovered: (doc: OwnedDocument) => boolean
  onToggle: (id: string, name: string) => void
}) {
  const query = search.trim().toLocaleLowerCase()
  const matches = query
    ? docs.filter((doc) =>
        [doc.name, ...doc.path].some((text) =>
          text.toLocaleLowerCase().includes(query),
        ),
      )
    : docs
  const shown = matches.slice(0, MAX_DOC_ROWS)

  return (
    <>
      {shown.length === 0 ? (
        <p className="m-0 px-4 py-6 text-sm text-muted">
          {docs.length === 0
            ? 'No Google Docs you own were found.'
            : 'No Docs match your search.'}
        </p>
      ) : (
        <ul
          aria-label="Google Docs"
          className="m-0 max-h-[50vh] list-none overflow-y-auto p-1.5"
        >
          {shown.map((doc) => (
            <DocRow
              key={doc.id}
              doc={doc}
              picked={picks.has(doc.id)}
              covered={isCovered(doc)}
              onToggle={onToggle}
            />
          ))}
        </ul>
      )}
      {matches.length > shown.length && (
        <p className="m-0 border-t border-border px-4 py-2 text-xs text-subtle">
          Showing {shown.length} of {matches.length} Docs. Search to find the
          rest.
        </p>
      )}
    </>
  )
}
