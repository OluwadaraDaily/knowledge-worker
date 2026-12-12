import { FileText, Folder } from 'lucide-react'
import type { KeyboardEvent } from 'react'

import type { Tab } from './types'

const TABS: { id: Tab; label: string }[] = [
  { id: 'folders', label: 'Folders' },
  { id: 'docs', label: 'Docs' },
]

export function Tabs({
  tab,
  onChange,
}: {
  tab: Tab
  onChange: (tab: Tab) => void
}) {
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const next = tab === 'folders' ? 'docs' : 'folders'
    onChange(next)
    document.getElementById(`picker-tab-${next}`)?.focus()
  }
  return (
    <div
      role="tablist"
      aria-label="Choose by"
      className="flex items-center gap-1"
    >
      {TABS.map(({ id, label }) => (
        <button
          key={id}
          id={`picker-tab-${id}`}
          type="button"
          role="tab"
          aria-selected={tab === id}
          aria-controls={`picker-panel-${id}`}
          tabIndex={tab === id ? 0 : -1}
          onClick={() => onChange(id)}
          onKeyDown={onKeyDown}
          className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border-0 px-2.5 text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${tab === id ? 'bg-hover font-medium text-text' : 'bg-transparent text-muted hover:text-text'}`}
        >
          {id === 'folders' ? (
            <Folder className="size-4" aria-hidden="true" />
          ) : (
            <FileText className="size-4" aria-hidden="true" />
          )}
          {label}
        </button>
      ))}
    </div>
  )
}
