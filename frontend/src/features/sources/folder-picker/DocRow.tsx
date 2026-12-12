import { FileText } from 'lucide-react'

import type { OwnedDocument } from '../types'

const dateFormat = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})

export function DocRow({
  doc,
  picked,
  covered,
  onToggle,
}: {
  doc: OwnedDocument
  picked: boolean
  covered: boolean
  onToggle: (id: string, name: string) => void
}) {
  const where = doc.in_my_drive
    ? 'My Drive'
    : doc.path.length > 0
      ? doc.path.join(' / ')
      : 'A folder you don’t own'
  return (
    <li>
      <label
        className={`flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm hover:bg-hover ${covered ? 'cursor-default text-subtle' : 'cursor-pointer text-text'}`}
      >
        <input
          type="checkbox"
          aria-label={doc.name}
          checked={picked || covered}
          disabled={covered}
          onChange={() => onToggle(doc.id, doc.name)}
          className="size-4 shrink-0 cursor-pointer accent-accent disabled:cursor-default"
        />
        <FileText className="size-4 shrink-0 text-subtle" aria-hidden="true" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate">{doc.name}</span>
          <span className="truncate text-xs text-subtle">{where}</span>
        </span>
        {covered ? (
          <span className="ml-auto shrink-0 text-xs text-subtle">Included</span>
        ) : (
          doc.modified_at && (
            <time
              dateTime={doc.modified_at}
              className="ml-auto shrink-0 text-xs text-subtle tabular-nums"
            >
              {dateFormat.format(new Date(doc.modified_at))}
            </time>
          )
        )}
      </label>
    </li>
  )
}
